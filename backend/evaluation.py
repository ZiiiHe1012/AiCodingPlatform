"""Durable evaluation, isolated public runs and project-scoped model tasks."""
from datetime import datetime, timedelta
import json
import hashlib
import time

import click
from flask import Blueprint, current_app, g, request
from . import capacity, harness, local_runner, model_client
from .ai_settings import AGENT_STRENGTHS, ASTRA_MODEL, agent_max_steps, agent_strength, assistant_model, astra_enabled, public_options
from .core import audit, body, db, fail, files, ident, now, obj, ok, require, reserve_write, uid
from . import grading
from .curriculum import UPSTREAM_IDS, full_check_command
from .grading import objective_scores
from .sandbox import Interrupted, RunnerUnavailable, ServiceFault, TransientServiceFault, task_payload

bp = Blueprint("evaluation", __name__)
STATES = {"queued": "排队中", "running": "运行中", "done": "已完成", "failed": "SYSTEM_FAILED",
          "review": "PENDING_REVIEW", "cancelled": "已中止", "code_error": "运行错误"}
# Workers predating compact submissions must never claim them. Drain older jobs on upgrade.
GRADE_QUEUED = "grade_v3_queued"
GRADE_RUNNING = "grade_v3_running"
PUBLIC_STATES = {GRADE_QUEUED: "queued", GRADE_RUNNING: "running", "grade_v2_queued": "queued",
                 "grade_v2_running": "running", "local_queued": "queued", "local_running": "running"}


def public_job_state(state):
    return PUBLIC_STATES.get(state, state)


def init_db(conn):
    conn.executescript("""
      CREATE TABLE IF NOT EXISTS evaluation_jobs(
        id TEXT PRIMARY KEY, kind TEXT NOT NULL, user_id TEXT NOT NULL, exam_id TEXT,
        problem_id TEXT NOT NULL, submission_id TEXT UNIQUE, payload TEXT NOT NULL,
        state TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL, token TEXT,
        lease REAL NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0, result TEXT, error TEXT);
      CREATE INDEX IF NOT EXISTS evaluation_queue ON evaluation_jobs(state,lease,created);
      CREATE INDEX IF NOT EXISTS evaluation_recent ON evaluation_jobs(user_id,exam_id,problem_id,kind,created);
      CREATE TABLE IF NOT EXISTS evaluation_events(
        id INTEGER PRIMARY KEY, job_id TEXT NOT NULL, at TEXT NOT NULL, event TEXT NOT NULL, detail TEXT NOT NULL);
      CREATE INDEX IF NOT EXISTS evaluation_exam ON evaluation_jobs(exam_id,created,id);
      CREATE INDEX IF NOT EXISTS evaluation_trace ON evaluation_events(job_id,id);
      CREATE TABLE IF NOT EXISTS evaluation_usage(
        user_id TEXT NOT NULL, scope TEXT NOT NULL, calls INTEGER NOT NULL, tokens INTEGER NOT NULL,
        PRIMARY KEY(user_id,scope));
      CREATE TABLE IF NOT EXISTS evaluation_model_steps(
        job_id TEXT NOT NULL, step INTEGER NOT NULL, user_id TEXT NOT NULL, scope TEXT NOT NULL,
        fingerprint TEXT NOT NULL, token TEXT NOT NULL, reserved INTEGER NOT NULL,
        answer TEXT, actual INTEGER, test_result TEXT, PRIMARY KEY(job_id,step));
      CREATE INDEX IF NOT EXISTS pending_reservations ON evaluation_model_steps(user_id,scope) WHERE actual IS NULL;
    """)
    if "test_result" not in {r[1] for r in conn.execute("PRAGMA table_info(evaluation_model_steps)")}:
        conn.execute("ALTER TABLE evaluation_model_steps ADD COLUMN test_result TEXT")
    conn.execute("""UPDATE evaluation_jobs SET state='done',error=NULL
        WHERE kind='grade' AND state IN ('review','failed') AND EXISTS (
          SELECT 1 FROM submissions s WHERE s.id=evaluation_jobs.submission_id AND s.status='COMPLETED'
          AND s.version>1)""")
    conn.execute(f"""CREATE TRIGGER IF NOT EXISTS compact_grade_retry
        AFTER UPDATE OF state ON evaluation_jobs
        WHEN NEW.kind='grade' AND NEW.state IN ('queued','grade_v2_queued')
          AND EXISTS(SELECT 1 FROM submissions WHERE id=NEW.submission_id AND json_extract(payload,'$.template') IS NOT NULL)
        BEGIN UPDATE evaluation_jobs SET state='{GRADE_QUEUED}' WHERE id=NEW.id; END""")
    # A retry issued by a still-open v1 administrator window writes the old
    # spelling directly. Protect the grading job within that same SQLite transaction.
    conn.execute(f"""CREATE TRIGGER IF NOT EXISTS preserve_grade_queue_v3
        AFTER UPDATE OF state ON evaluation_jobs
        WHEN NEW.kind='grade' AND NEW.state='queued' AND OLD.state IN ('failed','review')
          AND (json_extract(NEW.payload,'$.rubric_version')='{grading.RUBRIC_VERSION}'
               OR json_extract(OLD.result,'$.rubric_version')='{grading.RUBRIC_VERSION}')
        BEGIN
          UPDATE evaluation_jobs SET state='{GRADE_QUEUED}',
                 payload=json_set(NEW.payload,'$.rubric_version','{grading.RUBRIC_VERSION}','$.retry',OLD.attempts)
          WHERE id=NEW.id;
        END""")


def init_app(app):
    @app.cli.command("worker")
    @click.option("--once", is_flag=True, help="处理一个待执行任务并退出")
    def worker(once):
        while True:
            found = work_once()
            if once:
                break
            if not found:
                time.sleep(0.5)


def _log(job_id, event, detail=""):
    db().execute("INSERT INTO evaluation_events(job_id,at,event,detail) VALUES(?,?,?,?)",
                 (job_id, now(), event, detail[:1800]))


def _log_ai_usage(row, state):
    """Snapshot confirmed charges in the same transaction as the terminal state."""
    conn = db()
    scope = row["exam_id"] or ("practice-" + row["problem_id"])
    usage = conn.execute("SELECT calls,tokens FROM evaluation_usage WHERE user_id=? AND scope=?",
                         (row["user_id"], scope)).fetchone()
    # Count a successful job once even when the model took multiple steps.
    # Failed/cancelled jobs may still have charged steps. Never count reservations.
    totals = conn.execute("""
        SELECT count(*) FILTER (WHERE j.state='done') AS requests,
               coalesce(sum((SELECT sum(s.actual) FROM evaluation_model_steps s
                             WHERE s.job_id=j.id)), 0) AS tokens
        FROM evaluation_jobs j
        WHERE j.user_id=? AND j.exam_id IS ? AND j.problem_id=? AND j.kind='ai'
    """, (row["user_id"], row["exam_id"], row["problem_id"])).fetchone()
    payload = json.loads(row["payload"])
    _log(row["id"], "AI 累计用量", obj({
        "scope": scope, "problem_id": row["problem_id"], "state": state,
        "thread": payload.get("thread", 0), "strength": payload.get("rules", {}).get("aiStrength"),
        "problem_requests": totals["requests"], "problem_tokens": totals["tokens"],
        "scope_requests": usage["calls"] if usage else 0, "scope_tokens": usage["tokens"] if usage else 0,
    }))


def _create(kind, user, exam_id, problem_id, payload, submission_id=None):
    jid, stamp = ident("JOB"), now()
    state = GRADE_QUEUED if kind == "grade" else "queued"
    db().execute("""INSERT INTO evaluation_jobs
        (id,kind,user_id,exam_id,problem_id,submission_id,payload,state,created,updated)
        VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (jid, kind, user, exam_id, problem_id, submission_id, obj(payload), state, stamp, stamp))
    _log(jid, "已受理", kind)
    return jid


def enqueue(submission_id, user, exam_id, problem_id):
    return _create("grade", user, exam_id, problem_id, {"rubric_version": grading.RUBRIC_VERSION}, submission_id)


def resolve_manual_grade(submission_id, stamp):
    row = db().execute("""UPDATE evaluation_jobs SET state='done',error=NULL,updated=?
        WHERE kind='grade' AND submission_id=? AND state IN ('review','failed','done') RETURNING id""",
        (stamp, submission_id)).fetchone()
    if row:
        _log(row["id"], "人工评阅完成")


def _request_context(data):
    from .exams import context
    pid = data.get("problem_version_id")
    if not isinstance(pid, str) or len(pid) > 160:
        fail(400, "请提供题目版本。")
    exam_id = data.get("exam_id")
    scope = data.get("scope")
    if not exam_id and isinstance(scope, str) and not scope.startswith("practice-"):
        exam_id = scope
    if exam_id is not None and not isinstance(exam_id, str):
        fail(400, "考试编号无效。")
    if data.get("browser") is True and data.get("async") is not True:
        fail(400, "浏览器执行需要异步任务。")
    problem, exam = context(pid, exam_id=exam_id, write=True)
    project = files(data.get("files"))
    return problem, exam, project


def _effective_strength(exam):
    if exam.get("aiMode") == "仅分析建议":
        return "low"
    return min(agent_strength(), exam.get("aiStrength", "high"), key=AGENT_STRENGTHS.index)


def _new_interactive(kind, payload, exam, problem):
    conn = db()
    reserve_write()
    exam_id = exam["id"] if exam else None
    limit = int(exam.get("publicRunLimit", 100) if exam else 100)
    if kind in ("run", "full_check") and exam:
        n = conn.execute("""SELECT count(*) FROM evaluation_jobs WHERE kind IN ('run','full_check')
                     AND exam_id=? AND user_id=? AND state NOT IN ('failed','cancelled')""",
                         (exam_id, uid())).fetchone()[0]
        if n >= limit:
            fail(429, "本场考试的公开运行次数已用尽。")
    active = conn.execute("""SELECT count(*) FROM evaluation_jobs WHERE user_id=?
                AND kind IN ('ai','run','full_check') AND state IN ('queued','running','local_queued','local_running')""", (uid(),)).fetchone()[0]
    if active >= 3:
        fail(429, "已有运行中的任务，请稍后重试。")
    # Keep only public metadata the runner needs, and the exact submitted working copy.
    meta_keys = ("id", "version", "stack", "requirements", "title", "evaluation", "entryFile",
                 "acceptance", "repository", "commands", "weights")
    if kind == "ai":
        meta_keys += ("description", "constraints", "deliverables")
    payload["problem"] = {k: problem[k] for k in meta_keys if k in problem}
    payload["rules"] = {k: exam[k] for k in ("end", "requests", "tokens", "aiMode", "aiContext", "model")
                        if exam and k in exam}
    if kind == "ai":
        # Freeze the policy alongside the task so a resumed job sees the same prompt and budget.
        if not exam:
            payload["rules"]["model"] = assistant_model() or None
        payload["rules"]["max_steps"] = agent_max_steps()
        payload["rules"]["aiStrength"] = _effective_strength(exam or {})
        if problem["id"] in UPSTREAM_IDS:
            payload["rules"]["read_size"] = 4000
        # A reset starts a fresh conversation without erasing usage or assessment records.
        draft = conn.execute("""SELECT json_extract(data,'$.thread') FROM drafts
            WHERE user_id=? AND scope=? AND problem_id=? ORDER BY version DESC LIMIT 1""",
            (uid(), exam_id or "practice-" + problem["id"], problem["id"])).fetchone()
        payload["thread"] = (draft[0] if draft else None) or 0
        # Freeze only confirmed turns from the same project, policy and permitted file scope.
        current_file = payload["active"] if exam and exam["aiContext"] == "当前文件" else None
        turns = conn.execute("""SELECT substr(json_extract(payload,'$.message'),1,400) question,
                   substr(json_extract(result,'$.text'),1,800) answer
            FROM evaluation_jobs WHERE user_id=? AND exam_id IS ? AND problem_id=? AND kind='ai' AND state='done'
              AND json_extract(payload,'$.problem.version')=? AND json_extract(payload,'$.rules.aiStrength')=?
              AND coalesce(json_extract(payload,'$.thread'),0)=?
              AND (? IS NULL OR json_extract(payload,'$.active')=?)
            ORDER BY created DESC,rowid DESC LIMIT 2""",
            (uid(), exam_id, problem["id"], problem["version"], payload["rules"]["aiStrength"],
             payload["thread"], current_file, current_file))
        payload["conversation"] = [dict(turn) for turn in turns][::-1]
    jid = _create(kind, uid(), exam_id, problem["id"], payload)
    if kind == "run":
        try:
            browser = payload.get("browser") is True
            if browser and problem["id"] in UPSTREAM_IDS:
                fail(422, "原仓题请在答题页点击完整验证。")
            local_runner.enqueue({"user_id": uid(), "exam_id": exam_id},
                                 terminal_task(payload["files"], problem, payload.get("command")), jid,
                                 browser_job=jid if browser else None)
        except ServiceFault as exc:
            fail(503, str(exc))
        conn.execute("UPDATE evaluation_jobs SET state=? WHERE id=?", ("local_running" if browser else "local_queued", jid))
    conn.commit()
    return jid


def _respond(jid, asynchronous):
    if asynchronous:
        return ok({"id": jid, "job_id": jid, "status": "queued"}, 202)
    if _job(jid)["kind"] != "run":
        work_once(jid)
    # The background worker may have claimed it between commit and this request.
    end = time.monotonic() + 100
    while True:
        row = _job(jid)
        if public_job_state(row["state"]) not in ("queued", "running") or time.monotonic() >= end:
            break
        time.sleep(.1)
    if row["state"] == "failed":
        result = json.loads(row["result"] or "{}")
        fail(result.get("http_status", 503), row["error"])
    if row["state"] == "cancelled":
        fail(409, row["error"] or "任务已中止。")
    if public_job_state(row["state"]) in ("queued", "running"):
        return ok({"id": jid, "job_id": jid, "status": public_job_state(row["state"]), "message": "任务仍在运行。"}, 202)
    return ok({**json.loads(row["result"] or "{}"), "job_id": jid, "status": row["state"]})


@bp.post("/runs")
def run():
    data = body()
    problem, exam, project = _request_context(data)
    command = data.get("command")
    if command is not None and (not isinstance(command, str) or not 1 <= len(command.strip()) <= 500):
        fail(400, "终端命令需要 1–500 个字符。")
    jid = _new_interactive("run", {"files": project, "command": command, "browser": data.get("browser") is True}, exam, problem)
    return _respond(jid, data.get("async") is True)


@bp.post("/runs/full-check")
def full_check():
    data = body()
    problem, exam, project = _request_context(data)
    if full_check_command(problem["id"]) is None:
        fail(400, "这道题可在浏览器中运行公开测试。")
    if "command" in data or "instruction" in data or "argv" in data:
        fail(400, "完整验证使用题目指定的公开命令。")
    jid = _new_interactive("full_check", {"files": project}, exam, problem)
    return _respond(jid, data.get("async") is True)


@bp.post("/ai/messages")
def ask():
    data = body()
    problem, exam, project = _request_context(data)
    msg, active = data.get("message"), data.get("active_file") or problem["entryFile"]
    if not isinstance(msg, str) or not 1 <= len(msg.strip()) <= 8000:
        fail(400, "问题需要 1–8000 个字符。")
    if not isinstance(active, str) or active not in project:
        fail(400, "当前文件不存在。")
    if exam and exam.get("aiContext") == "当前文件":
        project = {active: project[active]}
    jid = _new_interactive("ai", {"files": project, "message": msg, "active": active,
                                  "analysis_only": data.get("analysis_only") is True,
                                  "browser": data.get("browser") is True}, exam, problem)
    return _respond(jid, data.get("async") is True)


def _job(jid, *, with_payload=False):
    fields = "*" if with_payload else "id,kind,state,user_id,exam_id,problem_id,submission_id,created,updated,error,result"
    row = db().execute(f"SELECT {fields} FROM evaluation_jobs WHERE id=?", (jid,)).fetchone()
    if not row:
        fail(404, "任务不存在。")
    return row


def _authorize(row, management=False):
    if g.user["role"] == "admin":
        return
    if not management and row["user_id"] == uid():
        return
    if row["exam_id"] and g.user["role"] == "teacher":
        from .exams import manage
        manage(row["exam_id"])
        return
    fail(403, "无权查看或处理此任务。")


def _events(ids):
    events = {jid: [] for jid in ids}
    for jid, at, event, detail in db().execute("""SELECT job_id,at,event,detail FROM evaluation_events
            WHERE job_id IN (SELECT value FROM json_each(?)) ORDER BY job_id,id""", (obj(ids),)):
        events[jid].append({"at": at, "event": event, "detail": detail})
    return events


def _summary(row):
    result = {"id": row["id"], "kind": row["kind"], "status": public_job_state(row["state"]), "user_id": row["user_id"],
              "exam_id": row["exam_id"], "problem_id": row["problem_id"], "submission_id": row["submission_id"],
              "created_at": row["created"], "updated_at": row["updated"], "error": row["error"]}
    return result


@bp.get("/jobs/<jid>")
def job_detail(jid):
    row = _job(jid)
    _authorize(row, management=row["kind"] == "grade")
    result = json.loads(row["result"] or "{}")
    # Older runs may still contain terminal colors in their saved output.
    if row["kind"] == "run" and "message" in result:
        result["message"] = click.unstyle(result["message"])
    detail = {**_summary(row), "result": result, "events": _events([jid])[jid]}
    instruction = local_runner.browser_instruction(row)
    if instruction:
        detail["browser_task"] = instruction
    return ok(detail)


@bp.post("/jobs/<jid>/cancel")
def cancel(jid):
    row = _job(jid)
    _authorize(row)
    if row["kind"] == "grade":
        fail(409, "正式提交评测将继续进行。")
    changed = db().execute("""UPDATE evaluation_jobs SET state='cancelled',error='任务已中止',updated=?
                 WHERE id=? AND state IN ('queued','running','local_queued','local_running')""", (now(), jid)).rowcount
    if changed:
        if row["kind"] == "ai":
            _log_ai_usage(_job(jid, with_payload=True), "cancelled")
        _log(jid, "中止任务", uid())
    return ok({"id": jid, "status": public_job_state(_job(jid)["state"])})


@bp.get("/exams/<eid>/process-records")
def process_records(eid):
    from .exams import manage
    manage(eid)
    student = request.args.get("user_id")
    rows = db().execute("""SELECT id,kind,state,user_id,exam_id,problem_id,submission_id,created,updated,error
                FROM evaluation_jobs WHERE exam_id=? AND (? IS NULL OR user_id=?)
                ORDER BY created DESC,id DESC LIMIT 250""", (eid, student, student)).fetchall()
    events = _events([row["id"] for row in rows])
    return ok({"items": [{**_summary(row), "events": events[row["id"]]} for row in rows]})


def _claim(jid):
    conn = db()
    sql = """ FROM evaluation_jobs WHERE ((state IN ('queued','grade_v2_queued',?) AND lease<=?) OR (state IN ('running','grade_v2_running',?) AND lease<?))"""
    params = [GRADE_QUEUED, time.time(), GRADE_RUNNING, time.time()]
    if jid:
        sql += " AND id=?"
        params.append(jid)
    if not conn.execute("SELECT 1" + sql + " LIMIT 1", params).fetchone():
        return None
    # Another worker can win between the idle check and the write lock.
    conn.execute("BEGIN IMMEDIATE")
    # Under the claim lock, give grading a turn after two interactive jobs.
    streak = current_app.extensions.get("interactive_streak", 0)
    order = "(kind='grade') " + ("DESC" if streak >= 2 else "ASC")
    row = conn.execute("SELECT *" + sql + f" ORDER BY {order},created,id LIMIT 1", params).fetchone()
    if not row:
        conn.commit()
        return None
    if not jid:
        current_app.extensions["interactive_streak"] = 0 if row["kind"] == "grade" else streak + 1
    token = ident("LEASE")
    active_state = GRADE_RUNNING if row["kind"] == "grade" else "running"
    conn.execute("""UPDATE evaluation_jobs SET state=?,token=?,lease=?,attempts=attempts+1,
                 updated=? WHERE id=?""", (active_state, token, time.time()+45, now(), row["id"]))
    if row["kind"] == "grade":
        conn.execute("UPDATE submissions SET status='TESTING' WHERE id=?", (row["submission_id"],))
    conn.execute("DELETE FROM evaluation_model_steps WHERE job_id=? AND actual IS NULL", (row["id"],))
    _log(row["id"], "执行开始", "恢复中断任务" if public_job_state(row["state"]) == "running" else "")
    conn.commit()
    return row, token


def _guard(row, token):
    last = [0.0]
    def check():
        t = time.time()
        if t - last[0] < .35:
            return
        last[0] = t
        conn = db()
        item = conn.execute("SELECT state,token,lease FROM evaluation_jobs WHERE id=?", (row["id"],)).fetchone()
        if public_job_state(item["state"]) != "running" or item["token"] != token:
            raise Interrupted("任务已中止或由其他工作进程接管。")
        if row["kind"] != "grade" and row["exam_id"]:
            exam = conn.execute("SELECT end,state FROM exams WHERE id=?", (row["exam_id"],)).fetchone()
            if not exam or exam["state"] != "published":
                raise Interrupted("考试已关闭。")
            if conn.execute("SELECT 1 FROM sheets WHERE exam_id=? AND user_id=?",
                            (row["exam_id"], row["user_id"])).fetchone():
                raise Interrupted("考生已交卷。")
            deadline = datetime.fromisoformat(exam["end"].replace("Z","+00:00")).timestamp()
            if t >= deadline:
                raise Interrupted("考试已截止。")
        if item["lease"] - t < 30:
            conn.execute("UPDATE evaluation_jobs SET lease=? WHERE id=? AND token=?",
                         (t+45, row["id"], token))
            conn.commit()
    return check


def terminal_task(project, problem, command):
    if command is None:
        command = problem.get("commands", {}).get("test") or "python -m pytest -q"
    return task_payload(project, {"action": "command", "argv": ["/bin/sh", "-c", command]}, problem)


def _terminal(project, problem, command, check, workspace):
    return local_runner.dispatch(workspace, terminal_task(project, problem, command), check)


def run_result(outcome):
    code = outcome["code"]
    message = f"退出码 {code}" + (" · 超过运行限时" if outcome["timed_out"] else "")
    result = {"message": message + "\n" + click.unstyle(outcome["output"]), "exit_code": code}
    return ("done", result, "") if code == 0 else ("code_error", result, message)


class QuotaFault(ServiceFault):
    pass


LIVE_RESERVATION = """EXISTS (SELECT 1 FROM evaluation_jobs j WHERE j.id=evaluation_model_steps.job_id
    AND j.token=evaluation_model_steps.token AND j.state='running' AND j.lease>?)"""


def _usage(user_id, scope, limits):
    conn = db()
    counts = conn.execute("SELECT calls,tokens FROM evaluation_usage WHERE user_id=? AND scope=?",
                          (user_id, scope)).fetchone()
    # Confirmed step zero holds one slot across takeover. Pending steps need a live lease.
    pending = conn.execute("""SELECT count(*) FILTER (WHERE s.step=0), COALESCE(sum(s.reserved),0)
           FROM evaluation_model_steps s JOIN evaluation_jobs j ON j.id=s.job_id
           WHERE s.user_id=? AND s.scope=? AND j.state='running'
             AND ((s.step=0 AND s.actual IS NOT NULL)
                  OR (s.actual IS NULL AND j.token=s.token AND j.lease>?))""",
           (user_id, scope, time.time())).fetchone()
    return {"requests": counts["calls"] if counts else 0, "tokens": counts["tokens"] if counts else 0,
            "request_limit": limits[0], "token_limit": limits[1],
            "reserved_requests": pending[0], "reserved_tokens": pending[1]}


@bp.get("/ai/usage")
def ai_usage():
    scope = request.args.get("scope", "")
    if not scope or len(scope) > 180:
        fail(400, "请指定考试或练习范围。")
    limits = (40, 60000)
    rules = {}
    if not scope.startswith("practice-"):
        from .exams import accessible
        rules = json.loads(accessible(scope)["config"])
        limits = rules["requests"], rules["tokens"]
    settings = public_options(rules.get("model") or (ASTRA_MODEL if astra_enabled() else None))
    model = rules.get("model", settings["name"])
    return ok({**_usage(uid(), scope, limits), "strength": _effective_strength(rules), "model": model,
               "available": settings["available"] and model == settings["name"]})


def _assistant_chat(messages, output_cap, check, *, model, request_key):
    # Retry only the outbound call, keeping the step reservation and idempotency key.
    delays = (2, 5)
    for attempt in range(len(delays) + 1):
        try:
            return model_client.chat(messages, output_cap, check, model=model, request_key=request_key)
        except TransientServiceFault:
            if attempt == len(delays):
                raise
            for _ in range(delays[attempt] * 4):
                time.sleep(0.25)
                check()


def _quota_call(row, token, step, rules, messages, check):
    if not model_client.configured(rules.get("model")):
        raise ServiceFault("尚未配置模型服务，请联系教师或管理员。")
    frozen = model_client.model_name(rules.get("model"))
    conn = db()
    scope = row["exam_id"] or ("practice-" + row["problem_id"])
    limits = int(rules.get("requests", 40)), int(rules.get("tokens", 60000))
    prompt_bound = sum(len(m["content"].encode()) + 16 for m in messages) + 16
    fingerprint = hashlib.sha256(obj([frozen, messages]).encode()).hexdigest()
    conn.execute("BEGIN IMMEDIATE")
    conn.execute("DELETE FROM evaluation_model_steps WHERE actual IS NULL AND NOT " + LIVE_RESERVATION, (time.time(),))
    previous = conn.execute("""SELECT * FROM evaluation_model_steps WHERE job_id=? AND step=?""",
                            (row["id"], step)).fetchone()
    if previous and previous["actual"] is not None:
        conn.commit()
        if previous["fingerprint"] != fingerprint:
            # A pre-upgrade job may have confirmed steps under the former four-round instruction.
            if "max_steps" not in rules and messages[0]["content"] == model_client.AGENT_PROMPT:
                legacy_prompt = model_client.AGENT_PROMPT.replace("优先使用提供的当前代码", "最多四轮，优先使用提供的当前代码")
                original = [{**messages[0], "content": legacy_prompt}, *messages[1:]]
                fingerprint = hashlib.sha256(obj([frozen, original]).encode()).hexdigest()
            if previous["fingerprint"] != fingerprint:
                raise ServiceFault("中断前后项目上下文发生变化，请重新发起操作。")
        return json.loads(previous["answer"]), previous["actual"]
    live = conn.execute("""SELECT 1 FROM evaluation_jobs WHERE id=? AND state='running' AND token=?""",
                        (row["id"], token)).fetchone()
    if not live:
        conn.rollback()
        raise Interrupted("任务已中止或由其他工作进程接管。")
    usage = _usage(row["user_id"], scope, limits)
    request_limit, token_limit = limits
    output_cap = 2000
    if token_limit:
        remaining = token_limit - usage["tokens"] - usage["reserved_tokens"] - prompt_bound
        output_cap = min(output_cap, remaining)
    if (step == 0 and request_limit and usage["requests"] + usage["reserved_requests"] >= request_limit) or output_cap < 80:
        conn.commit()
        raise QuotaFault("AI 调用次数或 Token 额度不足。")
    conn.execute("""INSERT INTO evaluation_model_steps
                 (job_id,step,user_id,scope,fingerprint,token,reserved) VALUES(?,?,?,?,?,?,?)""",
                 (row["id"], step, row["user_id"], scope, fingerprint, token, prompt_bound+output_cap))
    conn.commit()
    try:
        answer, reported = _assistant_chat(messages, output_cap, check, model=frozen,
                                           request_key=f"{row['id']}-{step}-{fingerprint[:16]}")
    except model_client.InvalidModelResponse as exc:
        # An unreadable response still consumed a model call. Persist no untrusted action.
        answer, reported = None, exc.usage
    except Exception:
        conn.execute("DELETE FROM evaluation_model_steps WHERE job_id=? AND step=? AND token=? AND actual IS NULL",
                     (row["id"], step, token))
        conn.commit()
        raise
    # Providers without usage metadata consume the reserved budget, never a free turn.
    actual = reported if type(reported) is int and reported > 0 else prompt_bound + output_cap
    conn.execute("BEGIN IMMEDIATE")
    accepted = conn.execute("""UPDATE evaluation_model_steps SET answer=?,actual=?,reserved=0
          WHERE job_id=? AND step=? AND token=? AND actual IS NULL AND EXISTS (
             SELECT 1 FROM evaluation_jobs j WHERE j.id=? AND j.token=? AND j.state='running')""",
          (obj(answer), actual, row["id"], step, token, row["id"], token)).rowcount
    if accepted:
        conn.execute("""INSERT INTO evaluation_usage VALUES(?,?,0,?) ON CONFLICT(user_id,scope)
              DO UPDATE SET tokens=tokens+excluded.tokens""", (row["user_id"], scope, actual))
    conn.commit()
    if not accepted:
        raise Interrupted("任务已中止或由其他工作进程接管。")
    return answer, actual


def _agent(row, token, data, check):
    conn = db()
    jid = row["id"]
    step = -1
    replay_until = -1
    if row["attempts"]:
        replay_until = conn.execute("""SELECT coalesce(max(step),-1) FROM evaluation_model_steps
            WHERE job_id=? AND actual IS NOT NULL""", (jid,)).fetchone()[0]

    def call(index, messages):
        nonlocal step
        step = index
        return _quota_call(row, token, step, data["rules"], messages, check)

    def event(action, detail):
        if step < replay_until:
            return
        _log(jid, action, detail)
        conn.commit()

    def run_test(project):
        # A resumed worker must feed the same public result to the next confirmed model step.
        saved = conn.execute("SELECT test_result FROM evaluation_model_steps WHERE job_id=? AND step=?",
                             (jid, step)).fetchone()[0]
        if saved is not None:
            result = json.loads(saved)
        else:
            try:
                if data.get("browser"):
                    task = terminal_task(project, data["problem"], None)
                    result = local_runner.dispatch(row, task, check, browser_job=jid)
                else:
                    result = _terminal(project, data["problem"], None, check, row)
                result = {**result, "output": harness.cut_middle(result["output"], harness.TEST_OUTPUT_LIMIT)}
            except RunnerUnavailable as exc:
                result = {"error": str(exc)}
            changed = conn.execute("""UPDATE evaluation_model_steps SET test_result=?
                WHERE job_id=? AND step=? AND EXISTS (
                    SELECT 1 FROM evaluation_jobs WHERE id=? AND state='running' AND token=?)""",
                (obj(result), jid, step, jid, token)).rowcount
            conn.commit()
            if not changed:
                raise Interrupted("任务已中止或由其他工作进程接管。")
        if "error" in result:
            raise RunnerUnavailable(result["error"])
        return result

    browser_upstream = data.get("browser") and data["problem"]["id"] in UPSTREAM_IDS
    return harness.run_turn(data, call=call, run_test=None if browser_upstream else run_test,
                            event=event, check=check)


def _save_grade_stage(row, token, result, label):
    """Keep validated evidence across worker restarts and explicit retries."""
    conn = db()
    changed = conn.execute("""UPDATE evaluation_jobs SET result=?,updated=?
            WHERE id=? AND token=? AND state=?""",
            (obj(result), now(), row["id"], token, GRADE_RUNNING)).rowcount
    if not changed:
        conn.rollback()
        raise Interrupted("评分任务已由其他工作进程接管。")
    _log(row["id"], label)
    conn.commit()


def _grade(row, token, check):
    from .catalog import get_private_tests
    from .assessments import unpack
    conn = db()
    sub = conn.execute("SELECT payload,kind FROM submissions WHERE id=?", (row["submission_id"],)).fetchone()
    snapshot = unpack(sub["payload"])
    problem = snapshot["problemSnapshot"]
    result = json.loads(row["result"] or "{}")
    settings = json.loads(row["payload"])
    rubric = settings.get("rubric_version", grading.RUBRIC_VERSION)
    result.setdefault("rubric_version", rubric)
    provenance = snapshot.get("provenance", {})
    prior = result.get("dimensions", [])
    objective = [d for d in prior if d["id"] in ("D1", "D2")]
    subjective = [d for d in prior if d["id"] in ("D3", "D4", "D5", "D6")]
    notes = []
    runner_failed = False
    retryable = False
    if not objective:
        try:
            private = get_private_tests(problem["id"], problem["version"])
            if provenance.get("test_version") and grading.test_version(problem, private) != provenance["test_version"]:
                raise ValueError("隐藏验收版本与提交时不同，请恢复原版本后重评。")
            objective = objective_scores(snapshot["files"], problem, private, check)
            if objective:
                result["dimensions"] = objective + subjective
                _save_grade_stage(row, token, result, "隐藏验收结束")
            else:
                notes.append("该题目版本尚未配置隐藏验收，功能和边界两项待评。")
        except (ServiceFault, ValueError) as exc:
            runner_failed = True
            retryable = isinstance(exc, TransientServiceFault)
            notes.append(f"客观测试未完成。{exc}")
    if not subjective and model_client.configured():
        check()
        changed = conn.execute("""UPDATE submissions SET status='AI_SCORING' WHERE id=? AND EXISTS(
            SELECT 1 FROM evaluation_jobs WHERE id=? AND state=? AND token=?)""",
            (row["submission_id"], row["id"], GRADE_RUNNING, token)).rowcount
        conn.commit()
        if not changed:
            raise Interrupted("评分任务已由其他工作进程接管。")
        # A browser result or an earlier working copy cannot verify the submitted files.
        trace = [dict(r) for r in conn.execute("""SELECT updated AS at, '完整验证' AS event,
                 json_extract(result,'$.exit_code') AS exit_code FROM evaluation_jobs
                 WHERE user_id=? AND exam_id IS ? AND problem_id=? AND kind='full_check'
                   AND state IN ('done','code_error') AND updated<=?
                   AND json_extract(payload,'$.problem.version')=? AND json_extract(payload,'$.files')=?
                 ORDER BY updated DESC LIMIT 1""",
                 (row["user_id"], row["exam_id"], row["problem_id"], row["created"],
                  problem["version"], obj(snapshot["files"])))]
        frozen = snapshot.get("model")
        if not frozen and row["exam_id"]:
            cfg = conn.execute("SELECT config FROM exams WHERE id=?", (row["exam_id"],)).fetchone()
            policy = json.loads(cfg["config"])
            frozen = policy.get("gradingModel", policy["model"])
        try:
            if provenance.get("prompt_version") and grading.prompt_version() != provenance["prompt_version"]:
                raise ValueError("评分提示或量规与提交时不同，请恢复原版本后重评。")
            if rubric != grading.RUBRIC_VERSION:
                raise ValueError("此提交锁定的评分量规当前不可用，请人工复核。")
            model = model_client.model_name(frozen)
            generation = settings.get("retry", 0)
            subjective = grading.review_project(snapshot, objective, trace, check, model,
                                                f"grade-{row['id']}-{generation}")
            result.update(model=model, rubric_version=grading.RUBRIC_VERSION, dimensions=objective + subjective)
            _save_grade_stage(row, token, result, "AI 评分证据已核验")
        except (ServiceFault, ValueError) as exc:
            retryable = retryable or isinstance(exc, TransientServiceFault)
            notes.append(f"AI 评阅待处理。{exc}")
    elif not subjective:
        notes.append("尚未配置评分模型，请管理员在 AI 服务设置中配置后重评。")
    result["dimensions"] = objective + subjective
    if any(d.get("skipped") for d in objective):
        notes.append("原仓测试存在跳过项，请教师确认未覆盖的行为。")
        return "review", result, " ".join(notes)
    if problem.get("requiresHumanReview") and sub["kind"] == "final":
        config = conn.execute("SELECT config FROM exams WHERE id=?", (row["exam_id"],)).fetchone()
        if config and not json.loads(config["config"])["personal"]:
            notes.append("请教师对照提交的独立诊断、方案取舍、区分性用例及实测结果确认成绩。")
            if objective and subjective:
                return "review", result, " ".join(notes)
    if objective and subjective:
        return "done", result, ""
    if retryable:
        result["retry_transient"] = True
    return ("failed" if runner_failed and not subjective else "review"), result, " ".join(notes)


def _finish(row, token, state, result, reason):
    conn = db()
    conn.execute("BEGIN IMMEDIATE")
    if row["kind"] == "grade" and state == "failed" and "dimensions" not in result:
        saved = conn.execute("SELECT result FROM evaluation_jobs WHERE id=? AND token=?", (row["id"], token)).fetchone()
        if saved and saved["result"]:
            result = json.loads(saved["result"])
    if row["kind"] != "grade" and row["exam_id"]:
        exam = conn.execute("SELECT state,end FROM exams WHERE id=?", (row["exam_id"],)).fetchone()
        sealed = conn.execute("SELECT 1 FROM sheets WHERE exam_id=? AND user_id=?",
                              (row["exam_id"], row["user_id"])).fetchone()
        if not exam or sealed or exam["state"] != "published" or datetime.fromisoformat(exam["end"].replace("Z","+00:00")).timestamp() <= time.time():
            state, result, reason = "cancelled", {}, "考试已截止、已关闭或考生已交卷。"
    due = 0
    if row["kind"] == "grade" and result.pop("retry_transient", False) and state in ("failed", "review"):
        count = result.get("automatic_retries", 0)
        if count < 2:
            delay = (15, 45)[count]
            result["automatic_retries"] = count + 1
            due, state = time.time() + delay, GRADE_QUEUED
            reason = f"暂时性服务故障，{delay} 秒后自动重试（{count + 1}/2）。{reason}"
        else:
            state = "review"
            reason = f"两次自动重试后仍需教师处理。{reason}"
    changed = conn.execute("""UPDATE evaluation_jobs SET state=?,result=?,error=?,updated=?,token=NULL,lease=?
            WHERE id=? AND token=? AND state IN ('running',?)""",
            (state, obj(result), reason, now(), due, row["id"], token, GRADE_RUNNING)).rowcount
    if changed:
        # Commit the charge and the successful reply together, once per job.
        if row["kind"] == "ai" and state == "done":
            scope = row["exam_id"] or ("practice-" + row["problem_id"])
            conn.execute("UPDATE evaluation_usage SET calls=calls+1 WHERE user_id=? AND scope=?",
                         (row["user_id"], scope))
        if row["kind"] == "ai":
            _log_ai_usage(row, state)
        if row["kind"] == "run":
            _log(row["id"], "本机任务结束", "本机请求已结束")
        else:
            _log(row["id"], "自动重试已排程" if due else STATES[public_job_state(state)], reason or result.get("message", "")[:400])
        if row["kind"] == "grade":
            dims = result.get("dimensions", [])
            status = {GRADE_QUEUED: "QUEUED", "review": "PENDING_REVIEW", "failed": "SYSTEM_FAILED", "done": "COMPLETED"}[state]
            scores = obj([d["score"] for d in dims]) if state == "done" else None
            conn.execute("""UPDATE submissions SET status=?,scores=?,evidence=?,graded_at=?
                            WHERE id=?""", (status, scores, obj(dims), now() if scores else None,
                                            row["submission_id"]))
    conn.commit()


def work_once(jid=None):
    claimed = _claim(jid)
    if not claimed:
        return False
    row, token = claimed
    check = _guard(row, token)
    try:
        check()
        data = json.loads(row["payload"])
        if row["kind"] == "grade":
            state, result, reason = _grade(row, token, check)
        elif row["kind"] == "ai":
            result, state, reason = _agent(row, token, data, check), "done", ""
        elif row["kind"] == "full_check":
            from .sandbox import sandbox
            command = full_check_command(row["problem_id"])
            if not command:
                raise ServiceFault("此题没有原仓完整验证。")
            outcome = sandbox(data["files"], {"action": "command", "argv": command}, data["problem"], check)
            state, result, reason = run_result(outcome)
        else:
            outcome = _terminal(data["files"], data["problem"], data.get("command"), check, row)
            state, result, reason = run_result(outcome)
        check()
    except Interrupted as exc:
        state, result, reason = "cancelled", {}, str(exc)
    except QuotaFault as exc:
        state, result, reason = "failed", {"http_status": 429}, str(exc)
    except ServiceFault as exc:
        state, result, reason = "failed", {}, str(exc)
    except Exception:
        # Avoid leaking host paths, hidden tests, provider responses or source into learner-visible messages.
        from flask import current_app
        current_app.logger.exception("评测任务执行失败 job=%s", row["id"])
        state, result, reason = "failed", {}, "工作进程异常，请联系教师查看任务并重评。"
    if db().in_transaction:
        db().rollback()
    _finish(row, token, state, result, reason)
    return True


@bp.get("/admin/tasks")
def list_tasks():
    require("teacher", "admin")
    conn = db()
    if not conn.in_transaction:
        conn.execute("BEGIN")
    # Only exam owners can inspect class jobs. Administrators also see practice and personal mocks.
    scope = " FROM evaluation_jobs j"
    bindings = []
    if g.user["role"] != "admin":
        scope += """ JOIN exams x ON j.exam_id=x.id WHERE x.owner_id=?
                     AND json_extract(x.config,'$.personal')=0"""
        bindings.append(uid())
    updated = now()
    timestamp = datetime.fromisoformat(updated)
    cutoff = [(timestamp - timedelta(seconds=seconds)).isoformat(timespec="milliseconds") for seconds in (60, 180)]
    grouped = conn.execute("SELECT j.kind,j.state,count(*) n,sum(j.updated<?) over60,sum(j.updated<?) over180"
                           + scope + " GROUP BY j.kind,j.state", [*cutoff, *bindings])
    counts = {state: 0 for state in STATES}
    queued_by_kind = {"grade": 0, "ai": 0, "run": 0, "full_check": 0}
    over60 = over180 = 0
    for group in grouped:
        state = public_job_state(group["state"])
        counts[state] = counts.get(state, 0) + group["n"]
        if state == "queued":
            queued_by_kind[group["kind"]] += group["n"]
            over60 += group["over60"]
            over180 += group["over180"]
    rows = conn.execute("""SELECT j.id,j.kind,j.state,j.user_id,j.exam_id,j.problem_id,j.submission_id,
                                 j.created,j.updated,j.error,j.attempts,
                                 (SELECT s.status FROM submissions s WHERE s.id=j.submission_id) AS submission_stage""" + scope
                        + " ORDER BY j.created DESC,j.id DESC LIMIT 250", bindings)
    items = []
    for row in rows:
        item = _summary(row)
        state = item["status"]
        stage = row["submission_stage"] if row["kind"] == "grade" else None
        if not stage and state == "running":
            stage = "AI_SCORING" if row["kind"] == "ai" else "TESTING"
        item.update(stage=stage,
                    state=state, status=STATES[state], reason=row["error"] or "",
                    retries=max(0, row["attempts"]-1), type="code" if row["state"] == "code_error" else "system",
                    wait=max(0, round(timestamp.timestamp() - datetime.fromisoformat(row["updated"]).timestamp())))
        items.append(item)
    return ok({"items": items, "total": sum(counts.values()), "counts": counts, "queued_by_kind": queued_by_kind,
               "queued_over_60": over60, "queued_over_180": over180, "updated_at": updated,
               "capacity": capacity.current_capacity()})


@bp.get("/admin/monitoring/summary")
def monitoring():
    require("admin")
    counts = {}
    for stored, count in db().execute("SELECT state,count(*) FROM evaluation_jobs GROUP BY state"):
        state = public_job_state(stored)
        counts[state] = counts.get(state, 0) + count
    return ok({"counts": counts, "updated_at": now()})


@bp.post("/admin/tasks/<jid>/retry")
@bp.post("/admin/tasks/<jid>/manual-review")
def reset_job(jid):
    row = _job(jid, with_payload=True)
    _authorize(row, management=True)
    data = body()
    reason = data.get("reason")
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 1000:
        fail(400, "请填写 1–1000 字的处理原因。")
    manual = request.path.endswith("manual-review")
    if row["kind"] != "grade" or row["state"] not in ("failed", "review"):
        fail(409, "仅可处理失败或待复核的正式评测任务。")
    reserve_write()
    sub = db().execute("SELECT status FROM submissions WHERE id=?", (row["submission_id"],)).fetchone()
    if not sub or sub["status"] not in ("PENDING_REVIEW", "SYSTEM_FAILED"):
        fail(409, "成绩已完成或评测状态已变更。")
    if row["exam_id"]:
        exam = db().execute("SELECT published_at,config FROM exams WHERE id=?", (row["exam_id"],)).fetchone()
        if exam["published_at"] and not json.loads(exam["config"])["personal"]:
            fail(409, "成绩已发布。")
    if not manual and row["attempts"] >= 3:
        fail(409, "已重试两次，请转人工复核。")
    state = "review" if manual else GRADE_QUEUED
    payload = json.loads(row["payload"])
    if not manual:
        payload.setdefault("rubric_version", grading.RUBRIC_VERSION)
        payload["retry"] = row["attempts"]
    changed = db().execute("""UPDATE evaluation_jobs SET state=?,updated=?,error=?,payload=?
            WHERE id=? AND state=? AND attempts=?""",
            (state, now(), reason, obj(payload), jid, row["state"], row["attempts"])).rowcount
    if not changed:
        fail(409, "任务状态已更改。")
    db().execute("UPDATE submissions SET status=? WHERE id=?",
                 ("PENDING_REVIEW" if manual else "QUEUED", row["submission_id"]))
    _log(jid, "转人工评阅" if manual else "重新评测", reason)
    audit("转人工评阅" if manual else "重新评测", f"{jid} {reason}")
    return ok({"id": jid, "status": public_job_state(state)})
