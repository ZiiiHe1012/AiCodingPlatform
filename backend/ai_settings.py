"""Model gateway credentials and classroom agent workflow settings."""
import os
from urllib.parse import parse_qsl, urlsplit

from flask import Blueprint, has_app_context, make_response, render_template, request

from .core import audit, body, db, fail, ok, require

bp = Blueprint("ai_settings", __name__)
AGENT_STRENGTHS = ("low", "medium", "high")
ASTRA_MODEL = "gpt-6.3-astra"
ASTRA_URL = "https://api.openai.com/v1/chat/completions"


def init_db(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS model_daily_policy (
        id INTEGER PRIMARY KEY CHECK(id=1), maximum INTEGER CHECK(maximum >= 0))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS model_daily_usage (
        utc_day TEXT PRIMARY KEY, attempts INTEGER NOT NULL)""")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS ai_service_settings (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            url TEXT NOT NULL,
            name TEXT NOT NULL,
            api_key TEXT
        )
    """)
    conn.execute("""CREATE TABLE IF NOT EXISTS assistant_astra (
        id INTEGER PRIMARY KEY CHECK(id=1), api_key TEXT NOT NULL CHECK(length(api_key)>0))""")
    # Decimal text preserves positive limits larger than SQLite's signed integers.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS agent_workflow_settings (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            max_steps TEXT
        )
    """)
    conn.execute("""CREATE TABLE IF NOT EXISTS agent_strength_settings (
        id INTEGER PRIMARY KEY CHECK(id=1), strength TEXT NOT NULL CHECK(strength IN ('low','medium','high')))""")


def agent_max_steps():
    """Return the configured per-workflow step limit, or None for unlimited."""
    row = db().execute("SELECT max_steps FROM agent_workflow_settings WHERE id=1").fetchone()
    return int(row["max_steps"]) if row and row["max_steps"] is not None else None


def agent_strength():
    row = db().execute("SELECT strength FROM agent_strength_settings WHERE id=1").fetchone()
    return row["strength"] if row else "high"


@bp.route("/api/v1/settings/agent-strength", methods=["GET", "PUT"])
def strength_settings():
    require("teacher", "admin")
    if request.method == "PUT":
        data = body()
        if set(data) != {"strength"} or data["strength"] not in AGENT_STRENGTHS:
            fail(422, "请选择低、中、高三档中的一档。")
        strength = data["strength"]
        db().execute("""INSERT INTO agent_strength_settings(id,strength) VALUES(1,?)
            ON CONFLICT(id) DO UPDATE SET strength=excluded.strength""", (strength,))
        audit("更新 AI 辅助强度上限", {"low": "低档", "medium": "中档", "high": "高档"}[strength])
    return ok({"strength": agent_strength()})


@bp.route("/api/v1/settings/agent-workflow", methods=["GET", "PUT"])
def agent_workflow_settings():
    require("teacher", "admin")
    if request.method == "PUT":
        data = body()
        if set(data) != {"max_steps"}:
            fail(422, "请仅提供工作流步数上限 max_steps")
        limit = data["max_steps"]
        if limit is not None and (type(limit) is not int or limit < 1):
            fail(422, "工作流步数上限应为正整数或 null（不限）")
        db().execute("""
            INSERT INTO agent_workflow_settings(id,max_steps) VALUES(1,?)
            ON CONFLICT(id) DO UPDATE SET max_steps=excluded.max_steps
        """, (str(limit) if limit is not None else None,))
        audit("更新 AI 工作流设置", f"每次工作流最多 {limit} 步" if limit is not None else "工作流步数不限")
    return ok({"max_steps": agent_max_steps()})


def _origin(url):
    parsed = urlsplit(url)
    return parsed.scheme, parsed.netloc.lower()


def astra_enabled():
    return db().execute("SELECT 1 FROM assistant_astra WHERE id=1").fetchone() is not None


def assistant_model():
    return ASTRA_MODEL if astra_enabled() else model_options()["name"]


def model_options(requested=None):
    """Read the effective gateway settings; keep the returned key server-side."""
    defaults = {key: os.getenv(var, "") for key, var in
                (("url", "CODELAB_MODEL_URL"), ("name", "CODELAB_MODEL_NAME"), ("key", "CODELAB_MODEL_KEY"))}
    if not has_app_context():
        return defaults
    if requested == ASTRA_MODEL:
        row = db().execute("SELECT api_key FROM assistant_astra WHERE id=1").fetchone()
        if row:
            return {"url": ASTRA_URL, "name": ASTRA_MODEL, "key": row["api_key"]}
    row = db().execute("SELECT url,name,api_key FROM ai_service_settings WHERE id=1").fetchone()
    if row is None:
        return defaults
    key = row["api_key"]
    if key is None:
        key = defaults["key"] if _origin(defaults["url"]) == _origin(row["url"]) else ""
    return {"url": row["url"], "name": row["name"], "key": key}


def daily_call_limit(conn=None):
    row = conn.execute("SELECT maximum FROM model_daily_policy WHERE id=1").fetchone() if conn is not None else None
    if row is not None:
        return row[0]
    setting = os.getenv("CODELAB_MODEL_DAILY_CALL_LIMIT")
    if setting is None:
        return None
    if not setting.isascii() or not setting.isdecimal() or len(setting) > 16 or int(setting) > 9007199254740991:
        raise ValueError("CODELAB_MODEL_DAILY_CALL_LIMIT 必须是非负整数")
    return int(setting)


def public_options(requested=None):
    options = model_options(requested)
    usage = db().execute("SELECT attempts FROM model_daily_usage WHERE utc_day=date('now')").fetchone()
    calls = usage[0] if usage else 0
    limit = daily_call_limit(db())
    configured = bool(options["url"] and options["name"])
    return {"url": options["url"], "name": options["name"],
            "daily_call_limit": limit, "daily_calls_used": calls, "key_configured": bool(options["key"]),
            "configured": configured, "available": configured and (limit is None or calls < limit)}


def clean_text(value, maximum, label):
    if not isinstance(value, str) or len(value) > maximum or any(ord(c) < 32 or ord(c) == 127 for c in value):
        fail(422, f"{label}格式无效")
    return value.strip()


def check_url(value):
    try:
        parsed = urlsplit(value)
        valid = (parsed.hostname and parsed.port != 0 and parsed.username is None
                 and parsed.password is None and not parsed.fragment
                 and not any(ch.isspace() for ch in value) and "\\" not in value
                 and (parsed.scheme == "https" or (parsed.scheme == "http" and
                      parsed.hostname in {"127.0.0.1", "::1", "localhost"})))
    except ValueError:
        valid = False
    if not valid:
        fail(422, "请填写完整的 HTTPS 接口地址，本机 localhost 或回环地址也可使用 HTTP")
    if any(name.lower().replace("-", "_") in {"key", "api_key", "apikey", "token", "access_token",
                                              "secret", "password", "authorization"}
           for name, _ in parse_qsl(parsed.query)):
        fail(422, "请将凭证填入 API 密钥栏")


@bp.get("/settings/ai")
def page():
    response = make_response(render_template("ai_settings.html"))
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.get("/api/v1/settings/ai/status")
def classroom_ai():
    settings = public_options(assistant_model())
    return ok({"model": settings["name"], "strength": agent_strength(), "max_steps": agent_max_steps(),
               "available": settings["available"]})


@bp.route("/api/v1/settings/ai/astra", methods=["GET", "PUT", "DELETE"])
def astra_settings():
    require("admin")
    if request.method == "PUT":
        data = body()
        key = clean_text(data.get("key"), 4096, "OpenAI API密钥")
        if (set(data) != {"key"} or len(key) < 20 or not key.startswith("sk-")
                or not key.isascii() or any(c.isspace() for c in key)):
            fail(422, "请填写有效的OpenAI项目密钥")
        db().execute("INSERT INTO assistant_astra VALUES(1,?) ON CONFLICT(id) DO UPDATE SET api_key=excluded.api_key",
                     (key,))
        audit("更新编程助手", "启用GPT-6.3 Astra")
    elif request.method == "DELETE":
        db().execute("DELETE FROM assistant_astra WHERE id=1")
        audit("更新编程助手", "停用GPT-6.3 Astra并清除密钥")
    return ok({"model": ASTRA_MODEL, "enabled": astra_enabled()})


@bp.route("/api/v1/settings/ai", methods=["GET", "PUT"])
def settings():
    require("admin")
    if request.method == "GET":
        return ok(public_options())

    data = body()
    url = clean_text(data.get("url"), 2048, "接口地址")
    name = clean_text(data.get("name"), 160, "模型名称")
    if bool(url) != bool(name):
        fail(422, "接口地址和模型名称需要一起填写，或一起留空以停用服务")
    if url:
        check_url(url)
    key = clean_text(data.get("key", ""), 4096, "API 密钥")
    clear = data.get("clear_key", False)
    if type(clear) is not bool or (key and (clear or not url)):
        fail(422, "请在更换密钥和清除密钥中选择一项")
    maximum = data.get("daily_call_limit")
    if maximum is not None and (type(maximum) is not int or not 0 <= maximum <= 9007199254740991):
        fail(422, "每日请求上限应为非负整数或不限。")

    conn = db()
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    current = model_options()
    if current["key"] and url and not key and not clear and _origin(current["url"]) != _origin(url):
        fail(422, "更换服务主机时，请填写新主机的密钥，或勾选清除原密钥")
    conn.execute("""
        INSERT INTO ai_service_settings(id,url,name,api_key) VALUES(1,?,?,?)
        ON CONFLICT(id) DO UPDATE SET url=excluded.url,name=excluded.name,
          api_key=COALESCE(excluded.api_key,ai_service_settings.api_key)
    """, (url, name, "" if clear or not url else key or None))
    if "daily_call_limit" in data:
        conn.execute("""INSERT INTO model_daily_policy(id,maximum) VALUES(1,?)
            ON CONFLICT(id) DO UPDATE SET maximum=excluded.maximum""", (maximum,))
        audit("更新平台模型日额度", "不限" if maximum is None else str(maximum))
    audit("更新 AI 服务配置", "调整模型服务连接参数")
    return ok(public_options())
