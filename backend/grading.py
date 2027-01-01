"""Teacher-side oracles. Expected values, hidden fixtures and raw output stay on the worker."""
from difflib import SequenceMatcher
import json
import re
from flask import current_app, has_app_context

from . import model_client
from .core import digest, obj
from .curriculum import UPSTREAM_IDS
from .sandbox import ServiceFault, TransientServiceFault, grading_image, sandbox

RUBRIC_VERSION = "engineering-v3"


def criterion(name, weight, partial, full):
    return {"name": name, "weight": weight, "partial": partial, "full": full}


CRITERIA = {
    "D3": {
        "clarity": criterion("命名与意图", 30, "能辨认主要步骤，但需猜测值的含义", "名称、条件与返回值直接表达业务意图"),
        "structure": criterion("控制流与职责", 40, "主路径可读，分支或状态变化分散", "职责集中，分支和状态变化可逐步追踪"),
        "maintenance": criterion("维护成本", 30, "局部可改，但同一规则散落多处", "规则只定义一次，改动聚焦且无多余抽象"),
    },
    "D4": {
        "interfaces": criterion("接口与边界", 40, "主调用可用，部分调用方需要了解内部细节", "接口符合题意，兼容已有调用方，依赖方向清晰"),
        "state": criterion("状态与失败处理", 35, "处理了常见失败，仍有残留状态或副作用", "错误可追踪，失败不破坏数据，副作用范围明确"),
        "efficiency": criterion("算法与资源", 25, "小样例可行，存在不必要的扫描或资源占用", "算法和资源生命周期适合题目规模，无多余开销"),
    },
    "D5": {
        "behavior": criterion("核心场景", 30, "只覆盖单个常见输入", "关键需求有可重复的输入、操作与预期结果"),
        "boundaries": criterion("边界与反例", 30, "尝试了异常输入，未触及主要风险", "反例针对具体失败机制，能区分正确和错误行为"),
        "assertions": criterion("断言与回归", 40, "只检查返回状态或部分结果", "断言核对关键结果与副作用，缺陷重现时会失败"),
    },
    "D6": {
        "diagnosis": criterion("独立诊断", 35, "描述了现象，未解释成因", "用具体输入或代码位置解释需求、成因和影响"),
        "tradeoffs": criterion("方案取舍", 30, "说明做法，缺少选择依据", "结合约束比较方案，交代代价与局限"),
        "verification": criterion("验证证据", 35, "有验证步骤，缺少实际观察", "列出可复查的输入、预期、实测结果及差异解释"),
    },
}
LEVELS = {0: "未体现或与要求相反", 25: "有尝试，关键环节缺失", 50: "部分达成",
          75: "主要要求达成，仍有具体缺口", 100: "充分达成"}
MAX_CONTEXT_BYTES = 160000


GROUPS = {"D1": "FAIL_TO_PASS", "D2": "PASS_TO_PASS"}


def parse_private_tests(mapping, *, upstream=False):
    if set(mapping) != {"cases.json"}:
        raise ValueError("隐藏验收须仅含 tests/hidden/cases.json。")
    try:
        cases = json.loads(mapping["cases.json"])
    except (ValueError, TypeError) as exc:
        raise ValueError("cases.json 不是有效的 JSON。") from exc
    if upstream and isinstance(cases, dict):
        if cases.get("runner") not in ("django", "pytest", "sympy"):
            raise ValueError("原仓测试框架无效。")
        for key in ("files", *GROUPS.values()):
            values = cases.get(key)
            if (not isinstance(values, list) or not values or not all(isinstance(v, str) and v for v in values)
                    or len(set(values)) != len(values)):
                raise ValueError(f"原仓 {key} 清单为空、重复或无效。")
        if set(cases["FAIL_TO_PASS"]).intersection(cases["PASS_TO_PASS"]):
            raise ValueError("F2P 和 P2P 清单重叠。")
        return cases
    if not isinstance(cases, list) or not 2 <= len(cases) <= 24:
        raise ValueError("请配置 2 至 24 条隐藏验收。")
    result = []
    for case in cases:
        if not isinstance(case, dict) or case.get("dimension") not in ("D1", "D2"):
            raise ValueError("每条验收须指定 D1 或 D2。")
        if not re.fullmatch(r"[A-Za-z][\w]*(?:\.[A-Za-z][\w]*)*", str(case.get("module", "")), re.ASCII):
            raise ValueError("隐藏验收的 module 无效。")
        if not re.fullmatch(r"[A-Za-z][\w]*", str(case.get("function", "")), re.ASCII):
            raise ValueError("隐藏验收的 function 无效。")
        if not isinstance(case.get("args", []), list) or not isinstance(case.get("kwargs", {}), dict):
            raise ValueError("args 必须为数组，kwargs 必须为对象。")
        if "expected" not in case:
            raise ValueError("每条验收须指定 expected。")
        result.append((case["dimension"], {"action": "call", "module": case["module"],
                      "function": case["function"], "args": case.get("args", []),
                      "kwargs": case.get("kwargs", {})}, case["expected"]))
    if {d for d, _, _ in result} != {"D1", "D2"}:
        raise ValueError("D1 和 D2 各须至少一条验收。")
    return result


def builtin_cases(problem):
    if problem.get("version") != "v2.0":
        return []
    cases = []
    def add(dim, action, value, expected):
        cases.append((dim, {"action": action, "input": value}, expected))
    if problem["id"] == "E1002" and problem.get("repository") == "order-service":
        def paid(key, order="O-1", amount=9900):
            return {"id": key, "order_id": order, "amount": amount}
        ok = [False, 8, "paid", True]
        # A duplicate may be acknowledged or explicitly rejected. Only state changes are graded.
        add("D1", "payment", [paid("p-20"), paid("p-20")], [ok, [None, 8, "paid", True]])
        add("D1", "payment", [paid("p-21"), paid("p-22")], [ok, [None, 8, "paid", None]])
        add("D1", "payment", [paid("single")], [ok])
        add("D1", "payment", [{"stock": 2}, paid("last")], [[False, 0, "paid", True]])
        add("D2", "payment", [paid("overpaid", amount=9901)], [[True, 10, "pending", False]])
        add("D2", "payment", [paid("p-23", amount=9899)], [[True, 10, "pending", False]])
        add("D2", "payment", [paid("p-24", order="O-404")], [[True, 10, "pending", False]])
        add("D2", "payment", [{"stock": 1}, paid("p-25"), {"stock": 10}, paid("p-25")],
            [[True, 1, "pending", False], ok])
    elif problem["id"] == "E1007" and problem.get("repository") == "contact-importer":
        def person(n, email):
            return {"name": n, "email": email}
        a, b = person("A", "a@ex.cn"), person("B", "b@ex.cn")
        add("D1", "contacts", [person(" A ", " A@EX.CN "), b, a], [[a, b], [[3, True]], []])
        add("D1", "contacts", [b, a], [[b, a], [], []])
        add("D1", "contacts", [a, person("Other", "A@EX.CN")], [[a], [[2, True]], []])
        add("D1", "contacts", [person(" B ", " B@EX.CN ")], [[b], [], []])
        add("D2", "contacts", [person("", a["email"]), a], [[a], [], [[1, True]]])
        add("D2", "contacts", [a, a, a], [[a], [[2, True], [3, True]], []])
        add("D2", "contacts", [], [[], [], []])
        add("D2", "contacts", [person("", "x@ex.cn"), b, person("C", "bad"), b],
            [[b], [[4, True]], [[1, True], [3, True]]])
    elif problem["id"] == "E1008" and problem.get("repository") == "billing-core":
        for dimension, order_id, amount, member, coupon, due in [
                ("D1", "BK-7", 805, True, 100, 624), ("D1", "BK-8", 317, False, 53, 264),
                ("D1", "BK-9", 1200, True, 0, 1080), ("D1", "BK-10", 999, False, 0, 999),
                ("D2", "BK-11", 100, True, 90, 0), ("D2", "BK-12", 1, False, 0, 1),
                ("D2", "BK-9", 52, True, 70, 0), ("D2", "BK-10", 0, False, 0, 0)]:
            order = {"id": order_id, "amount": amount}
            user = {"id": "member-3", "member": member}
            add(dimension, "billing", [order, user, coupon], [[due, due], order, user, 2, True])
    elif problem["id"] == "E1005" and problem.get("repository") == "expense-workflow":
        manager = {"id": "mason", "role": "manager"}
        finance = {"id": "fay", "role": "finance"}
        def decision(actor, value="approve", reason=""):
            return {"actor": actor, "decision": value, "reason": reason}
        def approval(dim, amount, steps, expected):
            add(dim, "approval", {"amount": amount, "steps": steps}, expected)
        approval("D1", 5000, [decision(manager)], [["approved", 1]])
        approval("D1", 5001, [decision(manager), decision(finance)], [["finance_pending", 1], ["approved", 2]])
        rejection = {**decision(manager, "reject"), "reason": "缺少凭证"}
        approval("D1", 1200, [rejection], [["rejected", 1]])
        approval("D1", 8000, [decision(manager)], [["finance_pending", 1]])
        approval("D2", 350, [decision({"id": "candidate", "role": "manager"})], [["pending", 0]])
        approval("D2", 350, [rejection, decision(manager)], [["rejected", 1], ["rejected", 1]])
        approval("D2", 100, [decision(manager), decision(manager)], [["approved", 1], ["approved", 1]])
        approval("D2", 200, [decision(manager, "reject")], [["pending", 0]])
    elif problem["id"] == "E1001" and problem.get("repository") == "support-desk":
        ticket = {"id": "R-3", "title": "导出", "status": "open", "assignee": None, "resolution": ""}
        def ticket_case(dim, steps, result):
            add(dim, "ticket", {"ticket": ticket, "steps": steps}, result)
        ticket_case("D1", [{"assignee": "lin"}], ["ok", "open", "lin", True])
        active = [{"assignee": "lin"}, {"status": "active"}]
        ticket_case("D1", active, ["ok", "active", "lin", True])
        add("D1", "ticket", {"ticket": {**ticket, "assignee": "lin"}, "steps": [{"status": "active"}]},
            ["ok", "active", "lin", True])
        ticket_case("D2", active + [{"status": "resolved", "resolution": ""}], ["rejected", True])
        ticket_case("D2", [{"assignee": "lin"}, {"status": "resolved", "resolution": "完成"}],
                    ["rejected", True])
        ticket_case("D1", [{"assignee": "lin"}, {"status": "active"}, {"resolution": "已修复", "status": "resolved"}],
                    ["ok", "resolved", "lin", True])
        ticket_case("D2", [{"assignee": "chen"}], ["rejected", True])
        ticket_case("D2", [{"status": "active"}], ["rejected", True])
    elif problem["id"] == "E1003" and problem.get("repository") == "team-wiki":
        teammate = {"id": "fixture-member", "team": "B"}
        add("D1", "document", {"id": "D-1", "actor": teammate}, "D-1")
        add("D1", "document", {"id": "D-2", "actor": teammate}, "D-2")
        external = {"id": "fixture-external", "team": "A"}
        add("D1", "document", {"id": "D-2", "actor": external}, "D-2")
        add("D2", "document", {"id": "D-1", "actor": external}, "forbidden")
        add("D2", "document", {"id": "missing-fixture", "actor": teammate}, "not_found")
        # Reuse the author-supplied permission contract from the immutable problem snapshot.
        add("D2", "published_checks", {"source": problem["files"]["tests/project.test.ts"]}, True)
    elif problem["id"] == "E1004" and problem.get("repository") == "notification-center":
        for dim, channel, outcomes, result in [
            ("D1", "email", ["temporary", "temporary", "ok"], [True, 3]),
            ("D1", "sms", ["ok"], [True, 1]),
            ("D1", "sms", ["temporary", "ok"], [True, 2]),
            ("D1", "email", ["ok"], [True, 1]),
            ("D2", "sms", ["temporary", "permanent", "ok"], [False, 2]),
            ("D2", "email", ["temporary"] * 3 + ["ok"], [False, 3]),
            ("D2", "email", ["permanent"], [False, 1]),
            ("D2", "unsupported", ["ok"], [False, 0]),
        ]:
            add(dim, "notify", {"channel": channel, "message": "fixture", "outcomes": outcomes}, result)
    elif problem["id"] == "E1006" and problem.get("repository") == "customer-search":
        add("D1", "search", ["slow", "latest"], [["latest"], False, False])
        add("D1", "search", ["broken", "retry"], [["retry"], False, False])
        add("D1", "search", ["first", "second"], [["second"], False, False])
        add("D1", "search", ["first", "", "again"], [["again"], False, False])
        add("D2", "search", ["first", ""], [[], False, False])
        add("D2", "search", ["slow", "broken"], [[], False, True])
        add("D2", "search", ["slow", ""], [[], False, False])
        add("D2", "search", ["broken"], [[], False, True])
    elif problem["id"] == "E1009" and problem.get("repository") == "event-booking":
        joined = [["join", "N"], ["join", "O"], ["join", "P"]]
        queue = [["N", "confirmed"], ["O", "waiting"], ["P", "waiting"]]
        def booking(dim, steps, result, capacity=1):
            add(dim, "booking", {"capacity": capacity, "steps": steps}, result)
        booking("D1", joined, [["N", "confirmed"], ["O", "confirmed"], ["P", "waiting"]], capacity=2)
        booking("D1", joined + [["cancel", "O"], ["cancel", "N"]], [["P", "confirmed"]])
        booking("D2", joined + [["cancel", "P"]], queue[:2])
        booking("D2", joined + [["cancel", "N"], ["cancel", "N"]], [["O", "confirmed"], ["P", "waiting"]])
        booking("D1", joined, queue)
        booking("D1", joined + [["cancel", "N"]], [["O", "confirmed"], ["P", "waiting"]])
        booking("D2", joined + [["join", "N"], ["join", "P"]], queue)
        booking("D2", joined + [["cancel", "O"], ["cancel", "O"]], [["N", "confirmed"], ["P", "waiting"]])
    elif problem["id"] == "E1010" and problem.get("repository") == "api-client":
        for dim, method, responses, result in [
            ("D1", "GET", [503, 503, 200], [200, 3]),
            ("D1", "GET", ["network", 200], [200, 2]),
            ("D1", "GET", [200], [200, 1]),
            ("D1", "GET", [500, "network", 200], [200, 3]),
            ("D2", "GET", [503, 503, 503, 200], [None, 3]),
            ("D2", "POST", [503, 200], [None, 1]),
            ("D2", "GET", [404, 200], [None, 1]),
            ("D2", "GET", ["abort", 200], [None, 1]),
        ]:
            add(dim, "request", {"method": method, "responses": responses}, result)
    elif problem["id"] == "E1011" and problem.get("repository") == "release-console":
        current = {"id": "r5", "service": "api", "env": "prod", "time": 5, "status": "success"}
        def release(id_, timestamp, **updates):
            return {**current, "id": id_, "time": timestamp, **updates}
        a, b = release("first", 1), release("previous", 3)
        for dim, history, result in [
            ("D1", [b, a], "previous"), ("D1", [a, release("test", 4, env="test")], "first"),
            ("D1", [a, b, release("other", 4, service="worker")], "previous"),
            ("D1", [a, release("newest", 4), b], "newest"),
            ("D2", [], None), ("D2", [release("same-time", 5), a], "first"),
            ("D2", [a, release("future", 6), release("failure", 4, status="failed")], "first"),
            ("D2", [release("other", 4, service="other")], None),
        ]:
            add(dim, "release", {"current": current, "history": history}, result)
    elif problem["id"] == "E1012" and problem.get("repository") == "sales-dashboard":
        orders = [{"id": "one", "month": "2026-02", "status": "paid", "amount": 123},
                  {"id": "two", "month": "2026-02", "status": "refunded", "amount": 400},
                  {"id": "three", "month": "2026-03", "status": "paid", "amount": 800}]
        feb, mar, empty = {"count": 1, "total": 123}, {"count": 1, "total": 800}, {"count": 0, "total": 0}
        extra = {**orders[0], "id": "four", "amount": 77}
        for dim, rows, months, values in [
            ("D1", orders, ["2026-02"], [feb]), ("D1", orders, ["2026-03"], [mar]),
            ("D1", orders + [extra], ["2026-02"], [{"count": 2, "total": 200}]),
            ("D1", [extra, orders[2]], ["2026-03", "2026-02"], [mar, {"count": 1, "total": 77}]),
            ("D2", orders[1:2], ["2026-02"], [empty]),
            ("D2", orders, ["2026-04", "2026-03"], [empty, mar]),
            ("D2", orders, ["2026-03", "2026-02", "2026-03"], [mar, feb, mar]),
            ("D2", [], ["2026-04"], [empty]),
        ]:
            add(dim, "metrics", {"orders": rows, "months": months}, [values, True])
    return cases


def test_version(problem, private):
    manifest = private if private else builtin_cases(problem)
    return digest(obj([problem["id"], problem["version"], manifest]))


def prompt_version():
    return digest(obj([model_client.RUBRIC_PROMPT, CRITERIA, LEVELS]))


def verified_outcomes(project, problem, plan, checkpoint, image=None, *, baseline=False):
    run = sandbox(project, {"action": "verified", "plan": plan}, problem, checkpoint, image=image)
    if run["timed_out"]:
        fault = TransientServiceFault if baseline else ServiceFault
        raise fault("原仓验收超时，未取得完整结果。")
    if run["code"] != 0:
        raise ServiceFault("原仓测试环境或用例收集失败。")
    try:
        report = json.loads(run["output"])
    except ValueError as exc:
        raise ServiceFault("原仓验收未返回有效结果。") from exc
    outcomes = {}
    for group in GROUPS.values():
        codes = report.get(group) if isinstance(report, dict) else None
        if not isinstance(codes, str) or len(codes) != len(plan[group]) or set(codes) - {"P", "F", "S"}:
            raise ServiceFault(f"{group} 有未收集或异常的用例，不能按通过率计分。")
        outcomes[group] = dict(zip(plan[group], codes))
    return outcomes


def transition_scores(before, after, weights):
    counts = {"D1": [], "D2": []}
    skipped = {"D1": 0, "D2": 0}
    for dim, group in GROUPS.items():
        for name, old in before[group].items():
            new = after[group][name]
            if old == new == "S":
                skipped[dim] += 1
                continue
            if "S" in (old, new) or (dim == "D2" and old != "P"):
                raise ServiceFault("原仓回归测试起始状态异常，或前后测试范围不一致。")
            # Some official repairs already pass with the classroom's database or dependency versions.
            counts["D2" if old == "P" else "D1"].append(new == "P")
    rows = []
    for i, (dim, group) in enumerate(GROUPS.items()):
        passed, total = sum(counts[dim]), len(counts[dim])
        if not total:
            raise ServiceFault(f"{group} 没有可计分的用例。")
        description = f"{group} 通过 {passed}/{total} 项。"
        if skipped[dim]:
            description += f"前后均跳过 {skipped[dim]} 项，未计入，需复核。"
        rows.append({"id": dim, "weight": weights[i], "score": round(100 * passed / total, 2),
                     "group": group, "passed": passed, "total": total, "skipped": skipped[dim],
                     "evidence": [{"description": description}]})
    return rows


def objective_scores(project, problem, private, checkpoint):
    cases = (parse_private_tests(private, upstream=problem.get("id") in UPSTREAM_IDS)
             if private else builtin_cases(problem))
    if isinstance(cases, dict):
        image = grading_image() if has_app_context() else None
        cache = current_app.extensions.setdefault("grading_baselines", {}) if image else {}
        # Reuse only after two matching runs in the same immutable runner image.
        key = (image, digest(obj([problem, cases]))) if image else None
        prior, previous, stable = cache.get(problem["id"], (None, None, False))
        reuse = stable and prior == key
        before = previous if reuse else verified_outcomes(problem["files"], problem, cases, checkpoint,
                                                          image, baseline=True)
        after = verified_outcomes(project, problem, cases, checkpoint, image)
        scores = transition_scores(before, after, problem["weights"])
        if image and not reuse:
            cache[problem["id"]] = (key, before, prior == key and previous == before)
        return scores
    if not cases:
        return []
    passes = {"D1": [], "D2": []}
    for dim, probe, expected in cases:
        run = sandbox(project, probe, problem, checkpoint)
        success = False
        if run["code"] == 0 and not run.get("timed_out"):
            try:
                actual = json.loads(run["output"].splitlines()[-1])
                if probe["action"] == "payment" and len(actual) == len(expected):
                    actual = [[None if e is None else a for a, e in zip(row, ref)]
                              if isinstance(row, list) and len(row) == len(ref) else row
                              for row, ref in zip(actual, expected)]
                success = json.dumps(actual, sort_keys=True) == json.dumps(expected, sort_keys=True)
            except (ValueError, IndexError, TypeError):
                pass
        passes[dim].append(success)
    result = []
    for i, (dim, results) in enumerate(passes.items()):
        count = sum(results)
        result.append({"id": dim, "score": round(count * 100 / len(results), 2),
                       "weight": problem["weights"][i],
                       "evidence": [{"description": f"隐藏验收通过 {count}/{len(results)} 组，按组等权计分。"}]})
    return result


def _evidence(dim, key, mark, sources):
    reason = mark.get("reason")
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 1000:
        raise ValueError(f"{dim}.{key} 需要具体给分理由。")
    entry = {"criterion": key, "description": reason.strip()}
    if mark["score"] == 0 and not any(k in mark for k in ("file", "line", "quote")):
        return entry
    path, line, quote = mark.get("file"), mark.get("line"), mark.get("quote")
    if dim == "D6" and path is None:
        entry["source"] = "explanation"
    elif not isinstance(path, str):
        raise ValueError(f"{dim}.{key} 缺少文件路径。")
    else:
        entry["file"] = path
    lines = sources[dim].get(path, {})
    if type(line) is not int or line not in lines:
        raise ValueError(f"{dim}.{key} 请引用本项对应的作答行，未提供相应作答时应说明缺失。")
    if not isinstance(quote, str) or not quote.strip() or len(quote) > 500 or quote.strip() not in lines[line]:
        raise ValueError(f"{dim}.{key} 的引文须为对应行的原文片段。")
    return {**entry, "line": line, "quote": quote.strip()}


def validate_rubric(answer, sources, weights):
    rows = answer.get("dimensions") if isinstance(answer, dict) else None
    if not isinstance(rows, list) or len(rows) != len(CRITERIA):
        raise ValueError("模型评分缺少四个评审维度。")
    validated = []
    citations = set()
    for i, row in enumerate(rows, 2):
        dim = f"D{i + 1}"
        if not isinstance(row, dict) or row.get("id") != dim:
            raise ValueError("模型评分的维度无效。")
        rubric = CRITERIA[dim]
        marks = row.get("criteria")
        if not isinstance(marks, dict) or marks.keys() != rubric.keys():
            raise ValueError(f"{dim} 需要判据 {', '.join(rubric)}。")
        advice = row.get("suggestion")
        if not isinstance(advice, str) or not advice.strip() or len(advice) > 1200:
            raise ValueError(f"{dim} 需要一条针对作答的具体改进建议。")
        criteria, evidence = [], []
        for key, rule in rubric.items():
            mark = marks[key]
            score = mark.get("score") if isinstance(mark, dict) else None
            if type(score) not in (int, float) or score not in LEVELS:
                raise ValueError(f"{dim}.{key} 判据分须为 {list(LEVELS)} 中的一档。")
            entry = _evidence(dim, key, mark, sources)
            if score:
                citation = (entry.get("file"), entry["line"], entry["description"])
                if citation in citations:
                    raise ValueError(f"{dim}.{key} 复用了同一行的给分理由，请针对该判据解释。")
                citations.add(citation)
            evidence.append(entry)
            criteria.append({"id": key, "name": rule["name"], "weight": rule["weight"], "score": score})
        validated.append({"id": dim, "weight": weights[i], "criteria": criteria, "evidence": evidence,
                          "score": sum(c["score"] * c["weight"] for c in criteria) / 100,
                          "suggestion": advice.strip()})
    return validated


def _numbered(lines, indices, changed=()):
    return "\n".join(f"{'+' if i + 1 in changed else ''}{i + 1} | {lines[i]}" for i in indices)


def _test_file(path):
    parts = path.casefold().split("/")
    name = parts[-1].rsplit(".", 1)[0]
    return (parts[0] in ("tests", "test") or "__tests__" in parts or name.startswith("test_")
            or name.endswith(("_test", ".test", ".spec")))


def _review_files(initial, project, upstream, check):
    before, after = {}, {}
    implementation, tests, documents = {}, {}, {}
    for path in sorted(initial.keys() | project.keys()):
        check()
        if initial.get(path) == project.get(path):
            if not upstream:
                lines = project[path].splitlines()
                after[path] = _numbered(lines, range(len(lines)))
            continue
        left, right = initial.get(path, "").splitlines(), project.get(path, "").splitlines()
        old, new, changed = [], [], {}
        for group in SequenceMatcher(None, left, right).get_grouped_opcodes(6):
            for tag, a, b, c, d in group:
                if upstream:
                    old.extend(range(a, b))
                    new.extend(range(c, d))
                if tag != "equal":
                    changed.update((i + 1, right[i]) for i in range(c, d) if right[i].strip())
        if path in initial:
            before[path] = _numbered(left, old) if upstream else initial[path]
        if path in project:
            after[path] = _numbered(right, new if upstream else range(len(right)), changed)
        if changed:
            if path.casefold().endswith((".md", ".rst", ".txt")):
                documents[path] = changed
            elif _test_file(path):
                tests[path] = changed
            else:
                implementation[path] = changed
    return before, after, implementation, tests, documents


def review_project(snapshot, objective, trace, check, frozen, request_key):
    """Score the subjective rubric. Only invalid model output gets up to two repair attempts."""
    problem, project = snapshot["problemSnapshot"], snapshot["files"]
    initial = problem.get("files", {})
    upstream = problem.get("id") in UPSTREAM_IDS
    if not upstream:
        size = sum(len(text.encode()) for text in project.values())
        size += sum(len(text.encode()) for path, text in initial.items() if project.get(path) != text)
        if size > MAX_CONTEXT_BYTES:
            raise ValueError("提交快照超过模型评阅的上下文上限，需要人工评阅。")
    prior, numbered, implementation, tests, documents = _review_files(initial, project, upstream, check)
    explanation = snapshot.get("explanation", "").splitlines()
    notes = {i: text for i, text in enumerate(explanation, 1) if text.strip()}
    sources = {"D3": implementation, "D4": implementation, "D5": tests, "D6": {None: notes, **documents}}
    if not any((implementation, tests, documents, notes)):
        raise ValueError("没有可引用的作答改动或验证说明，需要人工评阅。")
    material = {
        "task": {k: problem[k] for k in ("id", "version", "title", "type", "stack", "description", "requirements",
                                         "acceptance", "constraints", "deliverables", "entryFile") if k in problem},
        "rubric_version": RUBRIC_VERSION,
        "rubric": CRITERIA, "levels": LEVELS, "test_files": list(tests), "documents": list(documents),
        "files": numbered, "baseline_for_changed_or_deleted_files": prior,
        "unchanged_files": sorted(k for k in project if k in initial and k not in prior),
        "explanation": _numbered(explanation, range(len(explanation))),
        "measured_objective_scores": {row["id"]: row["score"] for row in objective if row["id"] in ("D1", "D2")},
        "recorded_operations": trace,
    }
    if upstream:
        material["source_scope"] = "仅列出全部改动和相邻上下文，行号为各自文件实际行号。文件证据只引用展示的最终改动行。"
    content = obj(material)
    if len(content.encode("utf-8")) > MAX_CONTEXT_BYTES:
        raise ValueError("提交快照超过模型评阅的上下文上限，需要人工评阅。")
    messages = [{"role": "system", "content": model_client.RUBRIC_PROMPT}, {"role": "user", "content": content}]
    for attempt in range(3):
        check()
        try:
            answer, _ = model_client.chat(messages, 3200, check, model=frozen, request_key=f"{request_key}-{attempt}")
        except model_client.InvalidModelResponse as exc:
            error = str(exc)
        else:
            if isinstance(answer, dict) and answer.get("review") is True:
                raise ValueError("模型请求人工评阅，现有证据不足以确定四项评分。")
            try:
                return validate_rubric(answer, sources, problem["weights"])
            except ValueError as exc:
                error = str(exc)
        if attempt < 2:
            messages = messages[:2] + [{"role": "user", "content": f"上一份评分未通过校验：{error} 请按规则重新返回完整 JSON。"}]
    raise ValueError(f"评分经两次修复仍未通过校验：{error}")
