"""Account-scoped, outbound-only dispatch of interactive work to a student's computer."""
import json
import os
import secrets
import time

import click
from flask import Blueprint, g, request

from .auth import COOKIE
from .core import body, db, digest, fail, ident, now, obj, ok, string, uid
from .student_runner import RunnerUnavailable

bp = Blueprint("local_runner", __name__)
DEVICE_ENDPOINTS = {"local_runner.connect", "local_runner.poll", "local_runner.result"}
DEFAULT_IMAGE = "ghcr.io/ziiihe1012/aicodingplatform/runner:5"
OFFLINE = "本机运行器未连接，请在个人沙箱中配对并启动运行器。"
HEARTBEAT = 20


def init_db(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS runner_pairings (
            user_id TEXT PRIMARY KEY, code TEXT UNIQUE NOT NULL, revision INTEGER NOT NULL, expires REAL NOT NULL,
            session TEXT NOT NULL REFERENCES sessions(token) ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS runner_devices (
            user_id TEXT PRIMARY KEY, token TEXT UNIQUE NOT NULL, revision INTEGER NOT NULL, expires REAL NOT NULL,
            seen REAL NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '',
            session TEXT NOT NULL REFERENCES sessions(token) ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS local_tasks (
            id TEXT PRIMARY KEY, user_id TEXT NOT NULL, device TEXT NOT NULL, exam_id TEXT, run_id TEXT UNIQUE,
            payload TEXT NOT NULL, expires REAL NOT NULL, nonce TEXT, result TEXT);
        CREATE INDEX IF NOT EXISTS local_task_owner ON local_tasks(user_id,device);
    """)
    if "protocol" not in {row[1] for row in conn.execute("PRAGMA table_info(runner_devices)")}:
        conn.execute("ALTER TABLE runner_devices ADD COLUMN protocol INTEGER NOT NULL DEFAULT 3")


def image_name():
    return os.environ.get("CODELAB_STUDENT_IMAGE") or DEFAULT_IMAGE


def device_state(user):
    device = db().execute("""SELECT d.* FROM runner_devices d JOIN users u ON u.id=d.user_id
                            WHERE d.user_id=? AND u.enabled=1 AND u.revision=d.revision AND d.expires>?""",
                          (user, time.time())).fetchone()
    if device and device["note"]:
        return None, device["note"]
    if device and device["seen"] > time.time() - HEARTBEAT:
        return device, ""
    return None, OFFLINE


@bp.get("/local-runner/status")
def status():
    device, note = device_state(uid())
    return ok({"online": bool(device), "note": note, "image": image_name()})


@bp.post("/local-runner/pair")
def pair():
    code = secrets.token_urlsafe(20)
    db().execute("INSERT OR REPLACE INTO runner_pairings VALUES(?,?,?,?,?)",
                 (uid(), digest(code), g.user["revision"], time.time() + 300, digest(request.cookies[COOKIE])))
    return ok({"code": code, "expires_in": 300, "image": image_name()})


@bp.post("/local-runner/connect")
def connect():
    data = body()
    code = string(data.get("code"), "配对码", 80)
    protocol = data.get("protocol", 3)
    if type(protocol) is not int or protocol not in (3, 4, 5):
        fail(422, "运行器协议不兼容，请重新下载本机运行器。")
    conn = db()
    conn.execute("BEGIN IMMEDIATE")
    pairing = conn.execute("""SELECT p.*,s.expires AS session_expiry FROM runner_pairings p JOIN users u ON u.id=p.user_id
                  JOIN sessions s ON s.token=p.session AND s.expires>?
                  WHERE p.code=? AND p.expires>? AND p.revision=u.revision AND u.enabled=1""",
                           (time.time(), digest(code), time.time())).fetchone()
    if not pairing:
        fail(401, "配对码无效、已使用或已过期。")
    token = secrets.token_urlsafe(32)
    conn.execute("DELETE FROM runner_pairings WHERE user_id=?", (pairing["user_id"],))
    conn.execute("""INSERT OR REPLACE INTO runner_devices(user_id,token,revision,expires,note,session,protocol)
                    VALUES(?,?,?,?,?,?,?)""", (pairing["user_id"], digest(token), pairing["revision"],
                                           min(pairing["session_expiry"], time.time() + 12 * 3600), "正在本机检查 Docker 和运行镜像。", pairing["session"], protocol))
    return ok({"token": token, "image": image_name()})


def authenticate_device():
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Runner ") or len(auth) > 100:
        fail(401, "需要运行器专用凭证。")
    conn = db()
    conn.execute("BEGIN IMMEDIATE")
    device = conn.execute("""SELECT d.* FROM runner_devices d JOIN users u ON u.id=d.user_id
                  WHERE d.token=? AND d.expires>? AND d.revision=u.revision AND u.enabled=1""",
                          (digest(auth[7:]), time.time())).fetchone()
    if not device:
        fail(401, "运行器凭证已失效，请重新配对。")
    return device


# Every claim, heartbeat and result checks current exam and cancellation state under the same write lock.
ACTIVE = """t.expires>? AND t.result IS NULL
    AND (t.exam_id IS NULL OR EXISTS(SELECT 1 FROM exams e WHERE e.id=t.exam_id
        AND e.state='published' AND e.end>? AND NOT EXISTS (
            SELECT 1 FROM sheets s WHERE s.exam_id=e.id AND s.user_id=t.user_id)))
    AND (t.run_id IS NULL OR EXISTS(SELECT 1 FROM evaluation_jobs j WHERE j.id=t.run_id
        AND j.kind='run' AND j.user_id=t.user_id AND j.state IN ('local_queued','local_running')))"""


def enqueue(workspace, payload, run_id=None, *, browser_job=None):
    if browser_job:
        target = "browser:" + browser_job
    else:
        device, note = device_state(workspace["user_id"])
        if not device:
            raise RunnerUnavailable(note)
        if "problem_id" in payload and device["protocol"] < 5:
            raise RunnerUnavailable("本题需要v5本机运行器，请重新下载并配对。")
        target = device["token"]
    conn = db()
    outstanding = conn.execute("SELECT count(*) FROM local_tasks WHERE device=? AND expires>? AND result IS NULL",
                               (target, time.time())).fetchone()[0]
    if outstanding >= 3:
        raise RunnerUnavailable("本机已有三个任务，完成后可继续运行。")
    task_id = ident("LOCAL")
    conn.execute("""INSERT INTO local_tasks(id,user_id,device,exam_id,run_id,payload,expires)
                    VALUES(?,?,?,?,?,?,?)""", (task_id, workspace["user_id"], target, workspace["exam_id"],
                                               run_id, obj(payload), time.time() + 150))
    return task_id


def dispatch(workspace, payload, checkpoint, *, browser_job=None):
    checkpoint()
    conn = db()
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    task_id = enqueue(workspace, payload, browser_job=browser_job)
    conn.commit()
    try:
        while True:
            checkpoint()
            row = conn.execute("SELECT result,expires,device FROM local_tasks WHERE id=?", (task_id,)).fetchone()
            if row and row["result"]:
                outcome = json.loads(row["result"])
                if "error" in outcome:
                    raise RunnerUnavailable(outcome["error"])
                return outcome
            if not row or row["expires"] <= time.time():
                raise RunnerUnavailable("答题页运行任务已过期，请重新运行。")
            if not browser_job:
                device, note = device_state(workspace["user_id"])
                if not device or row["device"] != device["token"]:
                    raise RunnerUnavailable(note or "设备连接已更换，请重新运行。")
            time.sleep(.2)
    finally:
        conn.execute("DELETE FROM local_tasks WHERE id=?", (task_id,))
        conn.commit()


@bp.post("/local-runner/poll")
def poll():
    data = body()
    device = authenticate_device()
    conn = db()
    note = string(data.get("unavailable", ""), "本机状态", 500, optional=True)
    conn.execute("UPDATE runner_devices SET seen=?,note=? WHERE token=?", (time.time(), note, device["token"]))
    if note:
        return ok({"task": None})
    criteria = " FROM local_tasks t WHERE t.device=? AND t.user_id=? AND " + ACTIVE
    args = (device["token"], device["user_id"], time.time(), now())
    if "busy" in data:
        busy = data["busy"]
        if not isinstance(busy, dict):
            fail(422, "无效的本机任务。")
        valid = conn.execute("SELECT 1" + criteria + " AND t.id=? AND t.nonce=?",
                             (*args, string(busy.get("id"), "任务编号", 80), digest(string(busy.get("nonce"), "领取凭证", 80)))).fetchone()
        return ok({"active": bool(valid)})
    row = conn.execute("SELECT t.*" + criteria + " AND t.nonce IS NULL ORDER BY t.rowid LIMIT 1", args).fetchone()
    if not row:
        return ok({"task": None})
    payload = json.loads(row["payload"])
    nonce = secrets.token_urlsafe(24)
    conn.execute("UPDATE local_tasks SET nonce=?,expires=? WHERE id=?",
                 (digest(nonce), time.time() + payload["seconds"] + 25, row["id"]))
    if row["run_id"]:
        from .evaluation import _log
        conn.execute("UPDATE evaluation_jobs SET state='local_running',updated=?,attempts=attempts+1 WHERE id=?",
                     (now(), row["run_id"]))
        _log(row["run_id"], "执行开始", "学生本机已领取")
    return ok({"task": {"id": row["id"], "nonce": nonce, **payload}})


def finish_run(row, outcome):
    from .evaluation import _log, run_result
    if "error" in outcome:
        state, result, reason = "failed", {}, outcome["error"]
        if row["exam_id"] and not db().execute("""SELECT 1 FROM exams e WHERE e.id=? AND e.state='published'
                AND e.end>? AND NOT EXISTS(SELECT 1 FROM sheets WHERE exam_id=e.id AND user_id=?)""",
                                              (row["exam_id"], now(), row["user_id"])).fetchone():
            state, reason = "cancelled", "考试已截止、已关闭或考生已交卷。"
    else:
        state, result, reason = run_result(outcome)
    changed = db().execute("""UPDATE evaluation_jobs SET state=?,result=?,error=?,updated=?
            WHERE id=? AND kind='run' AND state IN ('local_queued','local_running')""",
                           (state, obj(result), reason, now(), row["run_id"])).rowcount
    if changed:
        # Client output is for the student only. Grade review may consume platform event facts.
        _log(row["run_id"], "本机任务结束", "本机未完成运行" if state == "failed" else "已收到本机反馈")
    db().execute("DELETE FROM local_tasks WHERE id=?", (row["id"],))


@bp.post("/local-runner/result")
def result():
    data = body()
    device = authenticate_device()
    conn = db()
    row = conn.execute("SELECT t.* FROM local_tasks t WHERE t.id=? AND t.nonce=? AND t.device=? AND t.user_id=? AND " + ACTIVE,
                       (string(data.get("id"), "任务编号", 80), digest(string(data.get("nonce"), "领取凭证", 80)),
                        device["token"], device["user_id"], time.time(), now())).fetchone()
    if not row:
        fail(409, "本机任务已失效或已结束。")
    outcome = read_outcome(row, {k: v for k, v in data.items() if k not in ("id", "nonce")})
    return accept_outcome(row, outcome)


def read_outcome(row, data):
    if "error" in data:
        if set(data) != {"error"}:
            fail(422, "本机错误反馈包含无效字段。")
        outcome = {"error": string(data["error"], "本机错误", 500)}
    else:
        cap = 2 * 1024 * 1024 + 64 if json.loads(row["payload"])["instruction"]["action"] == "preview" else 32768 + 64
        if (set(data) != {"code", "output", "timed_out"} or type(data["code"]) is not int
                or not -255 <= data["code"] <= 255 or type(data["timed_out"]) is not bool):
            fail(422, "本机结果格式无效。")
        output = string(data["output"], "本机输出", cap, optional=True)
        outcome = {"code": data["code"], "timed_out": data["timed_out"], "output": click.unstyle(output)}
    return outcome


def accept_outcome(row, outcome):
    conn = db()
    if row["run_id"]:
        finish_run(row, outcome)
    else:
        conn.execute("UPDATE local_tasks SET result=?,nonce=NULL,payload='{}',expires=? WHERE id=?",
                     (obj(outcome), time.time() + 60, row["id"]))
    return ok(None)


def browser_task(job):
    if job["user_id"] != uid() or job["state"] not in ("local_running", "running"):
        return None
    return db().execute("SELECT t.* FROM local_tasks t WHERE t.device=? AND t.user_id=? AND " + ACTIVE,
                        ("browser:" + job["id"], uid(), time.time(), now())).fetchone()


def browser_instruction(job):
    row = browser_task(job)
    if row:
        task = json.loads(row["payload"])
        return {"id": row["id"], "files": task["project"], "runtime": task["runtime"],
                "command": task["instruction"]["argv"][-1], "seconds": task["seconds"],
                "allow_online": not job["exam_id"] and job["kind"] == "run"}


@bp.post("/jobs/<jid>/browser-result")
def browser_result(jid):
    from .evaluation import _job
    conn = db()
    conn.execute("BEGIN IMMEDIATE")
    row = browser_task(_job(jid))
    data = body()
    if not row or row["id"] != data.pop("id", None):
        fail(409, "此浏览器任务已结束或不属于当前账号。")
    return accept_outcome(row, read_outcome(row, data))


def maintain():
    """Recover interrupted requests and surface disconnected or expired runs even if nobody polls."""
    conn = db()
    stamp = time.time()
    conn.execute("BEGIN IMMEDIATE")
    stale = conn.execute("""SELECT t.id,t.run_id,t.exam_id,t.user_id FROM local_tasks t WHERE (t.result IS NULL AND
        (NOT (""" + ACTIVE + """) OR (t.device NOT LIKE 'browser:%' AND NOT EXISTS (
            SELECT 1 FROM runner_devices d JOIN users u ON u.id=d.user_id WHERE d.token=t.device
            AND d.seen>? AND d.note='' AND d.expires>? AND u.enabled=1 AND d.revision=u.revision))))
        OR (t.result IS NOT NULL AND t.expires<=?)""", (stamp, now(), stamp - HEARTBEAT, stamp, stamp)).fetchall()
    for row in stale:
        if row["run_id"]:
            finish_run(row, {"error": "本机任务已结束或设备已断开，请检查个人沙箱。"})
        else:
            conn.execute("DELETE FROM local_tasks WHERE id=?", (row["id"],))
    conn.execute("DELETE FROM runner_pairings WHERE expires<=?", (stamp,))
    conn.execute("DELETE FROM runner_devices WHERE expires<=?", (stamp,))
    conn.commit()
