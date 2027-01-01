"""Exam rules, participant snapshots, editor leases and atomic hand-in."""
import json
import math
import re
import time
from datetime import datetime, timedelta, timezone

from functools import lru_cache

from flask import Blueprint, current_app, g, request

from . import catalog, curriculum
from .ai_settings import AGENT_STRENGTHS, ASTRA_MODEL, assistant_model, astra_enabled, model_options
from .core import audit, body, db, digest, fail, files, ident, now, obj, ok, require, reserve_write, string, uid

bp = Blueprint("exams", __name__)
MAX_QUESTIONS = 20
SUMMARY = "json_remove(snapshots," + ",".join(f"'$[{i}].files'" for i in range(MAX_QUESTIONS)) + ")"


def init_db(conn):
    current_app.extensions["exam_question"] = lru_cache(maxsize=24)(_read_question)
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS exams(id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES users(id),
      start TEXT NOT NULL,end TEXT NOT NULL,state TEXT NOT NULL,config TEXT NOT NULL,snapshots TEXT NOT NULL,
      published_at TEXT);
    CREATE TABLE IF NOT EXISTS participants(exam_id TEXT NOT NULL REFERENCES exams(id),user_id TEXT NOT NULL
      REFERENCES users(id),PRIMARY KEY(exam_id,user_id));
    CREATE TABLE IF NOT EXISTS leases(exam_id TEXT,user_id TEXT,client TEXT,token TEXT,until INTEGER,
      PRIMARY KEY(exam_id,user_id));
    CREATE TABLE IF NOT EXISTS drafts(user_id TEXT,scope TEXT,problem_id TEXT,version INTEGER,data TEXT,
      PRIMARY KEY(user_id,scope,problem_id,version));
    CREATE INDEX IF NOT EXISTS draft_activity ON drafts(scope,user_id);
    CREATE TABLE IF NOT EXISTS sheets(exam_id TEXT,user_id TEXT,id TEXT UNIQUE,data TEXT,created_at TEXT,
      PRIMARY KEY(exam_id,user_id));
    CREATE INDEX IF NOT EXISTS exam_dates ON exams(state,end);
    """)
    conn.execute(f"CREATE INDEX IF NOT EXISTS exam_summary ON exams(id,{SUMMARY})")
    # Old drafts stored only the unique classroom name. Bind the current class before a rename.
    conn.execute("""UPDATE exams AS e SET config=json_set(config,'$.classId',
            (SELECT c.id FROM classes c WHERE c.name=json_extract(e.config,'$.className')))
        WHERE state='draft' AND json_type(config,'$.classId') IS NULL
            AND json_extract(config,'$.personal')=0
            AND EXISTS (SELECT 1 FROM classes c WHERE c.name=json_extract(e.config,'$.className'))""")

    curriculum.refresh_readmes(conn)


def iso(value):
    try:
        date = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if date.tzinfo is None:
            raise ValueError()
        return date.astimezone(timezone.utc).isoformat(timespec="milliseconds")
    except (ValueError, TypeError, AttributeError, OverflowError):
        fail(422, "考试时间必须包含时区")


def weights(values, n, positive=True):
    if (not isinstance(values, list) or len(values) != n
            or any(type(x) not in (int, float) or not math.isfinite(x) or not 0 <= x <= 100
                   or (positive and x == 0) for x in values)
            or not math.isclose(sum(values), 100, abs_tol=0.000001)):
        fail(422, "请检查权重项数及范围，各项合计须为 100%")
    return values


EXAM_SQL = """SELECT e.id,e.start,e.end,e.state,e.owner_id,e.config,e.published_at,
    p.user_id IS NOT NULL participating,s.id receipt
    FROM exams e LEFT JOIN participants p ON p.exam_id=e.id AND p.user_id=:user
    LEFT JOIN sheets s ON s.exam_id=e.id AND s.user_id=:user"""


def exam_row(exam_id):
    row = db().execute(EXAM_SQL + " WHERE e.id=:eid", {"user": uid(), "eid": exam_id}).fetchone()
    if row is None:
        fail(404, "考试不存在")
    return dict(row)


def manager(row):
    return g.user["role"] == "admin" or (g.user["role"] == "teacher" and row["owner_id"] == uid()
                                          and not json.loads(row["config"])["personal"])


def manage(exam_id):
    row = exam_row(exam_id)
    if not manager(row):
        fail(403, "无权管理此考试")
    return row


def exam_windows(clock):
    # The frozen roster still applies after early submission or removal from the class.
    windows = db().execute("""SELECT e.id,e.start,e.end FROM exams e JOIN participants p ON e.id=p.exam_id
        WHERE p.user_id=? AND e.state='published' AND e.end>? AND json_extract(e.config,'$.personal')=0""",
                           (uid(), clock)).fetchall()
    active_ids = [r["id"] for r in windows if r["start"] <= clock]
    change = min((r["end"] if r["start"] <= clock else r["start"] for r in windows), default=None)
    return active_ids, change


def accessible(exam_id):
    row = exam_row(exam_id)
    if not manager(row) and not row["participating"]:
        fail(404, "考试不存在")
    return row


def display_status(row):
    if row["state"] == "draft":
        return "草稿"
    if row["state"] == "cancelled":
        return "已归档"
    if row["published_at"]:
        return "成绩已发布"
    if now() < row["start"]:
        return "已发布"
    return "已结束" if now() >= row["end"] else "进行中"


def sheet_data(exam_id, user, pid=None, problems=None):
    row = db().execute("SELECT data FROM sheets WHERE exam_id=? AND user_id=?", (exam_id, user)).fetchone()
    if not row:
        return None
    sheet = json.loads(row[0])
    # Older receipts embed full drafts. New receipts pin immutable draft revisions.
    versions = sheet.pop("draftVersions", None)
    if versions is not None:
        sheet["drafts"] = {}
        if pid:
            versions = {pid: versions[pid]} if pid in versions else {}
        if versions:
            templates = {p["id"]: p for p in problems or snapshots(exam_id)}
            rows = db().execute("""SELECT problem_id,data FROM drafts WHERE user_id=? AND scope=?
                AND (problem_id,version) IN (SELECT key,value FROM json_each(?))""", (user, exam_id, obj(versions)))
            sheet["drafts"] = {key: draft_data(raw, key, templates[key]) for key, raw in rows}
            if sheet["drafts"].keys() != versions.keys():
                fail(409, "已交答卷对应的草稿版本缺失，请联系教师恢复。")
    elif pid:
        sheet["drafts"] = {key: d for key, d in sheet["drafts"].items() if key == pid}
    return sheet


def snapshots(eid, summary=False):
    sql = f"SELECT {SUMMARY} FROM exams INDEXED BY exam_summary" if summary else "SELECT snapshots FROM exams"
    return json.loads(db().execute(sql + " WHERE id=?", (eid,)).fetchone()[0])


def _read_question(eid, index):
    raw = db().execute("SELECT json_extract(snapshots,?) FROM exams WHERE id=?", (f"$[{index}]", eid)).fetchone()[0]
    return json.loads(raw) if raw else None


def question(row, pid):
    # Only published snapshots are immutable. Never share per-user flags such as hasSolution.
    read = current_app.extensions["exam_question"] if row["state"] == "published" else _read_question
    for i, ref in enumerate(json.loads(row["config"])["problemIds"]):
        if catalog.version_parts(ref, None)[0] == pid:
            p = read(row["id"], i)
            if p and p["id"] == pid:
                return p.copy()
    fail(409, "题目或版本与考试发布快照不符")


def editable_config(row):
    return {**json.loads(row["config"]), "start": row["start"], "end": row["end"]}


def problem_weights(config):
    # Draft selection may pin a version. Drafts, submissions and browser routes use project IDs.
    weights_by_id = {}
    for ref, weight in zip(config["problemIds"], config["weights"]):
        project, _ = catalog.version_parts(ref, None)
        weights_by_id[project] = weights_by_id.get(project, 0) + weight
    return weights_by_id


def add_rosters(papers):
    own = {p["id"]: p for p in papers if p["canManage"]}
    if not own:
        return
    for paper in own.values():
        paper.update(participantIds=[], submittedCount=0)
    for eid, user, handed in db().execute("""SELECT p.exam_id,p.user_id,s.id IS NOT NULL
        FROM participants p LEFT JOIN sheets s USING(exam_id,user_id)
        WHERE p.exam_id IN (SELECT value FROM json_each(?)) ORDER BY p.exam_id,p.user_id""", (obj(list(own)),)):
        own[eid]["participantIds"].append(user)
        own[eid]["submittedCount"] += handed


def exam_data(row, detail=True, pid=None):
    data = editable_config(row)
    data["aiStrength"] = "low" if data.get("aiMode") == "仅分析建议" else data.get("aiStrength", "high")
    by_id = problem_weights(data)
    manages_exam = manager(row)
    open_paper = manages_exam or (row["state"] == "published" and now() >= row["start"])
    disclose_selection = open_paper or data["personal"]
    data.update(id=row["id"], problemCount=len(by_id), problemIds=list(by_id) if disclose_selection else [],
                weights=list(by_id.values()) if disclose_selection else [], status=display_status(row),
                published=bool(row["published_at"]), publishedAt=row["published_at"], rulesVersion="1",
                serverTime=now(), canManage=manages_exam, participating=bool(row["participating"]))
    if detail:
        add_rosters([data])
    if not manages_exam:
        data.pop("selectedParticipants", None)
    if row["receipt"]:
        data["receipt"] = row["receipt"]
    if not detail or not open_paper:
        return data
    if request.args.get("view") == "summary":
        data["snapshots"] = snapshots(row["id"], summary=True)
    else:
        data["snapshots"] = [question(row, pid)] if pid else snapshots(row["id"])
        if row["receipt"]:
            data["finalDrafts"] = sheet_data(row["id"], uid(), pid, data["snapshots"])["drafts"]
        elif pid and data["participating"]:
            data["currentDraft"] = saved(uid(), row["id"], pid, compact=True)
    if row["receipt"] and (data["personal"] or (data["published"] and data.get("showSolutions"))):
        refs = [(p["id"], p["version"]) for p in data["snapshots"]]
        found = set(map(tuple, db().execute("""SELECT problem_id,version FROM problem_solutions
            WHERE (problem_id,version) IN (SELECT json_extract(value,'$[0]'),json_extract(value,'$[1]') FROM json_each(?))""",
                                          (obj(refs),))))
        for p, ref in zip(data["snapshots"], refs):
            p["hasSolution"] = ref in found
    if data["participating"] and not row["receipt"] and data["status"] == "进行中" and not pid:
        data["resumeProblemId"] = last_progress(row, data["snapshots"])
    return data


def build(data, personal):
    pids = data.get("problemIds")
    if (not isinstance(pids, list) or not 1 <= len(pids) <= MAX_QUESTIONS
            or any(not isinstance(p, str) for p in pids)
            or len({catalog.version_parts(p, None)[0] for p in pids}) != len(pids)):
        fail(422, "应选 1–20 道不重复的工程题")
    minutes = data.get("durationMinutes") if not personal else None
    if minutes is None:
        start, end = iso(data.get("start")), iso(data.get("end"))
        if start >= end or end <= now():
            fail(422, "请选择有效考试时段")
    else:
        if type(minutes) is not int or not 1 <= minutes <= 1440:
            fail(422, "考试时长须为1至1440分钟的整数")
        start = now()
        end = (datetime.fromisoformat(start) + timedelta(minutes=minutes)).isoformat(timespec="milliseconds")
    room = None if personal else catalog.managed_class(data.get("classId") or string(data.get("className"), "班级", 100))
    name = "个人模拟 · 仅自己可见" if personal else room["name"]
    members = [uid()] if personal else catalog.class_roster(room["id"])
    roster = data.get("selectedParticipants")
    if not personal and roster is not None:
        if (not isinstance(roster, list) or not roster or any(not isinstance(u, str) for u in roster)
                or len(set(roster)) != len(roster) or not set(roster).issubset(members)):
            fail(422, "指定考生须来自当前班级且不能重复。")
        members = roster
    snaps = [catalog.get_problem(p) for p in pids]
    if personal and any(p["bank"] == "内置题库" for p in snaps):
        fail(422, "个人模拟请选择有权使用的私有题库")
    config = {"title": string(data.get("title"), "考试名称", 80), "className": name,
              "problemIds": pids, "weights": weights(data.get("weights"), len(pids)), "personal": personal,
              "model": string(data.get("model", "course-coder-v1"), "模型名称", 120),
              "leaderboard": bool(data.get("leaderboard")) and not personal}
    if room:
        config["classId"] = room["id"]
    if minutes is not None:
        config["durationMinutes"] = minutes
    public_board = data.get("publicLeaderboard", False)
    if type(public_board) is not bool:
        fail(422, "公开匿名榜设置须为布尔值")
    config["publicLeaderboard"] = public_board and config["leaderboard"] and not personal
    if not personal and roster is not None:
        config["selectedParticipants"] = roster
    if config["model"] == "course-coder-v1":
        config["model"] = assistant_model() or config["model"]
    if config["model"] == ASTRA_MODEL and astra_enabled():
        config["gradingModel"] = model_options()["name"] or "course-coder-v1"
    for field, default, maximum in (("requests", 30, 500), ("tokens", 30000, 2000000), ("submissionLimit", 5, 100), ("publicRunLimit", 100, 500)):
        # Zero means unlimited only for the two staff-controlled exam budgets.
        classroom_ai = not personal and field in ("requests", "tokens")
        if classroom_ai:
            default, maximum = 0, 2**53 - 1
        val = data.get(field, default)
        minimum = 0 if classroom_ai else 1
        if type(val) is not int or not minimum <= val <= maximum:
            fail(422, f"{field} 超出范围")
        config[field] = val
    for field, choices in (("aiContext", ("项目文件", "当前文件")), ("aiMode", ("对话与代码建议", "仅分析建议"))):
        value = data.get(field, choices[0])
        if value not in choices:
            fail(422, "AI 规则无效")
        config[field] = value
    strength = data.get("aiStrength", "high")
    if strength not in AGENT_STRENGTHS:
        fail(422, "AI 辅助强度应为 low、medium 或 high")
    if config["aiMode"] == "仅分析建议" or strength == "low":
        strength, config["aiMode"] = "low", "仅分析建议"
    config["aiStrength"] = strength
    deliverables = data.get("deliverables", ["项目代码与测试", "验证说明"])
    if not isinstance(deliverables, list) or len(deliverables) > 20:
        fail(422, "交付物格式无效")
    config["deliverables"] = [string(d, "交付物", 120) for d in deliverables]
    return config, start, end, snaps, members


def members_snapshot(eid, members):
    db().executemany("INSERT INTO participants VALUES(?,?)", [(eid, m) for m in members])


@bp.route("/exams", methods=["GET", "POST"])
@bp.post("/mock-exams")
def exams():
    if request.method == "GET":
        rows = [dict(r) for r in db().execute(EXAM_SQL + """
            WHERE (e.owner_id=:user AND :role='teacher') OR :role='admin' OR p.user_id IS NOT NULL
            ORDER BY e.start DESC""", {"user": uid(), "role": g.user["role"]})]
        for row in rows:
            close_if_due(row)
        papers = [exam_data(row, False) for row in rows]
        add_rosters(papers)
        return ok(papers)
    data = body()
    personal = request.path.endswith("/mock-exams") or data.get("personal") is True
    if not personal or "aiStrength" in data or data.get("aiMode", "对话与代码建议") != "对话与代码建议":
        require("teacher", "admin")
    reserve_write()
    config, start, end, snaps, members = build(data, personal)
    eid = ident("EX")
    state = "published" if personal or data.get("status") in ("已发布", "进行中") else "draft"
    if state == "published" and not members:
        fail(422, "考试名单为空，请先添加班级成员")
    db().execute("INSERT INTO exams VALUES(?,?,?,?,?,?,?,NULL)",
                 (eid, uid(), start, end, state, obj(config), obj(snaps)))
    if state == "published":
        members_snapshot(eid, members)
    audit("创建考试", config["title"])
    return ok(exam_data(exam_row(eid)), 201)


@bp.route("/exams/<eid>", methods=["GET", "PATCH"])
def exam_detail(eid):
    if request.method == "GET":
        row = accessible(eid)
        close_if_due(row)
        return ok(exam_data(row, pid=request.args.get("problem")))
    reserve_write()
    row = manage(eid)
    if row["state"] != "draft":
        fail(409, "仅草稿可修改")
    previous, changes = editable_config(row), body()
    if "aiStrength" in changes and "aiMode" not in changes:
        previous.pop("aiMode", None)
    elif "aiMode" in changes and "aiStrength" not in changes and changes["aiMode"] != previous.get("aiMode"):
        previous.pop("aiStrength", None)
    previous_ids = list(problem_weights(previous))
    if changes.get("problemIds") == previous_ids and len(previous["problemIds"]) == len(previous_ids):
        changes.pop("problemIds")  # An unchanged browser selection retains the draft's pinned versions.
    if "className" in changes and changes["className"] != previous["className"] and "classId" not in changes:
        previous.pop("classId", None)
    cfg, start, end, snaps, _ = build({**previous, **changes}, False)
    db().execute("UPDATE exams SET config=?,start=?,end=?,snapshots=? WHERE id=?", (obj(cfg), start, end, obj(snaps), eid))
    return ok(exam_data(exam_row(eid)))


@bp.post("/exams/<eid>/publish")
def publish(eid):
    reserve_write()
    row = manage(eid)
    if row["state"] != "draft":
        fail(409, "仅草稿可以发布")
    cfg, start, end, snaps, members = build(editable_config(row), False)
    if not members:
        fail(422, "考试名单为空")
    members_snapshot(eid, members)
    db().execute("UPDATE exams SET state='published',start=?,end=?,config=?,snapshots=? WHERE id=?",
                 (start, end, obj(cfg), obj(snaps), eid))
    audit("发布考试", cfg["title"])
    return ok(exam_data(exam_row(eid)))


@bp.post("/exams/<eid>/cancel")
def cancel(eid):
    reserve_write()
    row = manage(eid)
    if row["state"] != "draft" and (row["state"] != "published" or now() >= row["start"]):
        fail(409, "仅可取消尚未开考的场次")
    audit("取消考试", string(body().get("reason"), "原因", 1000))
    db().execute("UPDATE exams SET state='cancelled' WHERE id=?", (eid,))
    return ok(exam_data(exam_row(eid)))


@bp.get("/exams/<eid>/clock")
def clock(eid):
    row = accessible(eid)
    return ok({"server_time": now(), "deadline": row["end"]})


@bp.get("/exams/<eid>/progress")
def progress(eid):
    row = manage(eid)
    running = row["state"] == "published" and row["start"] <= now() < row["end"]
    rows = db().execute("""SELECT p.user_id,u.nickname,l.until,s.created_at submitted_at,
            json_extract(d.data,'$.updatedAt') saved_at FROM participants p JOIN users u ON u.id=p.user_id
        LEFT JOIN leases l ON l.exam_id=p.exam_id AND l.user_id=p.user_id
        LEFT JOIN sheets s ON s.exam_id=p.exam_id AND s.user_id=p.user_id
        LEFT JOIN drafts d ON d.rowid=(SELECT max(rowid) FROM drafts WHERE scope=p.exam_id AND user_id=p.user_id)
        WHERE p.exam_id=? ORDER BY u.nickname,p.user_id""", (eid,))
    items = [{"user_id": r["user_id"], "nickname": r["nickname"], "saved_at": r["saved_at"],
              "submitted_at": r["submitted_at"],
              "online": running and not r["submitted_at"] and (r["until"] or 0) > time.time()} for r in rows]
    return ok({"items": items, "total": len(items), "online": sum(i["online"] for i in items),
               "submitted": sum(bool(i["submitted_at"]) for i in items), "server_time": now()})


def active(row):
    if not row["participating"]:
        fail(403, "当前账户不在考试名单")
    if row["state"] != "published" or not row["start"] <= now() < row["end"] or row["receipt"]:
        fail(409, "当前考试不可作答")


def writer(row):
    active(row)
    lease = db().execute("SELECT * FROM leases WHERE exam_id=? AND user_id=?", (row["id"], uid())).fetchone()
    if not lease or lease["until"] <= time.time() or lease["token"] != request.headers.get("X-Exam-Session"):
        fail(409, "请重新进入考试，或关闭其他写入会话")


@bp.post("/exams/<eid>/sessions")
def checkin(eid):
    reserve_write()
    row = accessible(eid)
    if not row["participating"]:
        fail(403, "当前账户不在考试名单")
    close_if_due(row)
    data = body()
    client = string(data.get("client_id"), "页面标识", 120)
    locked = row["receipt"] or row["end"] <= now()
    if not locked:
        active(row)
    previous = db().execute("SELECT * FROM leases WHERE exam_id=? AND user_id=?", (eid, uid())).fetchone()
    readonly = bool(locked or (previous and previous["client"] != client and previous["until"] > time.time()))
    token = None
    if not readonly:
        # A reloaded document must survive a delayed release from its predecessor.
        reuse = previous and previous["client"] == client and data.get("fresh_document") is not True
        token = previous["token"] if reuse else ident("SES")
        db().execute("INSERT OR REPLACE INTO leases VALUES(?,?,?,?,?)", (eid, uid(), client, token, int(time.time()) + 90))
    return ok({"server_time": now(), "end_time": row["end"], "session_id": token, "read_only": readonly, "rules_version": "1"})


@bp.delete("/exams/<eid>/sessions")
def relinquish(eid):
    db().execute("DELETE FROM leases WHERE exam_id=? AND user_id=? AND token=?", (eid, uid(), request.headers.get("X-Exam-Session")))
    return ok(None)


def context(problem_version_id, exam_id=None, write=False):
    ref = string(problem_version_id, "题目版本", 150)
    pid, _, version = ref.partition("@")
    if not exam_id:
        return catalog.get_problem(pid, version or None), None
    row = accessible(string(exam_id, "考试编号", 120))
    if write:
        writer(row)
    elif not manager(row) and (row["state"] != "published" or row["start"] > now()):
        fail(403, "未到考试开放时间")
    problem = question(row, pid)
    if version and problem["version"] != version:
        fail(409, "题目或版本与考试发布快照不符")
    return problem, {**editable_config(row), "id": row["id"], "participating": row["participating"],
                     "receipt": row["receipt"], "published": bool(row["published_at"])}


@bp.get("/problems/<pid>/solution")
def read_solution(pid):
    clock = now()
    locked, change = exam_windows(clock)
    if locked:
        fail(403, "考试期间暂不开放参考题解，提前交卷后仍需等待考试结束")
    version = request.args.get("version")
    eid = request.args.get("exam")
    if eid:
        problem, paper = context(pid + ("@" + version if version else ""), eid)
        if paper["personal"]:
            if not paper.get("receipt"):
                fail(403, "模拟考试交卷后可查看题解")
        elif not paper["published"] or not paper.get("showSolutions") or paper["end"] > clock:
            fail(403, "本场考试尚未开放参考题解")
        pid, version = problem["id"], problem["version"]
    else:
        pid, version = catalog.version_parts(pid, version)
        current = catalog.practice_version(pid)
        if not current or (version and version != current):
            fail(404, "题目版本不存在或当前不可用")
        version = current
    # A practice link must respect the release policy of the same frozen exam question.
    withheld = db().execute("""SELECT 1 FROM exams e JOIN participants p ON p.exam_id=e.id
        WHERE p.user_id=? AND e.state='published' AND e.end<=? AND json_extract(e.config,'$.personal')=0
        AND (e.published_at IS NULL OR NOT coalesce(json_extract(e.config,'$.showSolutions'),0))
        AND EXISTS (SELECT 1 FROM json_each(e.config,'$.problemIds') item
            WHERE item.value IN (?,?) AND json_extract(e.snapshots,'$['||item.key||'].version')=?) LIMIT 1""",
                            (uid(), clock, pid, pid + "@" + version, version)).fetchone()
    if withheld:
        fail(403, "本题需等待教师开放参考题解")
    content = catalog.solution_text(pid, version)
    if not content:
        fail(404, "本题暂无参考题解")
    return ok({"content": content, "serverTime": clock, "nextChange": change})


def saved(user, scope, pid, version=None, *, problem=None, compact=False):
    sql = "SELECT data FROM drafts WHERE user_id=? AND scope=? AND problem_id=?"
    args = [user, scope, pid]
    if version is not None:
        sql += " AND version=?"
        args.append(version)
    r = db().execute(sql + " ORDER BY version DESC LIMIT 1", args).fetchone()
    return draft_data(r[0], pid, problem, compact) if r else None


def draft_data(raw, pid, problem, compact=False):
    draft = json.loads(raw)
    draft.pop("answered", None)
    draft.pop("codeSha256", None)
    return draft if compact else expand_draft(draft, pid, problem)


def expand_draft(draft, pid, problem=None):
    if base := draft.pop("baseVersion", None):
        # Each revision refers directly to a frozen public template, never to another draft.
        if problem and problem["version"] == base:
            draft["files"] = problem["files"] | draft["files"]
            return draft
        stored = db().execute("SELECT metadata FROM problem_versions WHERE problem_id=? AND version=?",
                              (pid, base)).fetchone()
        if not stored:
            fail(409, "草稿对应的原始工程不可用，请联系教师恢复。")
        draft["files"] = json.loads(stored[0])["files"] | draft["files"]
    return draft


def has_progress(draft, problem):
    return bool(draft["files"] != problem["files"] or draft.get("explanation", "").strip() or draft.get("aiHistory"))


def last_progress(row, snapshots):
    eid = row["id"]
    problems = {p["id"]: p for p in snapshots}
    rows = db().execute("""SELECT problem_id,json_extract(data,'$.hasProgress') FROM drafts
        WHERE rowid IN (SELECT max(rowid) FROM drafts WHERE user_id=? AND scope=? GROUP BY problem_id)
        ORDER BY rowid DESC""", (uid(), eid))
    for pid, changed in rows:
        if pid not in problems:
            continue
        # Older drafts predate the progress flag. Merely opening a question creates a draft.
        if changed or (changed is None and has_progress(saved(uid(), eid, pid), question(row, pid))):
            return pid


def draft_scope(key, write=False):
    parts = key.split(":")
    if len(parts) != 3 or parts[0] != uid():
        fail(403, "无权访问草稿")
    user, scope, pid = parts
    if not scope:
        fail(422, "缺少草稿范围")
    exam = None if scope == "practice-" + pid else scope
    if write and not exam:
        reserve_write()
    problem, _ = context(pid, exam, write)
    return (user, scope, pid), problem


def _chat_time(value):
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", value):
        try:
            datetime.fromisoformat(value[:-1] + "+00:00")
            return value
        except ValueError:
            pass


def _finished_activity(activity):
    if not isinstance(activity, dict) or activity.get("status") not in ("done", "failed", "cancelled"):
        return None
    steps = activity.get("steps")
    if not isinstance(steps, list):
        return None
    result = []
    for step in steps:
        if not isinstance(step, dict):
            continue
        kind = step.get("kind")
        if kind not in ("accepted", "started", "resumed", "received", "read", "searched", "edited", "needsRevision",
                        "tested", "testUnavailable", "done", "failed", "cancelled"):
            continue
        item = {"kind": kind}
        detail = step.get("detail")
        if isinstance(detail, str) and len(detail) <= 240:
            if kind in ("read", "edited", "needsRevision") and all(
                part not in ("", ".", "..") for part in detail.split("/")
            ) and all(c.isprintable() for c in detail):
                item["detail"] = detail
            elif kind == "tested" and re.fullmatch(r"退出码 -?\d{1,10}", detail):
                item["detail"] = detail
        if stamp := _chat_time(step.get("at")):
            item["at"] = stamp
        result.append(item)
    return {"status": activity["status"], "steps": result}


HISTORY_LIMIT = 500
MESSAGE_LIMIT = 50000


def history(value, *, draft=False):
    if not isinstance(value, list):
        fail(422, "对话记录格式无效")
    turns = []
    # Bound the chat snapshot without rejecting the accompanying code or explanation.
    for turn in value[-HISTORY_LIMIT:]:
        if not isinstance(turn, dict) or turn.get("role") not in ("user", "assistant"):
            fail(422, "无效的对话角色")
        text = turn.get("text")
        if not isinstance(text, str):
            fail(422, "对话内容必须是文本")
        item = {"role": turn["role"], "text": text[:MESSAGE_LIMIT]}
        if draft and item["role"] == "assistant":
            request_id = turn.get("requestId")
            if isinstance(request_id, str) and re.fullmatch(r"(?:JOB-[a-f0-9]{24}|REQ-[0-9]{1,16})", request_id):
                item["requestId"] = request_id
            if stamp := _chat_time(turn.get("time")):
                item["time"] = stamp
            if activity := _finished_activity(turn.get("activity")):
                item["activity"] = activity
        turns.append(item)
    return turns


def project_files(problem, data):
    content = data.get("files")
    template = problem["files"] if problem.get("codeLines") and problem["id"] in curriculum.UPSTREAM_IDS else None
    if "baseVersion" in data:
        if not template or data["baseVersion"] != problem["version"]:
            fail(409, "草稿对应的题目版本已变化，请先下载草稿再刷新。")
        if not isinstance(content, dict):
            fail(422, "请提供工程文件。")
        content = template | content
    return files(content), template


def write_draft(args, data, expected, problem, *, thread=None):
    old = saved(*args, problem=problem)
    ver = old["version"] if old else 0
    if type(expected) is not int or expected != ver:
        fail(409, "草稿版本冲突，请恢复服务器版本")
    content, template = project_files(problem, data)
    active_file = data.get("activeFile")
    if not isinstance(active_file, str) or active_file not in content:
        fail(422, "当前文件不在工程中")
    draft = {"files": content, "activeFile": active_file, "explanation": string(data.get("explanation", ""), "说明", 50000, True),
             "aiHistory": history(data.get("aiHistory", []), draft=True), "version": ver + 1, "updatedAt": now()}
    if thread is None:
        thread = old.get("thread", 0) if old else 0
    if thread:
        draft["thread"] = thread
    exam = args[1] != "practice-" + args[2]
    code_hash = digest(obj(content)) if exam and template else None
    if exam and not db().in_transaction:
        reserve_write()
        writer(accessible(args[1]))
        current = db().execute("SELECT max(version) FROM drafts WHERE user_id=? AND scope=? AND problem_id=?", args)
        if (current.fetchone()[0] or 0) != ver:
            fail(409, "草稿版本冲突，请恢复服务器版本")
    if old and old.get("thread", 0) == thread and all(
            old[k] == draft[k] for k in ("files", "activeFile", "explanation", "aiHistory")):
        return old
    draft["hasProgress"] = has_progress(draft, problem)
    stored = draft
    if template and template.keys() <= content.keys():
        changed = {k: v for k, v in content.items() if template.get(k) != v}
        stored = {**draft, "baseVersion": problem["version"], "files": changed}
    if exam:
        stored = {**stored, "answered": is_answered(draft, problem), "codeSha256": code_hash}
    db().execute("INSERT INTO drafts VALUES(?,?,?,?,?)", (*args, ver + 1, obj(stored)))
    return draft


@bp.route("/drafts/<key>", methods=["GET", "PUT"])
def draft(key):
    if request.method == "GET":
        args, problem = draft_scope(key)
        value = saved(*args, problem=problem, compact=request.args.get("view") == "changes")
        if value and value.get("baseVersion", problem["version"]) != problem["version"]:
            value = expand_draft(value, args[2])
        return ok(value) if value else fail(404, "没有已保存的草稿")
    data = body()
    args, problem = draft_scope(key, True)
    result = write_draft(args, data, data.get("version"), problem)
    if "baseVersion" in data:
        return ok({"version": result["version"], "updatedAt": result["updatedAt"]})
    return ok(result)


@bp.get("/exams/<eid>/drafts/<pid>")
def exam_draft(eid, pid):
    return draft(f"{uid()}:{eid}:{pid}")


@bp.get("/drafts/<key>/versions")
def versions(key):
    args, _ = draft_scope(key)
    rows = db().execute("SELECT version,json_extract(data,'$.updatedAt') FROM drafts WHERE user_id=? AND scope=? AND problem_id=? ORDER BY version DESC", args)
    return ok([{"version": r[0], "updatedAt": r[1]} for r in rows])


@bp.post("/drafts/<key>/restore")
def restore(key):
    reserve_write()
    args, problem = draft_scope(key, True)
    data = body()
    if type(data.get("version")) is not int:
        fail(422, "请选择草稿版本")
    old = saved(*args, data["version"], problem=problem)
    if not old:
        fail(404, "版本不存在")
    return ok(write_draft(args, old, data.get("expected_version"), problem, thread=old.get("thread", 0)))


@bp.post("/drafts/<key>/restart")
def restart(key):
    reserve_write()
    (user, scope, pid), problem = draft_scope(key, True)
    data = body()
    whole = data.get("whole_exam", False)
    if type(whole) is not bool or (whole and scope == "practice-" + pid):
        fail(422, "请选择有效的重做范围")
    if data.get("problem_version") != problem["version"]:
        fail(409, "题目版本已更新，请刷新后重试")
    projects = {pid: problem}
    if whole:
        projects = {p["id"]: p for p in snapshots(scope)}
    expected = data.get("versions")
    if not isinstance(expected, dict) or expected.keys() != projects.keys() or any(
            type(v) is not int or v < 0 for v in expected.values()):
        fail(422, "请提供每道题的草稿版本")
    versions = {}
    for target, p in projects.items():
        args = (user, scope, target)
        version = expected[target]
        if not version and not saved(*args):
            versions[target] = 0
            continue
        starter = {"files": p["files"], "activeFile": p["entryFile"]}
        versions[target] = write_draft(args, starter, version, p, thread=version + 1)["version"]
    return ok({"versions": versions})


def is_answered(draft, problem):
    return bool(any(v.strip() for v in draft["files"].values()) and
                (draft["files"] != problem["files"] or draft["explanation"].strip()))


def answers(row, user, problems, *, full=False):
    latest = dict(db().execute("""SELECT problem_id,data FROM drafts WHERE rowid IN
        (SELECT max(rowid) FROM drafts WHERE user_id=? AND scope=? GROUP BY problem_id)""", (user, row["id"])))
    for p in problems:
        pid = p["id"]
        if pid not in latest:
            yield p, None, False
            continue
        draft = json.loads(latest[pid])
        answered = draft.pop("answered", None)
        if full or answered is None:
            # Older drafts did not record whether the answer differs from the frozen template.
            if "files" not in p:
                p = question(row, pid)
            draft = expand_draft(draft, pid, p)
            answered = is_answered(draft, p)
        yield p, draft, answered


@bp.get("/exams/<eid>/answer-summary")
def answer_summary(eid):
    row = accessible(eid)
    active(row)
    items, versions = [], {}
    for p, d, answered in answers(row, uid(), snapshots(eid, summary=True)):
        missing = curriculum.missing_evidence(d["explanation"]) if answered and p.get("requiresHumanReview") else []
        versions[p["id"]] = d["version"] if d else 0
        items.append({"id": p["id"], "title": p["title"], "answered": answered, "missing": missing})
    return ok({"items": items, "versions": versions})


def freeze(row, user, auto, expected=None, problems=None):
    from .assessments import prepare, record, validate_required_evidence
    eid = row["id"]
    if existing := sheet_data(eid, user):
        return existing, False
    config = json.loads(row["config"])

    def versions():
        latest = db().execute("""SELECT problem_id,max(version) FROM drafts WHERE user_id=? AND scope=?
                               GROUP BY problem_id""", (user, eid))
        return dict.fromkeys(problem_weights(config), 0) | dict(latest)

    confirmed = versions()
    if expected is not None and (not isinstance(expected, dict) or expected != confirmed
                                 or any(type(v) is not int for v in expected.values())):
        fail(409, "答卷有新修改，请重新确认后交卷")
    drafts, pending = {}, {}
    for p, d, answered in answers(row, user, problems or snapshots(eid, summary=True), full=True):
        if not d:
            continue
        code_hash = d.pop("codeSha256", None)
        drafts[p["id"]] = d
        if answered and p["id"] not in pending:
            if not auto:
                validate_required_evidence(p, d)
            pending[p["id"]] = prepare(p, d, config, code_hash)

    reserve_write()
    if existing := sheet_data(eid, user):
        return existing, False
    if not auto:
        writer(accessible(eid))
    if confirmed != versions():
        fail(409, "答卷有新修改，请重新确认后交卷")
    submissions = {pid: record(user, pid, eid, "final", data) for pid, data in pending.items()}
    receipt = {"receipt": ident("ANS"), "submissions": submissions, "auto": auto, "createdAt": now()}
    stored = {**receipt, "draftVersions": {pid: d["version"] for pid,d in drafts.items()}}
    db().execute("INSERT INTO sheets VALUES(?,?,?,?,?)", (row["id"], user, receipt["receipt"], obj(stored), receipt["createdAt"]))
    if config["personal"]:
        db().execute("UPDATE exams SET published_at=COALESCE(published_at,?) WHERE id=?", (now(), row["id"]))
    return {**receipt, "drafts": drafts}, True


def close_if_due(row):
    if row["state"] == "published" and row["end"] <= now() and row["participating"] and not row["receipt"]:
        receipt, _ = freeze(row, uid(), True)
        row["receipt"] = receipt["receipt"]


def missing_sheets(eid, limit=-1):
    return db().execute("""SELECT p.user_id FROM participants p WHERE p.exam_id=? AND NOT EXISTS(
        SELECT 1 FROM sheets s WHERE s.exam_id=p.exam_id AND s.user_id=p.user_id) LIMIT ?""", (eid,limit)).fetchall()


def close_next_due():
    row = db().execute("""SELECT e.id,e.config,e.state FROM exams e WHERE e.state='published' AND e.end<=?
        AND EXISTS(SELECT 1 FROM participants p WHERE p.exam_id=e.id AND NOT EXISTS(
            SELECT 1 FROM sheets s WHERE s.exam_id=e.id AND s.user_id=p.user_id))
        ORDER BY e.end LIMIT 1""", (now(),)).fetchone()
    if not row:
        return False
    collect_missing(row, 32)
    return True


def collect_missing(row, limit=-1):
    missing = missing_sheets(row["id"], limit)
    if missing:
        problems = snapshots(row["id"], summary=True)
        for user, in missing:
            freeze(row, user, True, problems=problems)
            db().commit()


@bp.route("/exams/<eid>/answer-sheet", methods=["GET", "POST"])
def sheet(eid):
    row = accessible(eid)
    if not row["participating"]:
        fail(403, "当前账户不在考试名单")
    close_if_due(row)
    summary = request.args.get("view") == "summary"
    if row["receipt"]:
        return ok({"receipt": row["receipt"]} if summary else sheet_data(eid, uid()))
    if request.method == "GET":
        fail(404, "尚未交卷")
    data = body() if request.content_length else {}
    if data.get("auto") is True:
        fail(409, "考试尚未截止")
    writer(row)
    result, created = freeze(row, uid(), False, data.get("versions"))
    return ok({"receipt": result["receipt"]} if summary else result, 201 if created else 200)
