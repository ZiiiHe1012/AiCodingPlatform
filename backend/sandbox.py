"""Trusted grading containers and student-owned interactive execution."""
import base64
import json
import os
import subprocess

from .capacity import slot
from .curriculum import UPSTREAM_IDS
from .student_runner import Interrupted, RunnerUnavailable, ServiceFault, TransientServiceFault, execute

DEFAULT_RUNNER_IMAGE = "codelab-runner:6"


def task_payload(project, instruction, problem):
    stack = problem["stack"].lower()
    runtime = "python" if "python" in stack else "node" if any(s in stack for s in ("typescript", "node", "vue", "javascript", "html")) else None
    if runtime is None:
        raise ServiceFault("该工程的技术栈尚未配置运行器。")
    limits = problem.get("evaluation") or {}
    preview = instruction["action"] == "preview"
    seconds = max(40 if preview else 1, min(int(limits.get("timeout", 30)), 120))
    memory = max(512 if preview else 64, min(int(limits.get("memory", 256)), 1024))
    payload = {"project": project, "instruction": instruction, "runtime": runtime, "seconds": seconds, "memory": memory}
    if problem.get("id") in UPSTREAM_IDS:
        payload["problem_id"] = problem["id"]
    return payload


def grading_image():
    image = os.environ.get("CODELAB_RUNNER_IMAGE", DEFAULT_RUNNER_IMAGE)
    try:
        return subprocess.check_output(["docker", "image", "inspect", "--format", "{{.Id}}", "--", image],
                                       stderr=subprocess.DEVNULL, text=True, timeout=5).strip()
    except (OSError, subprocess.SubprocessError):
        return None


def sandbox(project, instruction, problem, checkpoint=lambda: None, *, image=None):
    """Only trusted grading workers call this function."""
    with slot("code", checkpoint):
        return execute(image or os.environ.get("CODELAB_RUNNER_IMAGE", DEFAULT_RUNNER_IMAGE),
                       task_payload(project, instruction, problem), checkpoint)


def build_preview(project, problem, workspace, checkpoint=lambda: None, *, actions=()):
    from .local_runner import dispatch
    request = {"action": "preview", "input": {"actions": list(actions), "problem_id": problem["id"]}}
    result = dispatch(workspace, task_payload(project, request, problem), checkpoint)
    if result["code"] != 0:
        reason = "网页预览超时。" if result["timed_out"] else result["output"][-1800:]
        raise ValueError(reason or "工程页面未能构建。")
    try:
        page = json.loads(result["output"].splitlines()[-1])
        if not isinstance(page, dict) or not isinstance(page.get("image"), str):
            raise ValueError()
        pixels = base64.b64decode(page["image"], validate=True)
        if (not pixels.startswith(b"\x89PNG\r\n\x1a\n") or (page.get("width"), page.get("height")) != (960, 600)
                or not isinstance(page.get("controls"), list) or len(page["controls"]) > 60
                or not isinstance(page.get("text"), str)):
            raise ValueError()
        return {key: page[key] for key in ("width", "height", "image", "text", "controls")}
    except (IndexError, TypeError, ValueError) as exc:
        raise ValueError("预览输出无效或超过大小限制。") from exc
