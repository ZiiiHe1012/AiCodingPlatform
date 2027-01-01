"""Server-side material for the SWE-bench course projects."""
import hashlib
import json
import re
import shlex
from pathlib import Path

ROOT = Path(__file__).with_suffix("")
PRACTICE = ROOT.parent / "practice"
UPSTREAM_IDS = frozenset(json.loads((ROOT.parent / "runner/upstream/registry.json").read_text(encoding="utf-8")))


def full_check_command(problem_id):
    if problem_id not in UPSTREAM_IDS:
        return None
    manifest = ROOT / problem_id / "manifest.json"
    return shlex.split(json.loads(manifest.read_text(encoding="utf-8"))["commands"]["test"])


def _file_tree(root):
    return {path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
            for path in sorted(root.rglob("*")) if path.is_file() and path.suffix in {".py", ".txt", ".md"}}


def builtin_projects(installed=()):
    for project in json.loads((PRACTICE / "catalog_seed.json").read_text(encoding="utf-8")):
        yield project, {}, {}
    yield from projects(PRACTICE / "curriculum", installed)
    yield from projects(ROOT, installed)


def projects(root=ROOT, installed=()):
    for manifest in sorted(root.glob("E*/manifest.json")):
        folder = manifest.parent
        info = json.loads(manifest.read_text(encoding="utf-8"))
        if (folder.name, info.get("version", "v1.0")) in installed:
            yield {"id": folder.name, "version": info.get("version", "v1.0")}, {}, {}
            continue
        project = dict(id=folder.name, version="v1.0", status="已发布", type="缺陷修复", difficulty="困难",
                       stack="Python 3.12 / pytest", requiresHumanReview=True,
                       files=_file_tree(folder / "project"), solved=False, attempts=0, passRate=0,
                       commands={"setup": "", "test": "python -m unittest discover -s tests -v", "start": ""},
                       weights=[35, 15, 10, 15, 10, 15],
                       evaluation={"timeout": 15, "memory": 256, "network": "禁用"},
                       constraints=["保留公开 API 与原有测试，仅使用 Python 标准库。",
                                    "请在验证说明中按独立诊断、方案取舍和验证证据三项写下自己的判断。"],
                       deliverables=["修复后的项目及自行新增的区分性回归测试", "独立诊断、方案取舍及修复前后的测试证据"])
        project.update(info)
        if project["id"] in UPSTREAM_IDS:
            project["verifiedTests"] = True
        private = {"cases.json": (folder / "cases.json").read_text(encoding="utf-8")}
        yield project, private, _file_tree(folder / "reference")


# Match only the original distributed README, never a teacher's or student's edits.
_PREVIOUS_READMES = {
    "E1015": "52aa6daa2b9f5ebeb39938d6b29ac6b0f8ee7b82bc3641e183d0844bdda3ac3f",
    "E1016": "3d8c5ef731523d3d6ed65aec57ff74565c26628c3771f4a91fbd74b54390a3c2",
}


def refresh_readmes(conn):
    from .core import now
    for pid, previous_hash in _PREVIOUS_READMES.items():
        row = conn.execute("""SELECT json_extract(metadata, '$.files."README.md"')
            FROM problem_versions JOIN projects ON projects.id=problem_versions.problem_id
            WHERE problem_id=? AND version='v1.0' AND projects.bank_id='builtin'""", (pid,)).fetchone()
        if not row or not isinstance(row[0], str) or hashlib.sha256(row[0].encode()).hexdigest() != previous_hash:
            continue
        old = row[0]
        new = (ROOT / pid / "project" / "README.md").read_text(encoding="utf-8")
        conn.execute("""UPDATE problem_versions SET metadata=json_set(metadata, '$.files."README.md"', ?)
            WHERE problem_id=? AND version='v1.0'""", (new, pid))
        # Keep an untouched history entry and every other file in the current practice draft.
        conn.execute("""INSERT INTO drafts(user_id,scope,problem_id,version,data)
            SELECT user_id,scope,problem_id,version+1,
                   json_set(data, '$.files."README.md"', ?, '$.version', version+1, '$.updatedAt', ?)
            FROM drafts d WHERE scope=? AND problem_id=? AND json_extract(data, '$.files."README.md"')=?
              AND NOT EXISTS(SELECT 1 FROM drafts newer WHERE newer.user_id=d.user_id AND newer.scope=d.scope
                             AND newer.problem_id=d.problem_id AND newer.version>d.version)""",
                     (new, now(), "practice-" + pid, pid, old))


EVIDENCE_FIELDS = ("独立诊断", "方案取舍", "验证证据")
EVIDENCE_HEADING = re.compile(r"^## (独立诊断|方案取舍|验证证据)[ \t]*$", re.M)


def missing_evidence(explanation):
    """Only completeness is machine-checkable. The reviewer judges the evidence itself."""
    sections = EVIDENCE_HEADING.split(explanation)
    answers = dict(zip(sections[1::2], sections[2::2]))
    return [label for label in EVIDENCE_FIELDS if len(re.sub(r"\s+", "", answers.get(label, ""))) < 12]
