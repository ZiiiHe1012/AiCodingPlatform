import io
import json
from unittest import TestCase
from zipfile import ZipFile

from backend.packages import InvalidPackage, inspect_package, read_archive
from test.support import ApiTestCase


def archive_bytes(entries):
    buffer = io.BytesIO()
    with ZipFile(buffer, "w") as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def course_package():
    manifest = {
        "schema_version": 1, "title": "翻倍函数", "task_type": "bugfix",
        "language": "Python 3.12", "tags": ["算术"], "source": "课堂练习",
        "limits": {"time_seconds": 3, "memory_mb": 256},
        "rubric": {"weights": [35, 15, 10, 15, 10, 15]},
    }
    cases = [
        {"dimension": dim, "module": "calc", "function": "double", "args": [n], "expected": 2 * n}
        for dim, n in (("D1", 7043), ("D2", -31))
    ]
    return {
        "manifest.json": json.dumps(manifest),
        "statement.md": "返回输入值的两倍。",
        "starter/calc.py": "def double(n): return n",
        "tests/public/test_calc.py": "from calc import double\nassert double(2) == 4",
        "tests/hidden/cases.json": json.dumps(cases),
        "reference/calc.py": "def double(n): return n * 2",
    }


class PackageValidationTests(TestCase):
    def test_course_layout_maps_public_and_author_files_separately(self):
        entries = course_package()
        checked, issues = inspect_package(archive_bytes(entries))
        self.assertEqual(issues, [])
        project = checked["project"]
        self.assertEqual(project["type"], "缺陷修复")
        self.assertEqual(project["entryFile"], "calc.py")
        self.assertEqual(project["weights"], [35, 15, 10, 15, 10, 15])
        self.assertEqual(project["evaluation"], {"timeout": 3, "memory": 256, "network": "禁用"})
        self.assertEqual(project["files"], {
            "calc.py": entries["starter/calc.py"],
            "tests/test_calc.py": entries["tests/public/test_calc.py"],
        })
        self.assertEqual(checked["private"], {"cases.json": entries["tests/hidden/cases.json"]})
        self.assertEqual(checked["reference"], {"calc.py": entries["reference/calc.py"]})

    def test_manifest_errors_identify_the_field(self):
        entries = course_package()
        valid = json.loads(entries["manifest.json"])
        for field, value in (("schema_version", True), ("schema_version", 3), ("language", "js"),
                             ("task_type", []), ("limits", 10), ("rubric", {})):
            with self.subTest(field=field, value=value):
                entries["manifest.json"] = json.dumps({**valid, field: value})
                with self.assertRaises(InvalidPackage) as caught:
                    inspect_package(archive_bytes(entries))
                item = caught.exception.item
                self.assertEqual((item["file"], item["field"]), ("manifest.json", field))

    def test_course_requires_public_tests_hidden_cases_and_reference(self):
        for missing in ("statement.md", "starter/calc.py", "tests/public/test_calc.py",
                        "tests/hidden/cases.json", "reference/calc.py"):
            with self.subTest(missing=missing):
                entries = course_package()
                del entries[missing]
                with self.assertRaises(InvalidPackage):
                    inspect_package(archive_bytes(entries))

    def test_starter_cannot_replace_public_test(self):
        entries = course_package()
        entries["starter/tests/test_calc.py"] = "assert True"
        with self.assertRaises(InvalidPackage) as caught:
            inspect_package(archive_bytes(entries))
        self.assertEqual(caught.exception.item["file"], "starter/")

    def test_archive_rejects_ambiguous_names_installers_and_non_text(self):
        for path, content in (("MAIN.py", "pass"), ("../other.py", ""), ("cache/__pycache__/x.py", ""),
                              ("src/setup.py", ""), ("data.bin", ""), ("broken.txt", b"\xff")):
            with self.subTest(path=path):
                with self.assertRaises(InvalidPackage) as caught:
                    read_archive(archive_bytes({"main.py": "", path: content}))
                self.assertEqual(caught.exception.item["file"], path)

    def test_precheck_reports_all_invalid_fields_together(self):
        entries = course_package()
        manifest = json.loads(entries["manifest.json"])
        manifest.update(duration=14, limits={"timeout": 121}, rubric=[20] * 6,
                        acceptance=[{"id": "A", "scenario": "输入", "expected": "输出"}] * 2)
        entries["manifest.json"] = json.dumps(manifest)
        checked, issues = inspect_package(archive_bytes(entries))
        self.assertIsNone(checked)
        self.assertCountEqual([i["field"] for i in issues], ["duration", "evaluation", "weights", "acceptance"])
        self.assertTrue(all(i["severity"] == "error" for i in issues))


class PackageImportTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.room = self.request(self.teacher, "POST", "/classes", data={"name": "工程课"}, status=201)
        bank = self.request(self.teacher, "POST", "/banks", status=201, data={
            "name": "随堂题", "visibility": "class", "class_id": self.room["id"],
        })
        self.imports = f"/banks/{bank['id']}/imports"

    def post(self, path, data=None, status=200):
        return self.request(self.teacher, "POST", path, data=data or {}, status=status)

    def upload(self, entries):
        payload = archive_bytes(entries)
        ticket = self.post(self.imports + "/upload-url", {"name": "task.zip", "size": len(payload)}, 201)
        response = self.teacher.put(ticket["upload_url"], data=payload)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertEqual(response.get_json()["data"]["object_id"], ticket["object_id"])
        return ticket

    def import_course(self):
        ticket = self.upload(course_package())
        report = self.post(self.imports + "/validate", {"object_id": ticket["object_id"]})
        self.assertTrue(report["valid"], report["items"])
        self.assertEqual(report["titles"], ["翻倍函数"])
        return self.post(self.imports, {"validation_id": report["validation_id"]}, 201)["problem_id"]

    def publish(self, ref):
        path = "/problem-versions/" + ref
        report = self.post(path + "/precheck")
        self.assertTrue(report["valid"], report["items"])
        self.assertEqual(self.post(path + "/publish")["status"], "已发布")

    def test_retries_keep_one_upload_one_report_and_one_project(self):
        ticket = self.upload(course_package())
        key = {"object_id": ticket["object_id"]}
        self.assertEqual(self.teacher.put(ticket["upload_url"], data=b"other").status_code, 409)
        report = self.post(self.imports + "/validate", key)
        self.assertTrue(report["valid"], report["items"])
        self.assertEqual(self.post(self.imports + "/validate", key), report)
        self.assertEqual(self.teacher.put(ticket["upload_url"], data=b"other").status_code, 409)
        confirmation = {"validation_id": report["validation_id"]}
        other = self.post("/banks", {"name": "另一个题库"}, 201)
        other_imports = f"/banks/{other['id']}/imports"
        self.post(other_imports + "/validate", key, 404)
        self.post(other_imports, confirmation, 404)
        created = self.post(self.imports, confirmation, 201)
        self.assertEqual(self.post(self.imports, confirmation), created)
        result = self.request(self.teacher, "GET", "/problems?manage=1&q=翻倍函数")
        self.assertEqual([item["id"] for item in result["items"]], [created["problem_id"]])

    def test_upload_rejects_bad_metadata_and_requires_content_before_validation(self):
        for name, size, status in (("task.txt", 1, 400), ("task.zip", True, 400),
                                   ("task.zip", 0, 400), ("task.zip", 20 * 1024**2 + 1, 413)):
            with self.subTest(name=name, size=size):
                self.post(self.imports + "/upload-url", {"name": name, "size": size}, status)
        ticket = self.post(self.imports + "/upload-url", {"name": "task.zip", "size": 7}, 201)
        self.assertEqual(self.teacher.put(ticket["upload_url"], data=b"").status_code, 400)
        key = {"object_id": ticket["object_id"]}
        self.post(self.imports + "/validate", key, 409)
        self.assertEqual(self.teacher.put(ticket["upload_url"], data=b"not zip").status_code, 200)
        report = self.post(self.imports + "/validate", key)
        self.assertFalse(report["valid"])
        self.assertEqual(report["items"][0]["severity"], "error")
        self.post(self.imports, {"validation_id": report["validation_id"]}, 409)

    def test_invalid_hidden_cases_cannot_be_confirmed(self):
        entries = course_package()
        cases = json.loads(entries["tests/hidden/cases.json"])
        cases[1]["dimension"] = "D1"
        entries["tests/hidden/cases.json"] = json.dumps(cases)
        ticket = self.upload(entries)
        report = self.post(self.imports + "/validate", {"object_id": ticket["object_id"]})
        self.assertFalse(report["valid"])
        self.assertEqual(report["titles"], [])
        self.assertEqual(report["items"][0]["file"], "tests/hidden/cases.json")
        self.assertIn("D2", report["items"][0]["message"])
        self.post(self.imports, {"validation_id": report["validation_id"]}, 409)

    def test_class_download_omits_author_materials_and_author_export_round_trips(self):
        student, _ = self.student("course_reader")
        self.request(student, "POST", "/classes/join", data={"code": self.room["code"]})
        project = self.import_course()
        ref = project + "@v1.0"
        path = "/problem-versions/" + ref
        self.request(student, "GET", path + "/package", status=404)
        self.post(path + "/publish", status=409)
        self.publish(ref)
        self.request(student, "GET", path + "/author-materials", status=404)
        self.request(student, "GET", path + "/package?author=1", status=404)
        self.request(student, "POST", self.imports + "/upload-url", status=404, data={"name": "t.zip", "size": 1})

        url = "/api/v1" + path + "/package"
        public = student.get(url)
        self.assertEqual(public.status_code, 200)
        self.assertTrue(public.cache_control.no_store)
        contents = read_archive(public.data)
        self.assertEqual(set(contents), {"manifest.json", "project/calc.py", "project/tests/test_calc.py"})
        self.assertNotIn("7043", contents["manifest.json"])
        self.assertNotIn("return n * 2", contents["manifest.json"])
        preview, warnings = inspect_package(public.data)
        self.assertEqual((preview["private"], preview["reference"]), ({}, {}))
        self.assertEqual([(i["severity"], i["file"]) for i in warnings], [("warning", "tests/hidden/cases.json")])

        author = self.teacher.get(url + "?author=1")
        self.assertEqual(author.status_code, 200)
        restored, issues = inspect_package(author.data)
        self.assertEqual(issues, [])
        original, _ = inspect_package(archive_bytes(course_package()))
        self.assertEqual(restored, original)

    def test_new_draft_inherits_materials_and_replaces_only_after_precheck(self):
        project = self.import_course()
        self.publish(project + "@v1.0")
        detail = "/problems/" + project
        versions = detail + "/versions"
        prefix = "/problem-versions/" + project
        original = self.request(self.teacher, "GET", prefix + "@v1.0/author-materials")
        self.assertIn("cases.json", original["private_tests"])
        edit = {"version": "v1.0", "title": "第二版"}
        draft = self.post(versions, edit, 201)
        self.assertEqual((draft["version"], draft["status"]), ("v2.0", "草稿"))
        self.post(versions, edit, 409)
        self.assertEqual(self.request(self.teacher, "GET", prefix + "@v2.0/author-materials"), original)
        self.assertEqual(self.request(self.teacher, "GET", detail)["version"], "v1.0")
        self.publish(project + "@v2.0")
        self.assertEqual(self.request(self.teacher, "GET", detail)["title"], "第二版")
        self.request(self.teacher, "GET", detail + "?version=v1.0", status=404)
        self.post(prefix + "@v2.0/unpublish", {"reason": " "}, 400)
        self.post(prefix + "@v2.0/unpublish", {"reason": "课程结束"})
        self.request(self.teacher, "GET", detail, status=404)
        self.assertEqual(self.request(self.teacher, "GET", prefix + "@v1.0/author-materials"), original)
