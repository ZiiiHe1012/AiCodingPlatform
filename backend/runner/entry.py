"""Runs INSIDE the disposable container; never import a candidate module on the host."""
import importlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
import sys


def payment(scenario):
    from app.payments import handle_paid
    from app.repository import Store
    store = Store()
    results = []
    for step in scenario:
        if "stock" in step:
            store.stock["book"] = step["stock"]
            continue
        try:
            result = handle_paid(store, step)
            rejected = isinstance(result, dict) and result.get("accepted") is False
        except Exception:
            rejected = True
        results.append([rejected, store.stock["book"], store.orders["O-1"]["status"],
                        step["id"] in store.events])
    return results


def billing(scenario):
    from app.billing import bill
    order, user, coupon = scenario
    audit = []
    prices = [bill(order, user, coupon, audit) for _ in range(2)]
    return [prices, order, user, len(audit),
            all(isinstance(e, dict) and "user" not in e for e in audit)]


def contacts(rows):
    from app.importer import import_contacts
    result = import_contacts(rows)
    def rejected(group):
        return [[row["line"], bool(row.get("reason"))] for row in result[group]]
    return [result["saved"], rejected("duplicates"), rejected("invalid")]


def approval(scenario):
    from app.approval import approve
    expense = {"id": "R-28", "owner": "candidate", "amount": scenario["amount"],
               "status": "pending", "audit": []}
    observed = []
    for step in scenario["steps"]:
        try:
            updated = approve(expense, step["actor"], step["decision"], step.get("reason", ""))
            if isinstance(updated, dict) and "status" in updated:
                expense = updated
        except Exception:
            pass
        observed.append([expense["status"], len(expense.get("audit", []))])
    return observed


# The server supplies one of these course problem IDs. No host or student-provided paths select a checkout.
UPSTREAM = Path("/opt/codelab/upstream")
BENCHMARK_BIN = Path("/opt/codelab/benchmark/bin")


def main():
    envelope = json.load(sys.stdin)
    req = envelope["instruction"]
    profile = None
    if "problem_id" in envelope:
        profile = json.loads((UPSTREAM / "registry.json").read_text())[envelope["problem_id"]]
    if len(sys.argv) == 1:
        print("CODELAB-UPSTREAM-READY/5" if profile else "CODELAB-RUNNER-READY/2", flush=True)
    if profile and len(sys.argv) == 1:
        # Historical checkouts run with their pinned interpreter. Other courses retain Python 3.12.
        return subprocess.run([str(BENCHMARK_BIN / "python"), "-I", __file__, "--upstream"],
                              input=json.dumps(envelope).encode()).returncode
    with tempfile.TemporaryDirectory(prefix="job-", dir="/tmp") as tmp:
        root = Path(tmp)
        if profile:
            imports = root / profile["imports"]
            if req["action"] not in ("call", "command", "verified"):
                raise ValueError("原仓工程只支持公开命令和独立验收。")
            shutil.copytree(UPSTREAM / profile["checkout"], root, dirs_exist_ok=True)
            os.environ.update(PATH=str(BENCHMARK_BIN) + os.pathsep + os.environ["PATH"],
                              PYTHONPATH=str(imports), PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
                              PYTHONDONTWRITEBYTECODE="1", OPENBLAS_NUM_THREADS="1", TZ="UTC", LC_ALL="C.UTF-8")
            sys.path.insert(0, str(imports))
        for relative, content in envelope["project"].items():
            target = (root / relative).resolve()
            if not target.is_relative_to(root) or target == root:
                raise ValueError("工程文件路径无效")
            if profile and relative not in profile["editable"] and (req["action"] != "command" or target.exists()):
                # Student tests run in public checks only. Never replace the upstream tests.
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        os.chdir(root)
        Path(os.environ["HOME"]).mkdir(parents=True, exist_ok=True)
        if envelope["runtime"] == "node" or (req["action"] == "preview"):
            # Vite writes caches under node_modules. Expose installed immutable dependencies
            # individually so those caches can be written inside this job's own workspace.
            modules = root / "node_modules"
            modules.mkdir(exist_ok=True)
            for dependency in Path("/opt/codelab/js/node_modules").iterdir():
                target = modules / dependency.name
                if not target.exists():
                    target.symlink_to(dependency)
            os.environ["PATH"] = str(modules / ".bin") + os.pathsep + os.environ["PATH"]
        if profile and req["action"] == "verified":
            return subprocess.run([sys.executable, "/opt/codelab/verified.py"],
                                  input=json.dumps(req["plan"]).encode()).returncode
        if req["action"] == "command":
            return subprocess.run(req["argv"], stdin=subprocess.DEVNULL).returncode
        if req["action"] == "preview":
            # Release the bundler and its helper threads before starting Chromium.
            with tempfile.TemporaryDirectory(prefix="page-", dir="/tmp") as dist:
                build = subprocess.run(["node", "/opt/codelab/js/js-entry.mjs", dist], input=json.dumps(req).encode())
                if build.returncode:
                    return build.returncode
                render = subprocess.run(["node", "/opt/codelab/preview.cjs", dist], input=json.dumps(req["input"]).encode())
                return render.returncode
        if envelope["runtime"] == "node":
            if req["action"] == "call" and req.get("kwargs"):
                raise ValueError("JavaScript 函数调用需要位置参数")
            run = subprocess.run(["/opt/codelab/js/node_modules/.bin/tsx", "/opt/codelab/js/js-entry.mjs"],
                                 input=json.dumps(req).encode())
            return run.returncode
        sys.path.insert(0, os.getcwd())
        if req["action"] == "call":
            fn = getattr(importlib.import_module(req["module"]), req["function"])
            result = fn(*req.get("args", []), **req.get("kwargs", {}))
        else:
            fn = {"payment": payment, "billing": billing, "contacts": contacts, "approval": approval}[req["action"]]
            result = fn(req["input"])
        print(json.dumps(result, ensure_ascii=True, allow_nan=False))
        return 0


if __name__ == "__main__":
    sys.exit(main())
