import hashlib
import io
import json
import subprocess
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from backend import catalog, curriculum, evaluation, grading, model_client
from backend.core import db
from test.support import ApiTestCase


EVIDENCE = """## 独立诊断
检查子类属性时拿到了继承列表，第二个父类没有进入结果。
## 方案取舍
按方法解析顺序遍历直接声明，不按名称去重以保留独立参数。
## 验证证据
新增左右分支重名参数测试，修复前缺少右分支，修复后三个标记均出现。"""


class CurriculumTests(ApiTestCase):
    def test_new_exercises_are_published_and_keep_author_material_private(self):
        student, _ = self.student("new_exercise_student")
        admin = self.login_builtin("builtin-admin")
        with self.app.app_context():
            connection = db()
            catalog.init_db(connection)
            catalog.init_db(connection)
            for pid in ("E1037", "E1038", "E1039"):
                self.assertEqual(connection.execute(
                    "SELECT count(*) FROM problem_versions WHERE problem_id=?", (pid,)
                ).fetchone()[0], 1)
        for pid in ("E1037", "E1038", "E1039"):
            with self.subTest(problem=pid):
                problem = self.request(student, "GET", "/problems/" + pid)
                self.assertFalse(catalog.problems_with(problem))
                self.assertNotIn("private_tests", problem)
                self.assertNotIn("reference_files", problem)
                path = "/problem-versions/" + problem["problem_version_id"] + "/author-materials"
                self.request(student, "GET", path, status=403)
                materials = self.request(admin, "GET", path)
                self.assertIn("cases.json", materials["private_tests"])
                self.assertIn(problem["entryFile"], materials["reference_files"])

    def test_existing_catalog_and_student_export(self):
        student, _ = self.student("student_catalog")
        with self.app.app_context():
            connection = db()
            old = connection.execute("SELECT metadata FROM problem_versions WHERE problem_id='E1001'").fetchone()[0]
            connection.execute("UPDATE problem_versions SET status='已退役' WHERE problem_id='E1001'")
            for _ in range(2):
                catalog.init_db(connection)
            self.assertEqual(connection.execute("SELECT count(*) FROM problem_versions WHERE problem_id='E1013'").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT metadata FROM problem_versions WHERE problem_id='E1001'").fetchone()[0], old)
        for client in (student, self.login_builtin("builtin-admin")):
            listed = self.request(client, "GET", "/problems?manage=1&view=summary&page_size=100")
            self.assertEqual({p["id"] for p in listed["items"]}, {f"E{n}" for n in range(1001, 1040)})
            self.assertEqual(self.request(client, "GET", "/problems/E1001")["status"], "已发布")
        for pid in ("E1017", "E1036"):
            problem = self.request(student, "GET", "/problems/" + pid)
            self.assertEqual(problem["difficulty"], "困难")
            self.assertTrue(problem["requiresHumanReview"])
            path = "/problem-versions/" + problem["problem_version_id"]
            self.request(student, "GET", path + "/author-materials", status=403)
            self.assertNotIn("private_tests", problem)
            archive = student.get("/api/v1" + path + "/package")
            self.assertEqual(archive.status_code, 200)
            with zipfile.ZipFile(io.BytesIO(archive.data)) as z:
                self.assertEqual(set(z.namelist()), {"manifest.json", *("project/" + k for k in problem["files"])})
                metadata = json.loads(z.read("manifest.json"))["project"]
                self.assertEqual(metadata["benchmark"], problem["benchmark"])
                self.assertTrue(metadata["requiresHumanReview"])

    def test_readme_refresh_preserves_edited_files_exam_drafts_and_history(self):
        student, user_id = self.student("readme_student")
        pid = "E1013"
        old, edited = "original handout", "student notes"
        practice = f"practice-{pid}"
        original = self.request(student, "GET", "/problems/" + pid)["files"]["README.md"]
        checks = {pid: hashlib.sha256(old.encode()).hexdigest()}
        with (self.app.app_context(), patch.dict(curriculum._PREVIOUS_READMES, checks, clear=True),
              patch.object(curriculum, "ROOT", curriculum.PRACTICE / "curriculum")):
            conn = db()
            conn.execute("""UPDATE problem_versions SET metadata=json_set(metadata, '$.files."README.md"', ?)
                WHERE problem_id=?""", (old, pid))
            for user, scope, readme in [(user_id, practice, old), ("editor", practice, edited), (user_id, "exam", old)]:
                data = {"files": {"README.md": readme, "answer.py": "my code"}, "version": 1}
                conn.execute("INSERT INTO drafts VALUES(?,?,?,?,?)", (user, scope, pid, 1, json.dumps(data)))

            curriculum.refresh_readmes(conn)
            curriculum.refresh_readmes(conn)
            rows = conn.execute("SELECT user_id,scope,version,data FROM drafts ORDER BY version").fetchall()
            self.assertEqual(len(rows), 4)
            self.assertCountEqual([(r[0], r[1], json.loads(r[3])["files"]["README.md"]) for r in rows if r[2] == 1],
                             [(user_id, practice, old), ("editor", practice, edited), (user_id, "exam", old)])
            self.assertEqual(tuple(rows[-1][:3]), (user_id, practice, 2))
            self.assertEqual(json.loads(rows[-1][3])["files"], {"README.md": original, "answer.py": "my code"})
            conn.commit()
        self.assertEqual(self.request(student, "GET", "/problems/" + pid)["files"]["README.md"], original)

    def test_known_course_fixtures_are_red_and_reference_passes_public_and_private(self):
        # Execute only the repository-owned classroom fixtures. Candidate files always use the sandbox.
        script = """import importlib, json, sys
for case in json.load(sys.stdin):
    fn = getattr(importlib.import_module(case['module']), case['function'])
    actual = fn(*case['args'])
    assert actual == case['expected'], (case, actual)
"""
        for project, private, reference in curriculum.projects(curriculum.PRACTICE / "curriculum"):
            with self.subTest(project=project["id"]), TemporaryDirectory() as temp:
                def write(contents):
                    for name, content in contents.items():
                        target = Path(temp, name)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_text(content, encoding="utf-8")
                write(project["files"])
                command = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]
                baseline = subprocess.run(command, cwd=temp, capture_output=True, text=True, timeout=10)
                self.assertNotEqual(baseline.returncode, 0)
                self.assertIn("... ok", baseline.stderr)
                self.assertIn("... FAIL", baseline.stderr)
                write(reference)
                repaired = subprocess.run(command, cwd=temp, capture_output=True, text=True, timeout=10)
                self.assertEqual(repaired.returncode, 0, repaired.stderr)
                grading.parse_private_tests(private)
                probes = subprocess.run([sys.executable, "-c", script], cwd=temp, input=private["cases.json"],
                                        capture_output=True, text=True, timeout=10)
                self.assertEqual(probes.returncode, 0, probes.stderr)

    def test_new_exercises_preserve_passing_cases_and_repair_failing_cases(self):
        script = """import importlib, json, sys
out = []
for case in json.load(sys.stdin):
    try:
        fn = getattr(importlib.import_module(case['module']), case['function'])
        out.append(fn(*case.get('args', []), **case.get('kwargs', {})) == case['expected'])
    except Exception:
        out.append(False)
print(json.dumps(out))
"""
        exercises = {p["id"]: (p, private, reference)
                     for p, private, reference in curriculum.projects(curriculum.PRACTICE / "curriculum")}
        for pid in ("E1037", "E1038", "E1039"):
            with self.subTest(problem=pid), TemporaryDirectory() as temp:
                problem, private, reference = exercises[pid]
                cases = json.loads(private["cases.json"])
                grading.parse_private_tests(private)

                def write(files):
                    for name, content in files.items():
                        path = Path(temp, name)
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_text(content, encoding="utf-8")

                def run():
                    result = subprocess.run([sys.executable, "-B", "-c", script], cwd=temp,
                                            input=json.dumps(cases), capture_output=True, text=True, timeout=10)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    return json.loads(result.stdout)

                write(problem["files"])
                initial = run()
                self.assertTrue(all(not result for case, result in zip(cases, initial) if case["dimension"] == "D1"))
                self.assertTrue(all(result for case, result in zip(cases, initial) if case["dimension"] == "D2"))
                write(reference)
                self.assertTrue(all(run()))

    def test_evidence_is_frozen_and_formal_grade_needs_teacher(self):
        student, sid = self.student("student_review")
        problem = self.request(student, "GET", "/problems/E1013")
        files = {**problem["files"], "result.txt": "run complete"}
        body = {"problem_version_id": "E1013", "files": files}
        headers = {"Idempotency-Key": "swe-empty"}
        self.request(student, "POST", "/submissions", headers=headers, data=body, status=422)
        self.request(student, "POST", "/submissions", headers=headers, data={**body, "explanation": EVIDENCE}, status=202)
        room = self.request(self.teacher, "POST", "/classes", data={"name":"继承规则"}, status=201)
        self.request(student, "POST", "/classes/join", data={"code": room["code"]})
        now = datetime.now(timezone.utc)
        exam = self.request(self.teacher, "POST", "/exams", status=201, data={
            "title": "插件研判", "classId": room["id"], "start": (now-timedelta(minutes=1)).isoformat(),
            "end": (now+timedelta(hours=1)).isoformat(), "problemIds": ["E1013"], "weights":[100]})
        path = "/exams/"+exam["id"]
        self.request(self.teacher, "POST", path+"/publish", data={})
        lease = self.request(student, "POST", path+"/sessions", data={"client_id":"swe-editor"})
        headers = {"X-Exam-Session":lease["session_id"]}
        draft = f"/drafts/{sid}:{exam['id']}:E1013"
        edited = self.request(student, "PUT", draft, headers=headers, data={
            "version":0, "activeFile":"result.txt", "files": files, "explanation":"测试通过"})
        self.request(student, "POST", path+"/answer-sheet", headers=headers, status=422)
        self.request(student, "PUT", draft, headers=headers, data={
            "version":edited["version"], "activeFile":"result.txt", "files":files, "explanation":EVIDENCE})
        sheet = self.request(student, "POST", path+"/answer-sheet", headers=headers, status=201)
        submission = sheet["submissions"]["E1013"]
        with self.app.app_context():
            job = db().execute("SELECT id FROM evaluation_jobs WHERE submission_id=?", (submission,)).fetchone()[0]
            objective = [{"id":"D1","score":100,"weight":35,"evidence":[]},
                         {"id":"D2","score":100,"weight":15,"evidence":[]}]
            subjective = [{"id":f"D{i+3}", "score":88, "weight":w, "evidence":[]} for i,w in enumerate(problem["weights"][2:])]
            with patch.object(evaluation, "objective_scores", return_value=objective), \
                    patch.object(model_client, "configured", return_value=True), \
                    patch.object(model_client, "model_name", return_value="grader"), \
                    patch.object(grading, "review_project", return_value=subjective):
                self.assertTrue(evaluation.work_once(job))
        record = self.request(self.teacher, "GET", "/submissions/"+submission)
        self.assertEqual(record["status"], "PENDING_REVIEW")
        self.assertEqual(record["explanation"], EVIDENCE)
        accepted = self.request(self.teacher, "POST", "/submissions/"+submission+"/adjustments", data={
            "grade_version":record["version"], "dimensions":[100,100,90,90,90,90], "reason":"复查类图与回归测试"})
        self.assertEqual(accepted["status"], "COMPLETED")
