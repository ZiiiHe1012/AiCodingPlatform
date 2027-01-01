"""Immutable submissions, published reports, grade review and exam-scoped exports."""
import csv
import io
import json
import math
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from flask import Blueprint, Response, g, request

from . import curriculum, evaluation, exams, grading
from .ai_settings import model_options
from .catalog import get_private_tests, pagination, practice_version, has_solution
from .core import audit, body, db, digest, fail, ident, now, obj, ok, reserve_write, string, uid

bp = Blueprint("assessments", __name__)


def init_db(conn):
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS submission_templates(hash TEXT PRIMARY KEY,files TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS submissions(id TEXT PRIMARY KEY,user_id TEXT NOT NULL REFERENCES users(id),
      problem_id TEXT NOT NULL,exam_id TEXT REFERENCES exams(id),kind TEXT NOT NULL,status TEXT NOT NULL,
      created_at TEXT NOT NULL,payload TEXT NOT NULL,scores TEXT,evidence TEXT NOT NULL DEFAULT '[]',
      version INTEGER NOT NULL DEFAULT 1,graded_at TEXT,idempotency_key TEXT,fingerprint TEXT,
      api_key_id TEXT REFERENCES access_keys(id),
      UNIQUE(user_id,idempotency_key));
    CREATE INDEX IF NOT EXISTS submission_grades ON submissions(exam_id,user_id,kind);
    CREATE INDEX IF NOT EXISTS submission_history ON submissions(user_id,created_at);
    CREATE INDEX IF NOT EXISTS submission_summary ON submissions(user_id,exam_id,kind,problem_id,created_at,
        id,status,version,scores);
    CREATE INDEX IF NOT EXISTS submission_labels ON submissions(id,
        json_extract(payload,'$.problemSnapshot.title'),json_extract(payload,'$.problemSnapshot.weights'));
    CREATE TABLE IF NOT EXISTS reviews(submission_id TEXT,version INTEGER,reason TEXT,created TEXT,
      PRIMARY KEY(submission_id,version));
    CREATE TABLE IF NOT EXISTS adjustments(id TEXT PRIMARY KEY,submission_id TEXT,old_version INTEGER,
      old_scores TEXT,old_evidence TEXT,new_scores TEXT,reason TEXT,operator TEXT,created TEXT);
    CREATE TABLE IF NOT EXISTS leaderboard_snapshots(exam_id TEXT PRIMARY KEY, data TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS leaderboard_freezes(exam_id TEXT PRIMARY KEY, data TEXT NOT NULL);
    CREATE TRIGGER IF NOT EXISTS board_submission_update AFTER UPDATE OF scores,status,version ON submissions
        WHEN NEW.exam_id IS NOT NULL AND NEW.kind='final'
        BEGIN DELETE FROM leaderboard_snapshots WHERE exam_id=NEW.exam_id; END;
    CREATE TRIGGER IF NOT EXISTS board_final_insert AFTER INSERT ON submissions
        WHEN NEW.exam_id IS NOT NULL AND NEW.kind='final'
        BEGIN DELETE FROM leaderboard_snapshots WHERE exam_id=NEW.exam_id; END;
    CREATE TRIGGER IF NOT EXISTS board_review_insert AFTER INSERT ON reviews
        BEGIN DELETE FROM leaderboard_snapshots WHERE exam_id=(SELECT exam_id FROM submissions WHERE id=NEW.submission_id); END;
    CREATE TRIGGER IF NOT EXISTS board_name_change AFTER UPDATE OF nickname ON users
        WHEN OLD.nickname<>NEW.nickname
        BEGIN DELETE FROM leaderboard_snapshots WHERE exam_id IN (SELECT exam_id FROM participants WHERE user_id=NEW.id); END;
    """)
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        if "api_key_id" not in {c[1] for c in conn.execute("PRAGMA table_info(submissions)")}:
            conn.execute("ALTER TABLE submissions ADD COLUMN api_key_id TEXT REFERENCES access_keys(id)")
        conn.execute("""CREATE INDEX IF NOT EXISTS submission_key_time ON submissions(api_key_id,created_at)
                     WHERE api_key_id IS NOT NULL""")
        conn.execute("""CREATE INDEX IF NOT EXISTS submission_key_status ON submissions(api_key_id,status)
                     WHERE api_key_id IS NOT NULL""")


@bp.get("/grading/rubric")
def rubric():
    return ok({"version": grading.RUBRIC_VERSION, "criteria": grading.CRITERIA, "levels": grading.LEVELS})


def validate_required_evidence(problem, data):
    if problem.get("requiresHumanReview"):
        explanation = string(data.get("explanation", ""), "说明", 50000, True)
        missing = curriculum.missing_evidence(explanation)
        if missing:
            fail(422, f"{problem['title']}：请在验证说明中分别填写{'、'.join(missing)}，每项至少 12 个非空白字符。")


@lru_cache(maxsize=24)
def _template(items):
    raw = obj(dict(items))
    return digest(raw), raw


def prepare(problem, data, config, code_hash=None):
    model = config.get("gradingModel", config["model"]) if config else model_options()["name"] or None
    project, _ = exams.project_files(problem, data)
    original = problem["files"]
    key, template = _template(tuple(original.items()))
    payload = {"model": model, "problemSnapshot": {k: v for k, v in problem.items() if k != "files"},
               "template": key, "removed": sorted(original.keys() - project.keys()),
               "files": {k: v for k, v in project.items() if original.get(k) != v},
               "aiHistory": exams.history(data.get("ai_history", data.get("aiHistory", []))),
               "explanation": string(data.get("explanation", ""), "说明", 50000, True)}
    payload["provenance"] = {"code_sha256": code_hash or digest(obj(project)), "problem_version": problem["version"],
                             "test_version": grading.test_version(problem, get_private_tests(problem["id"], problem["version"])),
                             "prompt_version": grading.prompt_version(), "rubric_version": grading.RUBRIC_VERSION}
    return payload, template


def unpack(raw):
    data = json.loads(raw)
    if key := data.pop("template", None):
        row = db().execute("SELECT files FROM submission_templates WHERE hash=?", (key,)).fetchone()
        if not row or digest(row[0]) != key:
            raise ValueError("提交对应的原始工程缺失或损坏")
        original = data["problemSnapshot"]["files"] = json.loads(row[0])
        data["files"] = original | data["files"]
        for name in data.pop("removed"):
            del data["files"][name]
    return data


def record(user, problem_id, exam_id, kind, prepared, key=None, fingerprint=None, api_key_id=None):
    sid = ident("SUB")
    payload, template = prepared
    if not db().execute("SELECT 1 FROM submission_templates WHERE hash=?", (payload["template"],)).fetchone():
        db().execute("INSERT INTO submission_templates VALUES(?,?)", (payload["template"], template))
    db().execute("""INSERT INTO submissions(id,user_id,problem_id,exam_id,kind,status,created_at,
        payload,idempotency_key,fingerprint,api_key_id) VALUES(?,?,?,?,?,'QUEUED',?,?,?,?,?)""",
                 (sid, user, problem_id, exam_id, kind, now(), obj(payload), key, fingerprint, api_key_id))
    evaluation.enqueue(sid, user, exam_id, problem_id)
    return sid


# Keep the immutable labels separate so changing a grade never reparses the project JSON.
SUMMARY_ROWS = """(SELECT s.rowid AS seq,s.id,s.user_id,s.problem_id,s.exam_id,s.kind,s.status,s.created_at,s.version,s.scores,
    json_extract(m.payload,'$.problemSnapshot.title') title,json_extract(m.payload,'$.problemSnapshot.weights') weights
    FROM submissions s INDEXED BY submission_summary JOIN submissions m INDEXED BY submission_labels ON m.id=s.id)"""

SUBMISSION_ROWS = """SELECT s.*,e.owner_id,e.config,e.published_at,json_extract(e.config,'$.personal') personal,
    r.reason review FROM submissions s LEFT JOIN exams e ON e.id=s.exam_id
    LEFT JOIN reviews r ON r.submission_id=s.id AND r.version=s.version"""


def get_row(sid):
    sql = SUBMISSION_ROWS + " WHERE s.id=:sid"
    if getattr(g, "api_key_id", None):
        sql += " AND s.user_id=:user"
    row = db().execute(sql, {"sid": sid, "user": uid()}).fetchone()
    if row and (row["user_id"] == uid() or g.user["role"] == "admin" or (row["exam_id"] and exams.manager(row))):
        return row
    fail(404, "提交不存在")


def release_time(row):
    return row["graded_at"] if not row["exam_id"] or row["personal"] else row["published_at"]


def can_view_score(row):
    return bool(not row["exam_id"] or row["published_at"] or row["personal"] or exams.manager(row))


def serialize(row, summary=False):
    if summary:
        p = json.loads(row["payload"])["problemSnapshot"]
        data = {"problemSnapshot": {k: p[k] for k in ("id", "title", "version", "weights")}}
    else:
        data = unpack(row["payload"])
    show = can_view_score(row)
    if show and row["version"] > 1:
        change = db().execute("""SELECT a.old_scores,a.reason,a.created,u.nickname FROM adjustments a
            JOIN users u ON u.id=a.operator WHERE a.submission_id=? AND a.old_version=?""",
            (row["id"], row["version"] - 1)).fetchone()
        if change and change["old_scores"]:
            data["adjustment"] = {"oldScores": json.loads(change["old_scores"]), "reason": change["reason"],
                                  "operator": change["nickname"], "time": change["created"]}
    return {**data, "id": row["id"], "submission_id": row["id"], "problemId": row["problem_id"],
            "examId": row["exam_id"], "userId": row["user_id"], "kind": row["kind"], "status": row["status"],
            "createdAt": row["created_at"], "scores": json.loads(row["scores"]) if row["scores"] and show else None,
            "version": row["version"], "idempotencyKey": row["idempotency_key"], "review": row["review"] if show else None}


def summary(row):
    return {"id": row["id"], "userId": row["user_id"], "problemId": row["problem_id"],
            "examId": row["exam_id"], "kind": row["kind"], "status": row["status"],
            "createdAt": row["created_at"], "version": row["version"],
            "problemSnapshot": {"id": row["problem_id"], "title": row["title"], "weights": json.loads(row["weights"])},
            "scores": json.loads(row["scores"]) if row["scores"] and can_view_score(row) else None}


def activity(rows):
    completed, recent, practice, best = set(), {}, [], None
    for row in rows:
        pid = row["problem_id"]
        if row["status"] == "COMPLETED":
            completed.add(pid)
        if not row["exam_id"]:
            # Calendar days are local to the student's browser.
            practice.append((row["created_at"], pid))
            if len(recent) < 4 and pid not in recent:
                recent[pid] = summary(row)
        if row["scores"] and can_view_score(row):
            score = weighted(json.loads(row["scores"]), json.loads(row["weights"]))
            best = score if best is None else max(best, score)
    return ok({"completed": len(completed), "best": best, "practice": practice, "recent": list(recent.values())})


@bp.route("/submissions", methods=["GET", "POST"])
def submissions():
    if request.method == "GET":
        view = request.args.get("view")
        if view not in ("summary", "activity"):
            return ok([serialize(r) for r in db().execute(SUBMISSION_ROWS + " WHERE s.user_id=? ORDER BY s.created_at DESC", (uid(),))])
        eid = request.args.get("exam")
        where = " WHERE user_id=?" + (" AND exam_id=?" if eid is not None else "")
        args = (uid(), eid) if eid is not None else (uid(),)
        paged = view == "summary" and ("page" in request.args or "page_size" in request.args)
        if paged:
            page, size = pagination(50)
            total = db().execute("SELECT count(*) FROM submissions" + where, args).fetchone()[0]
            where = f""" WHERE s.user_id=? AND s.seq IN (SELECT rowid FROM submissions {where}
                       ORDER BY created_at DESC,rowid DESC LIMIT ? OFFSET ?)"""
            args = (uid(), *args, size, (page - 1) * size)
        rows = db().execute(f"""SELECT s.*,e.published_at,e.owner_id,e.config,
                   json_extract(e.config,'$.personal') personal
            FROM {SUMMARY_ROWS} s LEFT JOIN exams e ON e.id=s.exam_id
            {where} ORDER BY s.created_at DESC,s.seq DESC""", args)
        if view == "activity":
            return activity(rows)
        items = [summary(r) for r in rows]
        return ok({"items": items, "total": total} if paged else items)
    compact = request.headers.get("Prefer") == "return=minimal"
    data = body()
    key = string(request.headers.get("Idempotency-Key"), "Idempotency-Key", 180)
    fingerprint = digest(obj(data))
    reserve_write()
    api_key_id = getattr(g, "api_key_id", None)
    if api_key_id and not db().execute("""SELECT 1 FROM access_keys WHERE id=? AND user_id=? AND revoked=0 AND expires>?""",
                                      (api_key_id, uid(), now())).fetchone():
        fail(401, "凭证无效或已过期")
    found = db().execute(SUBMISSION_ROWS + " WHERE s.user_id=? AND s.idempotency_key=?", (uid(), key)).fetchone()
    if found:
        if found["fingerprint"] != fingerprint:
            fail(409, "幂等键已用于不同内容")
        return ok(serialize(found, compact), 202)
    since = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(timespec="milliseconds")
    if api_key_id:
        recent = db().execute("SELECT count(*) FROM submissions WHERE api_key_id=? AND created_at>?",
                              (api_key_id, since)).fetchone()[0]
        if recent >= 10:
            fail(429, "每个凭证每分钟最多接收 10 份新提交，请稍后重试")
        pending = db().execute("""SELECT count(*) FROM submissions WHERE api_key_id=?
            AND status IN ('ACCEPTED','QUEUED','TESTING','AI_SCORING','PENDING_REVIEW')""", (api_key_id,)).fetchone()[0]
        if pending >= 5:
            fail(429, "每个凭证最多有 5 份未完成提交，请等待已有任务完成后再试")
    eid = data.get("exam_id")
    problem, exam = exams.context(data.get("problem_version_id"), eid, write=True)
    if not eid:
        calls, pending = db().execute("""SELECT count(*) FILTER (WHERE created_at>?),
                count(*) FILTER (WHERE status IN ('ACCEPTED','QUEUED','TESTING','AI_SCORING'))
            FROM submissions WHERE user_id=? AND kind='practice'""", (since, uid())).fetchone()
        if calls >= 10 or pending >= 5:
            fail(429, "练习提交较多，请稍后再试")
    if eid:
        count = db().execute("SELECT count(*) FROM submissions WHERE user_id=? AND exam_id=? AND problem_id=? AND kind='process'",
                             (uid(), eid, problem["id"])).fetchone()[0]
        if count >= exam["submissionLimit"]:
            fail(429, "本题过程提交次数已用尽，仍可保存和交卷")
    validate_required_evidence(problem, data)
    sid = record(uid(), problem["id"], eid, "process" if eid else "practice",
                 prepare(problem, data, exam), key, fingerprint, api_key_id)
    return ok(serialize(get_row(sid), compact), 202)


@bp.get("/submissions/<sid>")
def submission(sid):
    return ok(serialize(get_row(sid), request.args.get("view") == "summary"))


def weighted(scores, proportions):
    return sum(s * w for s, w in zip(scores, proportions)) / 100


def deadline(row):
    when = release_time(row)
    if when:
        base = max(when, row["graded_at"] or when)
        return (datetime.fromisoformat(base) + timedelta(hours=48)).isoformat(timespec="milliseconds")


@bp.get("/submissions/<sid>/report")
def report(sid):
    row = get_row(sid)
    allowed = can_view_score(row)
    submitted = json.loads(row["payload"])
    dims = json.loads(row["evidence"]) if allowed else []
    scores = json.loads(row["scores"]) if allowed and row["scores"] else None
    job = db().execute("SELECT result,error,state FROM evaluation_jobs WHERE submission_id=?", (sid,)).fetchone()
    details = json.loads(job["result"] or "{}") if allowed and job else {}
    if job and evaluation.public_job_state(job["state"]) == "running" and details.get("dimensions"):
        dims = details["dimensions"]
    manual = bool(scores is not None and row["version"] > 1)
    ai_dims = [d for d in dims if d["id"] in ("D3", "D4", "D5", "D6")]
    method = None
    if manual:
        method = "manual"
    elif ai_dims:
        method = "hybrid" if any(d["id"] in ("D1", "D2") for d in dims) else "ai_static"
    elif dims:
        method = "objective"
    has_ai = len(ai_dims) == 4 and not manual
    note = job["error"] if allowed and not manual and job and job["state"] in ("review", "failed") else None
    rubric = details.get("rubric_version") or submitted.get("provenance", {}).get("rubric_version", "rubric-1")
    exam_result = None
    if allowed and row["exam_id"] and row["kind"] == "final":
        exam = {"id": row["exam_id"], "config": row["config"]}
        grades = rows_for(exam, row["user_id"])
        if grades and grades[0]["score"] is not None:
            weights = exams.problem_weights(json.loads(exam["config"]))
            exam_result = {"score": grades[0]["score"], "weight": weights[row["problem_id"]],
                           "answered": len(grades[0]["submissions"]), "total": len(weights)}
    pid, version = row["problem_id"], submitted["problemSnapshot"]["version"]
    can_practice = not row["exam_id"] and practice_version(pid) == version
    return ok({"submission_id": sid, "report_status": "completed" if scores is not None else "pending",
               "can_practice": can_practice,
               "has_solution": allowed and bool(row["exam_id"] or can_practice) and has_solution(pid, version),
               "exam_result": exam_result,
               "status": row["status"], "score": round(weighted(scores, submitted["problemSnapshot"]["weights"]), 2) if scores is not None else None,
               "dimensions": dims, "scoring_version": f"{rubric}/r{row['version']}" if allowed else None,
               "grading_method": method, "grading_note": note, "score_visible": allowed,
               "provenance": submitted.get("provenance") if allowed else None,
               "model": (details.get("model") or submitted.get("model")) if has_ai else None,
               "ai_points": round(sum(d["score"] * d["weight"] for d in ai_dims) / 100, 2) if has_ai else None,
               "ai_points_possible": sum(d["weight"] for d in ai_dims) if has_ai else None,
               "grade_version": row["version"],
               "published_at": release_time(row), "review_deadline": deadline(row) if allowed else None})


@bp.post("/submissions/<sid>/reviews")
def review(sid):
    reserve_write()
    row = get_row(sid)
    if row["user_id"] != uid():
        fail(403, "仅可为本人申请复核")
    until = deadline(row)
    if row["status"] != "COMPLETED" or not until or until < now():
        fail(409, "成绩尚未公布或不在复核期")
    reason = string(body().get("reason"), "复核理由", 2000)
    if db().execute("SELECT 1 FROM reviews WHERE submission_id=? AND version=?", (sid,row["version"])).fetchone():
        fail(409, "该成绩版本已申请复核")
    db().execute("INSERT INTO reviews VALUES(?,?,?,?)", (sid, row["version"], reason, now()))
    audit("申请成绩复核", sid + " " + reason)
    return ok({"version": row["version"], "reason": reason}, 201)


@bp.post("/submissions/<sid>/adjustments")
def adjustment(sid):
    reserve_write()
    row = get_row(sid)
    if row["exam_id"]:
        if not exams.manager(row):
            fail(403, "无权管理此考试")
    elif g.user["role"] != "admin":
        fail(403, "仅管理员可处理练习复核")
    if row["status"] not in ("COMPLETED", "PENDING_REVIEW", "SYSTEM_FAILED"):
        fail(409, "评测正在进行")
    data = body()
    if type(data.get("grade_version")) is not int or row["version"] != data["grade_version"]:
        fail(409, "成绩版本已更新")
    scores, reason = data.get("dimensions"), string(data.get("reason"), "调整理由", 2000)
    if not isinstance(scores, list) or len(scores) != 6 or any(type(s) not in (int, float) or not math.isfinite(s)
                                                                or not 0 <= s <= 100 for s in scores):
        fail(422, "需提供六项 0–100 分的维度成绩")
    data_weights = json.loads(row["payload"])["problemSnapshot"]["weights"]
    dims = {d["id"]: d for d in json.loads(row["evidence"])}
    evidence = [{"id": f"D{i}", "weight": data_weights[i-1], "score": score,
                 "evidence": [*dims.get(f"D{i}", {}).get("evidence", []),
                              {"description": f"人工评阅 · {g.user['nickname']}：{reason}"}]} for i, score in enumerate(scores, 1)]
    stamp = now()
    db().execute("INSERT INTO adjustments VALUES(?,?,?,?,?,?,?,?,?)",
                 (ident("ADJ"),sid,row["version"],row["scores"],row["evidence"],obj(scores),reason,uid(),stamp))
    db().execute("UPDATE submissions SET scores=?,evidence=?,status='COMPLETED',version=version+1,graded_at=? WHERE id=?",
                 (obj(scores), obj(evidence), stamp, sid))
    evaluation.resolve_manual_grade(sid, stamp)
    audit("人工评阅", sid + " " + reason)
    return ok(serialize(get_row(sid)))


def rows_for(exam, user_id=None, limit=-1, offset=0):
    cfg = json.loads(exam["config"])
    weights_by_problem = exams.problem_weights(cfg)
    participants = db().execute("""SELECT u.id,u.nickname,s.id AS sheet_id FROM participants p
        JOIN users u ON u.id=p.user_id LEFT JOIN sheets s ON s.exam_id=p.exam_id AND s.user_id=p.user_id
        WHERE p.exam_id=? AND (? IS NULL OR p.user_id=?) ORDER BY p.user_id LIMIT ? OFFSET ?""",
        (exam["id"], user_id, user_id, limit, offset)).fetchall()
    grouped = {}
    for part in db().execute(f"""SELECT s.*,r.submission_id reviewed FROM {SUMMARY_ROWS} s
        LEFT JOIN reviews r ON r.submission_id=s.id AND r.version=s.version
        WHERE s.user_id IN (SELECT value FROM json_each(?)) AND s.exam_id=? AND s.kind='final'
        ORDER BY s.seq""", (obj([r["id"] for r in participants]), exam["id"])):
        # Legacy duplicate aliases retained the last final submission in the student's receipt.
        grouped.setdefault(part["user_id"], {})[part["problem_id"]] = part
    result = []
    for user in participants:
        finals = grouped.get(user["id"], {}).values()
        handed = user["sheet_id"] is not None
        dims, total, pending, reviewing, parts = [0.0]*6, 0.0, False, False, []
        for row in finals:
            scores = json.loads(row["scores"]) if row["scores"] else None
            parts.append({"id": row["id"], "problemId": row["problem_id"], "title": row["title"], "status": row["status"],
                          "version": row["version"], "scores": scores})
            if scores is None or row["status"] != "COMPLETED":
                pending = True
                continue
            portion = weights_by_problem[row["problem_id"]] / 100
            total += weighted(scores, json.loads(row["weights"])) * portion
            dims = [prev + val * portion for prev,val in zip(dims,scores)]
            reviewing |= row["reviewed"] is not None
        status = ("未交卷" if not handed else "未作答" if not finals else "待复核" if reviewing else
                  "待评分" if pending else "已评分")
        visible = handed and not pending
        result.append({"user_id": user["id"], "nickname": user["nickname"], "status": status,
                       "score": round(total,2) if visible else None, "dimensions": [round(s,2) for s in dims] if visible else None,
                       "grade_version": max((r["version"] for r in finals), default=0), "submissions": parts})
    return result


@bp.get("/exams/<eid>/grades")
def grades(eid):
    exam = exams.manage(eid)
    page, size = pagination(100, 422)
    total = db().execute("SELECT count(*) FROM participants WHERE exam_id=?", (eid,)).fetchone()[0]
    items = rows_for(exam, limit=size, offset=(page-1)*size)
    return ok({"items": items, "total": total, "page": page, "page_size": size})


@bp.post("/exams/<eid>/grades/publish")
def release(eid):
    exam = exams.manage(eid)
    show = body().get("showSolutions", False) if request.data else False
    if type(show) is not bool:
        fail(400, "参考题解开放设置应为布尔值")
    if exam["state"] != "published" or exam["end"] > now():
        fail(409, "请在正式考试结束后公布成绩")
    exams.collect_missing(exam)
    reserve_write()
    exam = exams.manage(eid)
    rows = rows_for(exam)
    if any(r["status"] in ("待评分", "未交卷") for r in rows):
        fail(409, "仍有答卷等待评分")
    db().execute("UPDATE exams SET published_at=COALESCE(published_at,?) WHERE id=?", (now(),eid))
    if show:
        db().execute("UPDATE exams SET config=json_set(config,'$.showSolutions',json('true')) WHERE id=?", (eid,))
    if json.loads(exam["config"])["leaderboard"]:
        board_snapshot(exam, rows)
    audit("公布成绩", eid)
    return ok(exams.exam_data(exams.exam_row(eid)))


def board_snapshot(exam, rows=None):
    eid = exam["id"]
    def cached():
        return db().execute("""SELECT data FROM leaderboard_freezes WHERE exam_id=?
            UNION ALL SELECT data FROM leaderboard_snapshots WHERE exam_id=? LIMIT 1""", (eid,eid)).fetchone()

    row = cached()
    if row:
        return row[0]
    # Changes to scores, reviews and nicknames invalidate the snapshot in their own transaction.
    reserve_write()
    row = cached()
    if row:
        return row[0]
    entries, pending = [], []
    for r in rows if rows is not None else rows_for(exam):
        anon = digest(eid + r["user_id"])[:12]
        if r["status"] in ("待评分","待复核"):
            pending.append({"anonymous_id": anon, "status":r["status"]})
        if r["status"] == "已评分":
            entries.append({"anonymous_id": anon, "nickname": r["nickname"], "score": r["score"],
                            "functional_score": r["dimensions"][0]})
    entries.sort(key=lambda v: (-v["score"], -v["functional_score"], v["anonymous_id"]))
    prev, rank = None, 0
    for pos, v in enumerate(entries,1):
        pair = (v["score"],v["functional_score"])
        if pair != prev:
            rank, prev = pos, pair
        v["rank"] = rank
    snapshot = obj({"updated_at": now(), "rules_version": "1", "frozen": False, "entries": entries, "pending": pending})
    db().execute("INSERT INTO leaderboard_snapshots VALUES(?,?)", (eid, snapshot))
    return snapshot


def require_open_board(exam):
    if not json.loads(exam["config"])["leaderboard"] or not exam["published_at"] or exam["end"] > now():
        fail(403, "本场榜单尚未开放")


@bp.put("/exams/<eid>/leaderboard/freeze")
def freeze_board(eid):
    reserve_write()
    exam = exams.manage(eid)
    require_open_board(exam)
    frozen = body().get("frozen")
    if type(frozen) is not bool:
        fail(422, "请选择封榜或解封")
    if frozen:
        snapshot = json.loads(board_snapshot(exam))
        if not snapshot["frozen"]:
            snapshot.update(frozen=True, frozen_at=now())
            db().execute("INSERT INTO leaderboard_freezes VALUES(?,?)", (eid, obj(snapshot)))
            audit("封存榜单", eid)
    elif db().execute("DELETE FROM leaderboard_freezes WHERE exam_id=?", (eid,)).rowcount:
        audit("解封榜单", eid)
    return ok({"frozen": frozen})


@lru_cache(maxsize=8)
def board_template(raw, public):
    # Content keys also follow changes committed by another process and freeze/unfreeze.
    snapshot = json.loads(raw)
    result = {key: snapshot[key] for key in ("updated_at", "rules_version", "frozen", "frozen_at") if key in snapshot}
    for group, fields in (("entries", ("rank", "score", "functional_score")), ("pending", ("status",))):
        result[group] = []
        for row in snapshot[group]:
            visible = {key: row[key] for key in fields} if public else row
            # Keep the two server-owned fields first. JSON escaping prevents a nickname
            # containing this object prefix from matching the structural bytes below.
            result[group].append({"mine": False, "anonymous_id": row["anonymous_id"], **visible})
    return json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode()


def board_for_viewer(exam, raw=None, public=False):
    raw = raw if raw is not None else board_snapshot(exam)
    # Large events are rendered without retaining their snapshots in process memory.
    render = board_template if len(raw) <= 1024 * 1024 else board_template.__wrapped__
    template = render(raw, public)
    viewer = digest(exam["id"] + uid())[:12].encode("ascii")
    marker = b'{"mine":false,"anonymous_id":"' + viewer + b'"'
    data = template.replace(marker, marker.replace(b"false", b"true", 1))
    envelope = b'{"code":"OK","message":"' + "成功".encode() + b'","request_id":' + obj(g.request_id).encode()
    return Response(envelope + b',"data":' + data + b"}\n", mimetype="application/json")


@bp.get("/exams/<eid>/leaderboard")
def board(eid):
    exam = db().execute("""SELECT e.id,e.config,e.owner_id,e.end,e.published_at,
            EXISTS(SELECT 1 FROM participants WHERE exam_id=e.id AND user_id=?) AS enrolled,
            coalesce(f.data,s.data) AS board_data
        FROM exams e LEFT JOIN leaderboard_freezes f ON f.exam_id=e.id
        LEFT JOIN leaderboard_snapshots s ON s.exam_id=e.id WHERE e.id=?""", (uid(), eid)).fetchone()
    if not exam or not (exam["enrolled"] or exams.manager(exam)):
        fail(404, "考试不存在")
    require_open_board(exam)
    return board_for_viewer(exam, exam["board_data"])


PUBLIC_BOARDS = """ FROM exams WHERE state='published' AND end<=? AND published_at IS NOT NULL
    AND json_extract(config,'$.personal')=0 AND json_extract(config,'$.leaderboard')=1
    AND json_extract(config,'$.publicLeaderboard')=1"""


@bp.get("/leaderboards/public")
def list_public_boards():
    page, size = pagination()
    stamp = now()
    total = db().execute("SELECT count(*)" + PUBLIC_BOARDS, (stamp,)).fetchone()[0]
    rows = db().execute("SELECT id,json_extract(config,'$.title') AS title" + PUBLIC_BOARDS
                        + " ORDER BY published_at DESC,id LIMIT ? OFFSET ?", (stamp, size, (page-1)*size))
    return ok({"items": [dict(r) for r in rows], "page": page, "page_size": size, "total": total})


@bp.get("/leaderboards/public/<eid>")
def public_board(eid):
    exam = db().execute("SELECT id,config" + PUBLIC_BOARDS + " AND id=?", (now(), eid)).fetchone()
    if not exam:
        fail(404, "没有已公布的公开赛事榜")
    return board_for_viewer(exam, public=True)


@bp.post("/exams/<eid>/grades/exports")
def export_url(eid):
    exams.manage(eid)
    return ok({"download_url": f"/api/v1/exams/{eid}/grades/export.csv"})


@bp.get("/exams/<eid>/grades/export.csv")
def csv_grades(eid):
    exam = exams.manage(eid)
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["考试","用户编号","昵称","状态","总分","D1","D2","D3","D4","D5","D6"])
    for row in rows_for(exam):
        cells = [json.loads(exam["config"])["title"],row["user_id"],row["nickname"],row["status"],
                 row["score"],*(row["dimensions"] or [""]*6)]
        writer.writerow(["'" + c if isinstance(c,str) and c.lstrip().startswith(("=","+","-","@")) else c for c in cells])
    audit("导出成绩", eid)
    return Response("\ufeff" + stream.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="grades-{eid}.csv"'})
