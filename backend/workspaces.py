"""Student workspaces and the preview endpoint for older clients."""
import hashlib
import json
import time

from flask import Blueprint, request

from . import exams, local_runner, sandbox
from .core import body, fail, ok, uid
from .ai_settings import assistant_model

bp = Blueprint("workspaces", __name__)


def workspace(scope, pid, write=False):
    if scope.startswith("practice-") and scope != "practice-" + pid:
        fail(404, "此题不属于当前练习。")
    eid = None if scope == "practice-" + pid else scope
    problem, paper = exams.context(pid, eid, write=write)
    if paper and not paper["participating"]:
        fail(403, "当前账号未参加这场考试。")
    draft = exams.saved(uid(), scope, pid, problem=problem)
    return paper, problem, draft


@bp.get("/workspaces/<scope>/<pid>")
def detail(scope, pid):
    paper, problem, draft = workspace(scope, pid)
    eid = paper["id"] if paper else None
    identity = json.dumps([uid(), scope, pid], separators=(",", ":")).encode()
    if request.args.get("runtime") == "browser":
        status, note = "ready", ""
    else:
        device, note = local_runner.device_state(uid())
        status = "ready" if device else "unavailable"
    if paper and paper["receipt"]:
        status, note = "closed", "已交卷。"
    return ok({"id": "WS-" + hashlib.sha256(identity).hexdigest()[:16], "problem_id": pid,
               "exam_id": eid, "runner_status": status, "runner_note": note, "version": draft["version"] if draft else 0,
               "preview_available": "index.html" in (draft["files"] if draft else problem["files"]),
               "stack": problem["stack"], "model": paper["model"] if paper else assistant_model()})


def preview_actions(value):
    if not isinstance(value, list) or len(value) > 25:
        fail(422, "最多可回放 25 次操作，请重置网页预览。")
    for action in value:
        if (not isinstance(action, dict) or type(action.get("index")) is not int
                or not 0 <= action["index"] < 60 or action.get("kind") not in ("click", "fill")):
            fail(422, "预览操作无效。")
        if action["kind"] == "fill":
            if not isinstance(action.get("value"), str) or len(action["value"]) > 500:
                fail(422, "预览输入不能超过 500 个字符。")
        if set(action) - {"index", "kind", "value"}:
            fail(422, "预览操作含未知字段。")
    return value


@bp.post("/workspaces/<scope>/<pid>/preview")
def preview(scope, pid):
    paper, problem, draft = workspace(scope, pid, write=True)
    eid = paper["id"] if paper else None
    request_data = body()
    version = draft["version"] if draft else 0
    if type(request_data.get("version")) is not int or version != request_data["version"]:
        fail(409, "工作区版本已改变，请重新保存并刷新预览。")
    project = draft["files"] if draft else problem["files"]
    if "index.html" not in project:
        fail(422, "当前项目没有网页入口，请在个人沙箱运行项目检查。")
    actions = preview_actions(request_data.get("actions", []))
    last_check = 0.0

    def checkpoint():
        nonlocal last_check
        if eid and time.monotonic() - last_check >= 0.5:
            exams.writer(exams.exam_row(eid))
            last_check = time.monotonic()

    try:
        result = sandbox.build_preview(project, problem, {"user_id": uid(), "exam_id": eid, "problem_id": pid},
                                       checkpoint, actions=actions)
    except sandbox.ServiceFault as exc:
        fail(503, str(exc))
    except ValueError as exc:
        fail(422, str(exc))
    if eid:
        exams.writer(exams.exam_row(eid))
    latest = exams.saved(uid(), scope, pid, problem=problem)
    if (latest["version"] if latest else 0) != version:
        fail(409, "构建期间草稿已更新，请刷新预览。")
    return ok({**result, "version": version})
