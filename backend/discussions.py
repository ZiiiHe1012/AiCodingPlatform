"""Class discussions. All reads and writes use the current roster and exam clock."""
import json

from flask import Blueprint, g, request

from . import catalog, exams
from .core import audit, body, db, fail, ident, now, obj, ok, reserve_write, uid

bp = Blueprint("discussions", __name__)
BOARD = "/classes/<cid>/discussions"
THREAD = BOARD + "/<tid>"


def init_db(conn):
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS discussions(
        id TEXT PRIMARY KEY, class_id TEXT NOT NULL REFERENCES classes(id),
        author_id TEXT NOT NULL REFERENCES users(id), staff INTEGER NOT NULL,
        title TEXT NOT NULL, content TEXT NOT NULL, category TEXT NOT NULL, created TEXT NOT NULL,
        problem_id TEXT REFERENCES projects(id), exam_id TEXT REFERENCES exams(id),
        pinned INTEGER NOT NULL DEFAULT 0, closed INTEGER NOT NULL DEFAULT 0,
        accepted TEXT REFERENCES discussion_replies(id) ON DELETE SET NULL);
    CREATE INDEX IF NOT EXISTS discussion_room ON discussions(class_id, problem_id);
    CREATE TABLE IF NOT EXISTS discussion_replies(
        id TEXT PRIMARY KEY, topic_id TEXT NOT NULL REFERENCES discussions(id) ON DELETE CASCADE,
        author_id TEXT NOT NULL REFERENCES users(id), staff INTEGER NOT NULL,
        parent_id TEXT REFERENCES discussion_replies(id) ON DELETE SET NULL,
        content TEXT NOT NULL, created TEXT NOT NULL, endorsed INTEGER NOT NULL DEFAULT 0);
    CREATE INDEX IF NOT EXISTS discussion_thread ON discussion_replies(topic_id, created);
    """)


@bp.before_request
def access():
    if request.method == "OPTIONS":
        return
    writing = request.method not in ("GET", "HEAD")
    if writing:
        reserve_write()
    else:
        db().execute("BEGIN")
    g.rooms = {r["id"]: r for r in catalog.visible_classes()}
    cid = request.view_args.get("cid")
    if cid and cid not in g.rooms:
        fail(404, "班级不存在或已退出")
    g.manager = bool(cid and catalog.class_manager(g.rooms[cid]))
    g.clock = now()
    g.active, g.change = exams.exam_windows(g.clock)
    if writing and g.active:
        fail(403, "考试期间仅可查看教师考试通知，提前交卷后仍需等待考试结束")
    if writing and g.rooms[cid]["archived"]:
        fail(409, "班级已归档，讨论仅可阅读")


def visible(cid):
    if g.active:
        return """d.class_id=? AND d.category='考试通知'
                  AND d.exam_id IN (SELECT value FROM json_each(?))""", [cid, obj(g.active)]
    rooms = [cid] if cid else list(g.rooms)
    return """d.class_id IN (SELECT value FROM json_each(?)) AND (d.exam_id IS NULL OR EXISTS (
        SELECT 1 FROM exams e WHERE e.id=d.exam_id AND e.state='published'
        AND (d.category='考试通知' OR (e.published_at IS NOT NULL AND e.end<=?))
        AND (?='admin' OR (?='teacher' AND e.owner_id=?) OR EXISTS (
            SELECT 1 FROM participants p WHERE p.exam_id=e.id AND p.user_id=?))))""", [
        obj(rooms), g.clock, g.user["role"], g.user["role"], uid(), uid()]


def context(cid):
    room = g.rooms[cid]
    return {"roomName": room["name"], "archived": bool(room["archived"]), "manager": g.manager,
            "restricted": bool(g.active), "serverTime": g.clock, "nextChange": g.change}


def shared_problems(cid, pid=None):
    # Only published project labels shared with the whole class, never files or private banks.
    fields = "p.id,json_extract(json_remove(v.metadata,'$.files'),'$.title') title" if cid else "b.class_id"
    return db().execute(f"""SELECT {fields} FROM projects p JOIN banks b ON b.id=p.bank_id
        JOIN problem_versions v INDEXED BY problem_summary ON v.problem_id=p.id
        WHERE (b.id='builtin' OR b.class_id=coalesce(?, b.class_id)) AND (? IS NULL OR p.id=?) AND {catalog.READ_BANK}
        AND v.version=(SELECT version FROM problem_versions WHERE problem_id=p.id AND status='已发布'
                       ORDER BY seq DESC LIMIT 1) ORDER BY p.id""", (cid, pid, pid, uid(), uid()))


def class_exam(eid):
    row = db().execute(exams.EXAM_SQL + """ WHERE e.id=:eid AND e.state='published'
        AND json_extract(e.config,'$.personal')=0""", {"eid": eid, "user": uid()}).fetchone()
    if row and (exams.manager(row) or row["participating"]):
        return row


def exam_link(eid, cid, category, pid):
    row = class_exam(eid)
    if not row:
        fail(404, "考试不存在或无权查看")
    config = json.loads(row["config"])
    if config.get("classId") != cid:
        fail(404, "请选择本班考试")
    if category == "考试通知":
        if pid or row["end"] <= g.clock:
            fail(409, "考试通知仅用于未结束的考试，不能关联题目")
    else:
        if not row["published_at"] or row["end"] > g.clock:
            fail(409, "成绩发布后才能进行考试复盘")
        if pid and pid not in exams.problem_weights(config):
            fail(404, "题目不在本场试卷中")


@bp.get("/problems/<pid>/discussions")
def problem_boards(pid):
    if g.active:
        return ok([])
    eid = request.args.get("exam")
    if eid:
        row = class_exam(eid)
        if not row or not row["published_at"] or row["end"] > g.clock:
            return ok([])
        config = json.loads(row["config"])
        if pid not in exams.problem_weights(config):
            return ok([])
        target = config.get("classId")
        if not target:
            return ok([])
    else:
        project = shared_problems(None, pid).fetchone()
        if not project:
            return ok([])
        target = project["class_id"]
    where, args = visible(None)
    if eid:
        where += " AND d.exam_id=?"
        args.append(eid)
    counts = dict(db().execute(f"""SELECT d.class_id,count(*) FROM discussions d
        WHERE {where} AND d.problem_id=? GROUP BY d.class_id""", [*args, pid]))
    return ok([{"id": cid, "name": room["name"], "count": counts.get(cid, 0)}
               for cid, room in g.rooms.items() if not target or target == cid])


def byline(row):
    return {"id": row["id"], "author": row["nickname"], "teacher": bool(row["staff"]),
            "mine": row["author_id"] == uid(), "created": row["created"]}


def summary(row):
    return {**byline(row), "title": row["title"], "category": row["category"],
            "problemId": row["problem_id"], "examId": row["exam_id"], "acceptedId": row["accepted"],
            "pinned": bool(row["pinned"]), "closed": bool(row["closed"])}


@bp.get(BOARD)
def board(cid):
    where, args = visible(cid)
    latest = """coalesce((SELECT MAX(created) FROM discussion_replies WHERE topic_id=d.id),d.created)"""
    if request.args.get("activity"):
        last = db().execute(f"SELECT max({latest}) FROM discussions d WHERE " + where, args).fetchone()[0]
        return ok({"latest": last})
    problems = [] if g.active else [dict(p) for p in shared_problems(cid)]
    if not g.active:
        for key, field in (("problem","problem_id"), ("exam","exam_id"), ("category","category")):
            if request.args.get(key):
                where += f" AND d.{field}=?"
                args.append(request.args[key])
        keyword = request.args.get("q", "").strip().lower()
        if keyword:
            titles = {p["id"]: p["title"] for p in problems}
            def matches(pid, *texts):
                return any(keyword in (s or "").lower() for s in (*texts, pid, titles.get(pid)))
            db().create_function("matches", -1, matches)
            where += """ AND matches(d.problem_id,d.title,substr(d.content,1,160),u.nickname,
                (SELECT json_extract(config,'$.title') FROM exams WHERE id=d.exam_id))"""
    source = f" FROM discussions d JOIN users u ON d.author_id=u.id WHERE {where}"
    paging = {}
    limit = ""
    if "page" in request.args or "page_size" in request.args:
        page, size = catalog.pagination(15)
        total = db().execute("SELECT count(*)" + source, args).fetchone()[0]
        page = min(page, max(1, (total + size - 1) // size))
        paging = {"total": total, "page": page, "page_size": size}
        limit = " LIMIT ? OFFSET ?"
        args.extend([size, (page-1)*size])
    rows = db().execute(f"""SELECT d.id,d.author_id,d.staff,d.title,d.category,d.created,d.problem_id,
        d.exam_id,d.accepted,d.pinned,d.closed,substr(d.content,1,160) preview,u.nickname,{latest} AS latest,
        (SELECT count(*) FROM discussion_replies WHERE topic_id=d.id) AS replies
        {source} ORDER BY d.pinned DESC,latest DESC,d.rowid DESC{limit}""", args)
    items = [{**summary(r), "preview": r["preview"], "replyCount": r["replies"]} for r in rows]
    return ok({**context(cid), **paging, "items": items, "problems": problems})


def manager_only():
    if not g.manager:
        fail(403, "仅任课教师或管理员可操作")


@bp.post(BOARD)
def create(cid):
    data = body()
    title = catalog.text_field(data.get("title"), "标题", 80)
    content = catalog.text_field(data.get("content"), "正文", 10000)
    category = data.get("category")
    if category not in ("题目答疑", "经验分享", "考试复盘", "考试通知"):
        fail(400, "请选择讨论分类")
    if category == "考试通知":
        manager_only()
    pid, eid = data.get("problemId"), data.get("examId")
    if pid is not None:
        pid = catalog.text_field(pid, "题目编号", 100)
    if category in ("考试通知", "考试复盘"):
        eid = catalog.text_field(eid, "考试编号", 100)
        exam_link(eid, cid, category, pid)
    elif eid is not None:
        fail(400, "该分类不能关联考试")
    elif pid and not shared_problems(cid, pid).fetchone():
        fail(404, "只可关联内置题或本班已发布的共享题")
    tid = ident("topic")
    db().execute("""INSERT INTO discussions
        (id,class_id,author_id,staff,title,content,category,created,problem_id,exam_id)
        VALUES(?,?,?,?,?,?,?,?,?,?)""", (tid, cid, uid(), g.manager, title, content, category, g.clock, pid, eid))
    return ok({"id": tid}, 201)


def find_topic(cid, tid):
    where, args = visible(cid)
    row = db().execute("""SELECT d.*,u.nickname FROM discussions d JOIN users u ON d.author_id=u.id
        WHERE d.id=? AND """ + where, [tid, *args]).fetchone()
    if not row:
        fail(404, "讨论不存在或当前不可查看")
    return row


@bp.get(THREAD)
def detail(cid, tid):
    row = find_topic(cid, tid)
    project = shared_problems(cid, row["problem_id"]).fetchone() if row["problem_id"] else None
    exam = db().execute("SELECT json_extract(config,'$.title') FROM exams WHERE id=?", (row["exam_id"],)).fetchone()
    replies = db().execute("""SELECT r.*,u.nickname FROM discussion_replies r JOIN users u ON r.author_id=u.id
        WHERE r.topic_id=? ORDER BY r.created,r.rowid""", (tid,))
    return ok({**context(cid), **summary(row), "content": row["content"],
               "problemTitle": project["title"] if project else None, "examTitle": exam[0] if exam else None,
               "replies": [{**byline(r), "content": r["content"], "parentId": r["parent_id"],
                            "endorsed": bool(r["endorsed"])} for r in replies]})


def check_open(topic):
    if topic["closed"] or topic["category"] == "考试通知":
        fail(409, "该讨论已关闭回复")


def find_reply(tid, rid):
    row = db().execute("SELECT * FROM discussion_replies WHERE topic_id=? AND id=?", (tid, rid)).fetchone()
    if not row:
        fail(404, "回复不存在")
    return row


@bp.post(THREAD + "/replies")
def reply(cid, tid):
    check_open(find_topic(cid, tid))
    data = body()
    content = catalog.text_field(data.get("content"), "回复", 10000)
    parent = data.get("parentId")
    if parent is not None:
        parent = find_reply(tid, catalog.text_field(parent, "回复编号", 100))["id"]
    rid = ident("reply")
    db().execute("""INSERT INTO discussion_replies(id,topic_id,author_id,staff,parent_id,content,created)
        VALUES(?,?,?,?,?,?,?)""", (rid, tid, uid(), g.manager, parent, content, g.clock))
    return ok({"id": rid}, 201)


@bp.route(THREAD, methods=["PATCH", "DELETE"])
def moderate(cid, tid):
    manager_only()
    find_topic(cid, tid)
    if request.method == "DELETE":
        db().execute("DELETE FROM discussions WHERE id=?", (tid,))
        audit("删除讨论", f"{cid} {tid}")
    else:
        data = body()
        if set(data) not in ({"closed"}, {"pinned"}) or type(next(iter(data.values()))) is not bool:
            fail(400, "请指定置顶或关闭状态")
        db().execute("UPDATE discussions SET pinned=coalesce(?,pinned),closed=coalesce(?,closed) WHERE id=?",
                     (data.get("pinned"), data.get("closed"), tid))
        audit("管理讨论", f"{cid} {tid} {obj(data)}")
    return ok()


@bp.route(THREAD + "/replies/<rid>", methods=["PATCH", "DELETE"])
def moderate_reply(cid, tid, rid):
    topic = find_topic(cid, tid)
    answer = find_reply(tid, rid)
    if request.method == "DELETE":
        manager_only()
        db().execute("DELETE FROM discussion_replies WHERE id=?", (rid,))
        audit("删除回复", f"{cid} {tid} {rid}")
        return ok()
    check_open(topic)
    data = body()
    if set(data) == {"accepted"} and type(data["accepted"]) is bool:
        if topic["author_id"] != uid() or answer["author_id"] == uid():
            fail(403, "仅发帖人可采纳他人的回复")
        if data["accepted"]:
            db().execute("UPDATE discussions SET accepted=? WHERE id=?", (rid, tid))
        else:
            db().execute("UPDATE discussions SET accepted=NULL WHERE id=? AND accepted=?", (tid, rid))
    elif set(data) == {"endorsed"} and type(data["endorsed"]) is bool:
        manager_only()
        db().execute("UPDATE discussion_replies SET endorsed=? WHERE id=?", (data["endorsed"], rid))
    else:
        fail(400, "请指定采纳或教师推荐状态")
    return ok()
