"""Per-turn tools. Only the submitted, authorized working copy is addressable."""
from dataclasses import dataclass

from .sandbox import RunnerUnavailable, ServiceFault


@dataclass
class Observation:
    value: str | dict | list
    event: str
    detail: str
    progress: bool = True


class InvalidArguments(Exception):
    pass


class PolicyViolation(Exception):
    pass


class Workspace:
    def __init__(self, data, run_test):
        rules = data["rules"]
        self.original = data["files"]
        self.files = self.original.copy()
        self.changes = {}
        self.spans = {}
        self.searches = set()
        self.size = rules.get("read_size", 12000)
        # Jobs queued with paged_reads must reconstruct their original model messages.
        self.legacy = "paged_reads" in rules or "aiStrength" not in rules
        self.paged = rules.get("paged_reads", not self.legacy)
        self.strength = rules.get("aiStrength")
        self.read_only = (data.get("analysis_only") or self.strength == "low"
                          or rules.get("aiMode") == "仅分析建议")
        self.run_test = run_test
        self.test_result = None
        self.test_notice = ""
        self.tools = {"read": self.read}
        if not self.legacy and self.strength != "low":
            self.tools["search"] = self.search
        if not self.read_only:
            self.tools["edit"] = self.edit
            if self.strength != "medium":
                self.tools["write"] = self.write
            if rules.get("aiContext") != "当前文件" and run_test is not None:
                self.tools["test"] = self.test

    def path(self, answer):
        path = answer.get("file")
        if not isinstance(path, str) or path not in self.files:
            raise ServiceFault("模型请求了超出本次授权范围的操作。")
        return path

    def search(self, answer):
        needle = answer.get("find")
        if not isinstance(needle, str) or not needle.strip() or len(needle) > 200:
            raise InvalidArguments("请提供 1–200 个字符的搜索原文。")
        if needle in self.searches:
            return Observation("已搜索过该原文，请根据结果定位文件。", "跳过搜索", needle, False)
        self.searches.add(needle)
        hits = []
        for path, text in self.files.items():
            offset = text.find(needle)
            if offset >= 0:
                hits.append({"file": path, "line": text.count("\n", 0, offset) + 1, "offset": offset})
        return Observation(hits, "搜索项目", f"{needle} · {len(hits)} 个文件", bool(hits))

    def read(self, answer):
        path = self.path(answer)
        content = self.files[path]
        start, needle = (answer.get("offset", 0), answer.get("find", "")) if self.paged else (0, "")
        if type(start) is not int or not 0 <= start <= len(content) or not isinstance(needle, str) or len(needle) > 200:
            raise InvalidArguments("读取位置或定位文字无效。")
        if needle and (start := content.find(needle, start)) < 0:
            raise InvalidArguments("未找到指定文字，请换用其他定位词或根据已有信息回答。")
        if start == len(content):
            raise InvalidArguments("已到文件末尾，请根据已读内容继续。")
        end = min(len(content), start + self.size)
        spans = self.spans.setdefault(path, [])
        for left, right in spans:
            if left <= start and end <= right:
                hint = f"如需下文，请设置 offset={right}，省略 find。" if right < len(content) else "已读至文件末尾。"
                message = f"该片段已在上文，请直接利用已有代码完成任务，勿重复读取。{hint}"
                return Observation(message, "跳过读取", message, False)
        left, right = start, end
        for a, b in spans[:]:
            if a <= right and b >= left:
                left, right = min(a, left), max(b, right)
                spans.remove((a, b))
        spans.append((left, right))
        text = content[start:end]
        value = {"text": text, "offset": start, "next_offset": end if end < len(content) else None} if self.paged else text
        first = content.count("\n", 0, start) + 1
        last = first + text.count("\n", 0, len(text) - 1)
        detail = f"{path}（第{first}–{last}行）" if len(text) < len(content) else path
        return Observation(value, "读取文件", detail)

    def edit(self, answer):
        path = self.path(answer)
        source = self.files[path]
        before, after = answer.get("before"), answer.get("after")
        if not isinstance(before, str) or not before or not isinstance(after, str):
            raise InvalidArguments("局部修改必须包含原文和替换文本。")
        if self.strength == "medium":
            reason = answer.get("reason")
            if not isinstance(reason, str) or not reason.strip() or before.strip() == source.strip():
                raise PolicyViolation("中档只允许必要的局部修改。请缩小替换范围，并在 reason 说明原因。")
        start = source.find(before)
        if start < 0 or source.find(before, start + 1) >= 0:
            return Observation("原文无法唯一定位，工作副本未更改。请读取当前文件再选择唯一片段。",
                               "建议需要修正", path, False)
        content = source[:start] + after + source[start + len(before):]
        return self.replace(path, content, max(65536, len(source.encode()) + 8192))

    def write(self, answer):
        return self.replace(self.path(answer), answer.get("content"), 65536)

    def replace(self, path, content, limit):
        if not isinstance(content, str) or len(content.encode()) > limit:
            raise InvalidArguments("模型返回的文件建议无效。")
        if content == self.files[path]:
            return Observation("内容没有变化，请勿重复修改。", "跳过修改", path, False)
        self.files[path] = content
        if content == self.original[path]:
            self.changes.pop(path, None)
        else:
            self.changes[path] = content
        self.spans.pop(path, None)
        self.searches.clear()
        self.test_result = None
        return Observation("已写入项目工作副本，等待用户确认保存。", "修改工作副本", path)

    def test(self, answer):
        if self.test_result is not None:
            return Observation("代码未变化，沿用上次结果：" + self.test_result, "跳过测试", "", False)
        try:
            result = self.run_test(self.files)
        except RunnerUnavailable as exc:
            self.test_notice = f"平台记录显示，最近一次请求的公开测试未执行。{exc}"
            del self.tools["test"]
            return Observation(self.test_notice + " 请根据已有代码继续回答，本次任务不再调用 test。",
                               "公开测试未执行", str(exc)[:300], False)
        timeout = " · 超过运行限时" if result["timed_out"] else ""
        message = f"退出码 {result['code']}{timeout}\n{result['output']}"
        self.test_result = message
        return Observation(message, "执行公开测试", f"退出码 {result['code']}")
