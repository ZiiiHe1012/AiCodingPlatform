import json
import stat
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipInfo

from backend.grading import parse_private_tests
from backend.packages import InvalidPackage, inspect_package, read_archive
from test.support import ApiTestCase
from test.test_packages import archive_bytes, course_package


class PackageBoundaryTests(TestCase):
    def test_archive_counts_directories_but_only_returns_regular_files(self):
        entries = {f"src/{n}/": "" for n in range(999)}
        entries["src/main.py"] = "pass"
        self.assertEqual(read_archive(archive_bytes(entries)), {"src/main.py": "pass"})
        with self.assertRaises(InvalidPackage):
            read_archive(archive_bytes({**entries, "empty/": ""}))
        link = ZipInfo("alias.py")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        with self.assertRaises(InvalidPackage) as caught:
            read_archive(archive_bytes({link: "src/main.py"}))
        self.assertEqual(caught.exception.item["file"], "alias.py")

    @patch("backend.packages.MAX_UNPACKED", 5)
    def test_unpacked_limit_uses_total_utf8_bytes(self):
        entries = {"a.txt": "中", "b.txt": "ab"}
        self.assertEqual(read_archive(archive_bytes(entries)), entries)
        with self.assertRaises(InvalidPackage):
            read_archive(archive_bytes({**entries, "c.txt": "x"}))

    def test_manifest_errors_are_attributed_to_the_correct_file_and_field(self):
        for manifest, field in (("{", ""), ('{"schema_version":1}', "title"),
                                ('{"schema_version":2,"project":[]}', "project"),
                                ('{"schema_version":2,"project":{"duration":true}}', "")):
            with self.subTest(manifest=manifest):
                with self.assertRaises(InvalidPackage) as caught:
                    inspect_package(archive_bytes({"manifest.json": manifest}))
                item = caught.exception.item
                self.assertEqual((item["file"], item["field"], item["severity"]), ("manifest.json", field, "error"))

    def test_hidden_cases_reject_invalid_shapes_and_out_of_range_counts(self):
        cases = json.loads(course_package()["tests/hidden/cases.json"])
        for mapping in ({}, {"cases.json": "{"}, {"cases.json": json.dumps(cases[:1])},
                        {"cases.json": json.dumps(cases * 12 + cases[:1])}):
            with self.subTest(size=len(str(mapping))), self.assertRaises(ValueError):
                parse_private_tests(mapping)
        self.assertEqual(len(parse_private_tests({"cases.json": json.dumps(cases * 12)})), 24)

    def test_hidden_case_validation_identifies_invalid_call_fields(self):
        first, second = json.loads(course_package()["tests/hidden/cases.json"])
        for key, invalid in (("dimension", "D3"), ("module", "calc..math"), ("function", "a.b"),
                             ("args", {}), ("kwargs", []), ("expected", None)):
            with self.subTest(key=key):
                case = {**second, key: invalid}
                if key == "expected":
                    del case[key]
                with self.assertRaises(ValueError):
                    parse_private_tests({"cases.json": json.dumps([first, case])})
        case = {"dimension": "D2", "module": "calc.math", "function": "reset", "expected": None}
        parsed = parse_private_tests({"cases.json": json.dumps([first, case])})
        self.assertEqual(parsed[1], ("D2", {"action": "call", "module": "calc.math", "function": "reset",
                                            "args": [], "kwargs": {}}, None))


class PackageAuthorTests(ApiTestCase):
    def test_rejected_upload_does_not_consume_the_ticket(self):
        bank = self.request(self.teacher, "POST", "/banks", data={"name": "课堂题包"}, status=201)
        path = f"/banks/{bank['id']}/imports"
        payload = archive_bytes(course_package())
        ticket = self.request(self.teacher, "POST", path + "/upload-url", status=201,
                              data={"name": "task.ZIP", "size": len(payload)})
        with patch("backend.packages.MAX_ZIP", len(payload)):
            too_large = self.teacher.put(ticket["upload_url"], data=payload + b"x")
            self.assertEqual(too_large.status_code, 413)
            self.assertEqual(self.teacher.put(ticket["upload_url"], data=payload).status_code, 200)
        report = self.request(self.teacher, "POST", path + "/validate", data={"object_id": ticket["object_id"]})
        self.assertTrue(report["valid"], report["items"])

    def test_invalid_author_files_do_not_replace_materials_or_advance_version(self):
        entries = course_package()
        materials = {"private_tests": {"cases.json": entries["tests/hidden/cases.json"]},
                     "reference_files": {"calc.py": entries["reference/calc.py"]}}
        draft = self.request(self.teacher, "POST", "/problems", status=201,
                             data={"title": "计算题", "author_materials": materials})
        self.assertNotIn("author_materials", draft)
        versions = "/problems/" + draft["id"] + "/versions"
        for invalid in ({"private_tests": {"cases.json": "[]"}},
                        {"reference_files": {"setup.py": "pass"}},
                        {"reference_files": {"out.bin": "data"}},
                        {"reference_files": {"src/.git/config.py": "pass"}}):
            with self.subTest(invalid=invalid):
                self.request(self.teacher, "POST", versions, status=422,
                             data={"author_materials": {**materials, **invalid}})
        empty = {"private_tests": {}, "reference_files": {}}
        updated = self.request(self.teacher, "POST", versions, status=201, data={"author_materials": empty})
        self.assertEqual(updated["version"], "v2.0")
        for version, expected in ((draft, materials), (updated, empty)):
            path = f"/problem-versions/{version['problem_version_id']}/author-materials"
            self.assertEqual(self.request(self.teacher, "GET", path), expected)
