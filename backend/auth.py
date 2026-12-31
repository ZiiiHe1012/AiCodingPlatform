import base64
import json
import re
import secrets
import sqlite3
import time
from datetime import datetime, timezone, timedelta

import click
from flask.cli import with_appcontext
from flask import Blueprint, current_app, g, make_response, request
from werkzeug.security import check_password_hash, generate_password_hash

from .core import audit, body, db, digest, fail, ident, now, obj, ok, string, uid

bp = Blueprint("auth", __name__)
COOKIE = "codelab_session"
SCOPES = {"problems:read", "submissions:write", "submissions:read", "reports:read"}
BUILTIN_ACCOUNTS = {
    "builtin-admin": ("admin", "admin123", "超级管理员", "admin"),
    "builtin-teacher": ("teacher", "teacher123", "教师", "teacher"),
}


def init_db(conn):
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,username TEXT NOT NULL UNIQUE COLLATE NOCASE,
      nickname TEXT NOT NULL,password_hash TEXT NOT NULL,role TEXT NOT NULL DEFAULT 'student',
      enabled INTEGER NOT NULL DEFAULT 1,revision INTEGER NOT NULL DEFAULT 1,
      profile TEXT NOT NULL DEFAULT '{}',joined_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS user_avatars(user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      image BLOB NOT NULL);
    CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),
      revision INTEGER NOT NULL,expires INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS login_limits(name TEXT PRIMARY KEY,count INTEGER NOT NULL,since INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS audits(id TEXT PRIMARY KEY,action TEXT,reason TEXT,time TEXT,actor TEXT,user_id TEXT);
    CREATE TABLE IF NOT EXISTS access_keys(id TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),
      name TEXT,hash TEXT UNIQUE,prefix TEXT,scopes TEXT,expires TEXT,revoked INTEGER DEFAULT 0,
      window INTEGER DEFAULT 0,calls INTEGER DEFAULT 0);
    """)
    conn.execute("BEGIN IMMEDIATE")
    for user_id, (username, password, nickname, role) in BUILTIN_ACCOUNTS.items():
        previous = conn.execute("SELECT id FROM users WHERE username=? AND id<>?", (username, user_id)).fetchone()
        if previous:
            # Keep the old account and its work separate from the privileged identity.
            alias = f"{username}_previous"
            suffix = 1
            while conn.execute("SELECT 1 FROM users WHERE username=?", (alias,)).fetchone():
                suffix += 1
                alias = f"{username}_previous{suffix}"
            conn.execute("UPDATE users SET username=?,revision=revision+1 WHERE id=?", (alias, previous[0]))
            conn.execute("INSERT INTO audits(id,action,reason,time,actor,user_id) VALUES(?,?,?,?,?,?)",
                         (ident("AUD"), "迁移保留用户名", f"{username} → {alias}", now(), "系统", previous[0]))
        row = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if row is None:
            conn.execute("""INSERT INTO users(id,username,password_hash,nickname,role,joined_at)
                            VALUES(?,?,?,?,?,?)""",
                         (user_id, username, generate_password_hash(password), nickname, role, now()))
        elif row["username"] != username or row["role"] != role or not row["enabled"]:
            conn.execute("""UPDATE users SET username=?,role=?,enabled=1,revision=revision+1
                            WHERE id=?""", (username, role, user_id))
            conn.execute("UPDATE access_keys SET revoked=1 WHERE user_id=?", (user_id,))
        else:
            continue
        conn.execute("DELETE FROM login_limits WHERE name=?", (username,))
    conn.commit()


def accounts_using_demo_passwords():
    pending = []
    for user_id, (username, _, _, _) in BUILTIN_ACCOUNTS.items():
        row = db().execute("SELECT password_hash FROM users WHERE id=?", (user_id,)).fetchone()
        if row is None or any(check_password_hash(row["password_hash"], account[1])
                              for account in BUILTIN_ACCOUNTS.values()):
            pending.append(username)
    return pending


def profile(row):
    return {**{"bio": "", "className": "", "skills": [], "avatar": "blue"}, **json.loads(row["profile"]),
            **{k: row[k] for k in ("id", "username", "nickname", "role")}, "joinedAt": row["joined_at"], "demo": False}


def authenticate():
    g.user = None
    bearer = request.headers.get("Authorization")
    if bearer:
        if not bearer.startswith("Bearer "):
            fail(401, "凭证格式错误")
        key = db().execute("SELECT * FROM access_keys WHERE hash=? AND revoked=0 AND expires>?",
                           (digest(bearer[7:]), now())).fetchone()
        if not key:
            fail(401, "凭证无效或已过期")
        path = request.path.removeprefix("/api/v1")
        scope = None
        if request.method == "GET" and re.fullmatch(r"/problems(?:/[\w-]+)?", path):
            scope = "problems:read"
        elif request.method == "GET" and re.fullmatch(r"/submissions(?:/[\w-]+)?", path):
            scope = "submissions:read"
        elif request.method == "GET" and re.fullmatch(r"/submissions/[\w-]+/report", path):
            scope = "reports:read"
        elif request.method == "POST" and path == "/submissions" and not body().get("exam_id"):
            scope = "submissions:write"
        if scope not in json.loads(key["scopes"]):
            fail(403, "凭证权限不足")
        g.user = db().execute("SELECT * FROM users WHERE id=? AND enabled=1", (key["user_id"],)).fetchone()
        if not g.user:
            fail(401, "账户已停用")
        if request.method == "GET":
            minute = int(time.time() // 60)
            limited = db().execute("""UPDATE access_keys SET calls=CASE WHEN window=? THEN calls+1 ELSE 1 END,
                window=? WHERE id=? AND revoked=0 AND expires>? AND (window<>? OR calls<60)""",
                                   (minute, minute, key["id"], now(), minute))
            if not limited.rowcount:
                fail(429, "凭证每分钟最多读取 60 次，请稍后重试")
            db().commit()
        g.api_key_id = key["id"]
        return
    if request.cookies.get(COOKIE):
        g.user = db().execute("""SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id
           WHERE token=? AND expires>? AND s.revision=u.revision AND u.enabled=1""",
                              (digest(request.cookies[COOKIE]), int(time.time()))).fetchone()
    if not g.user:
        fail(401, "请登录后继续")


def create_user(username, password, nickname, role="student"):
    if not isinstance(username, str) or not re.fullmatch(r"[A-Za-z0-9_]{4,32}", username):
        fail(422, "用户名需为 4–32 个字母、数字或下划线")
    validate_password(password)
    string(nickname, "昵称", 24)
    identifier = ident("U")
    try:
        db().execute("INSERT INTO users(id,username,password_hash,nickname,role,joined_at) VALUES(?,?,?,?,?,?)",
                     (identifier, username.lower(), generate_password_hash(password), nickname.strip(), role, now()))
    except sqlite3.IntegrityError:
        fail(409, "用户名已被使用")
    return db().execute("SELECT * FROM users WHERE id=?", (identifier,)).fetchone()


def validate_password(password):
    if not isinstance(password, str) or not password.strip() or not 8 <= len(password) <= 64:
        fail(422, "密码长度应为 8–64 个字符")


def session_response(user, remember=False, status=200):
    token = secrets.token_urlsafe(32)
    duration = (30 if remember else 1) * 86400
    db().execute("DELETE FROM sessions WHERE expires<=? OR token=?",
                 (int(time.time()), digest(request.cookies.get(COOKIE, ""))))
    db().execute("INSERT INTO sessions VALUES(?,?,?,?)",
                 (digest(token), user["id"], user["revision"], int(time.time()) + duration))
    response = make_response(ok(profile(user), status))
    response.set_cookie(COOKIE, token, max_age=duration if remember else None, httponly=True,
                        secure=current_app.config["COOKIE_SECURE"], samesite="Lax", path="/")
    return response


@bp.get("/auth/registration")
def registration():
    return ok({"invite_required": current_app.config["INVITE_ONLY"]})


@bp.post("/auth/register")
def register():
    data = body()
    code = data.get("code")
    if current_app.config["INVITE_ONLY"] or code:
        code = string(code, "班级邀请码", 32).strip().upper()
        if not db().execute("SELECT 1 FROM classes WHERE code=? AND archived=0", (code,)).fetchone():
            fail(422, "班级邀请码无效或已失效")
    user = create_user(data.get("username"), data.get("password"), data.get("nickname"))
    if code:
        # Recheck after hashing so rotation cannot enrol a student with an expired code.
        joined = db().execute("""INSERT INTO memberships SELECT id,?,? FROM classes
                                 WHERE code=? AND archived=0""", (user["id"], now(), code))
        if not joined.rowcount:
            fail(422, "班级邀请码已更新，请向教师获取新码")
    return session_response(user, data.get("remember") is True, 201)


@bp.post("/auth/login")
def login():
    data = body()
    username = string(data.get("username"), "用户名", 32).strip().lower()
    password = string(data.get("password"), "密码", 64)
    current = int(time.time())
    item = db().execute("SELECT * FROM login_limits WHERE name=?", (username,)).fetchone()
    if item and item["since"] > current - 600 and item["count"] >= 5:
        fail(429, "登录尝试过多，请稍后再试")
    row = db().execute("SELECT * FROM users WHERE username=? AND enabled=1", (username,)).fetchone()
    if not row or not check_password_hash(row["password_hash"], password):
        db().execute("""INSERT INTO login_limits VALUES(?,1,?) ON CONFLICT(name) DO UPDATE SET
            count=CASE WHEN since<=excluded.since-600 THEN 1 ELSE count+1 END,
            since=CASE WHEN since<=excluded.since-600 THEN excluded.since ELSE since END""", (username, current))
        db().commit()
        fail(401, "用户名或密码不正确")
    db().execute("DELETE FROM login_limits WHERE name=?", (username,))
    return session_response(row, data.get("remember") is True)


@bp.post("/auth/logout")
def logout():
    db().execute("DELETE FROM sessions WHERE token=?", (digest(request.cookies.get(COOKIE, "")),))
    response = make_response(ok(None))
    response.delete_cookie(COOKIE)
    return response


@bp.get("/users/me/avatar")
def avatar():
    row = db().execute("SELECT image FROM user_avatars WHERE user_id=?", (uid(),)).fetchone()
    if not row:
        fail(404, "尚未上传头像")
    return row["image"], 200, {"Content-Type": "image/png"}


def save_avatar(value):
    if not isinstance(value, str):
        fail(422, "头像格式不正确")
    # Older clients send a color identifier or the unchanged avatar with profile edits.
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,159}", value) or value == profile(g.user)["avatar"]:
        return value
    prefix = "data:image/png;base64,"
    if not value.startswith(prefix):
        fail(422, "头像格式不正确")
    if len(value) > 400 * 1024:
        fail(422, "头像文件过大")
    try:
        image = base64.b64decode(value[len(prefix):], validate=True)
    except ValueError:
        fail(422, "头像数据无效")
    # Only accept the 256 x 256 PNG thumbnail produced by the settings page.
    if (not image.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x01\x00\x00\x00\x01\x00")
            or b"IDAT" not in image or not image.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82")):
        fail(422, "请上传有效的头像图片")
    db().execute("INSERT OR REPLACE INTO user_avatars(user_id,image) VALUES(?,?)", (uid(), image))
    return "/api/v1/users/me/avatar?v=" + ident("img")


@bp.route("/users/me", methods=["GET", "PATCH"])
def me():
    if request.method == "PATCH":
        data = body()
        values = json.loads(g.user["profile"])
        for field, limit in (("bio", 500), ("className", 80)):
            if field in data:
                values[field] = string(data[field], field, limit, optional=True)
        if "avatar" in data:
            values["avatar"] = save_avatar(data["avatar"])
        if "skills" in data:
            if not isinstance(data["skills"], list) or len(data["skills"]) > 20:
                fail(422, "技术标签最多 20 项")
            values["skills"] = [string(v, "标签", 32) for v in data["skills"]]
        nickname = string(data.get("nickname", g.user["nickname"]), "昵称", 24).strip()
        db().execute("UPDATE users SET nickname=?,profile=? WHERE id=?", (nickname, obj(values), uid()))
        g.user = db().execute("SELECT * FROM users WHERE id=?", (uid(),)).fetchone()
    return ok(profile(g.user))


def replace_password(user_id, new_password):
    db().execute("UPDATE users SET password_hash=?,revision=revision+1 WHERE id=?",
                 (generate_password_hash(new_password), user_id))
    db().execute("UPDATE access_keys SET revoked=1 WHERE user_id=? AND revoked=0", (user_id,))


@bp.post("/users/me/password")
def password():
    data = body()
    validate_password(data.get("new_password"))
    if not check_password_hash(g.user["password_hash"], string(data.get("old_password"), "旧密码", 64)):
        fail(403, "旧密码不正确")
    if uid() in BUILTIN_ACCOUNTS and any(data["new_password"] == item[1] for item in BUILTIN_ACCOUNTS.values()):
        fail(422, "请为课堂账号设置自选密码，避免使用公开的演示密码")
    replace_password(uid(), data["new_password"])
    audit("修改密码", "旧会话和 API 凭证已失效")
    return logout()


def key_info(row):
    return {"id": row["id"], "name": row["name"], "prefix": row["prefix"], "scopes": json.loads(row["scopes"]),
            "expires": row["expires"], "revoked": bool(row["revoked"])}


@bp.route("/api-keys", methods=["GET", "POST"])
def keys():
    if request.method == "GET":
        return ok([key_info(r) for r in db().execute("SELECT * FROM access_keys WHERE user_id=?", (uid(),))])
    data = body()
    name = string(data.get("name"), "名称", 60)
    scopes = data.get("scopes")
    if not isinstance(scopes, list) or not scopes or any(not isinstance(s, str) or s not in SCOPES for s in scopes):
        fail(422, "权限范围无效")
    days = data.get("days", 30)
    if type(days) is not int or not 1 <= days <= 365:
        fail(422, "有效期应为 1–365 天")
    expires = (datetime.now(timezone.utc) + timedelta(days=days)).isoformat(timespec="milliseconds")
    secret, kid = "cl_" + secrets.token_urlsafe(32), ident("KEY")
    db().execute("INSERT INTO access_keys(id,user_id,name,hash,prefix,scopes,expires) VALUES(?,?,?,?,?,?,?)",
                 (kid, uid(), name, digest(secret), secret[:10], obj(scopes), expires))
    audit("创建 API 凭证", name)
    return ok({**key_info(db().execute("SELECT * FROM access_keys WHERE id=?", (kid,)).fetchone()), "secret": secret}, 201)


@bp.delete("/api-keys/<kid>")
def revoke(kid):
    result = db().execute("UPDATE access_keys SET revoked=1 WHERE id=? AND user_id=?", (kid, uid()))
    if not result.rowcount:
        fail(404, "凭证不存在")
    audit("撤销 API 凭证", kid)
    return ok(None)


@click.command("create-user")
@click.argument("username")
@click.option("--role", type=click.Choice(["student", "teacher", "admin"]), required=True)
@click.option("--nickname", prompt="显示名称")
@click.password_option()
@with_appcontext
def create_user_command(username, role, nickname, password):
    """Create an account on this installation."""
    from werkzeug.exceptions import HTTPException
    try:
        user = create_user(username, password, nickname, role)
        db().commit()
    except HTTPException as exc:
        raise click.ClickException(exc.description) from exc
    click.echo(f"{user['username']} ({role})")
