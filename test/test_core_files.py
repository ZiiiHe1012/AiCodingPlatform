from unittest import TestCase

from werkzeug.exceptions import RequestEntityTooLarge, UnprocessableEntity

from backend.core import files


class ProjectFileTests(TestCase):
    def test_file_count_and_path_length_limits_are_inclusive(self):
        project = {f"src/{n}.py": "" for n in range(99)}
        project["a" * 240] = "ok"
        self.assertEqual(files(project), project)
        for invalid in ([], {}, {**project, "extra": ""}, {1: ""}, {"main.py": None}):
            with self.subTest(count=len(invalid)), self.assertRaises(UnprocessableEntity):
                files(invalid)

    def test_rejects_invalid_or_nonportable_relative_paths(self):
        for path in ("", "a" * 241, "/root", "src//a", "./a", "src/../a", "src/", "src./a", "src /a",
                     "src\\a", "C:/a", "a\x00b", "src/CON.txt", "src/nul/data"):
            with self.subTest(path=path), self.assertRaises(UnprocessableEntity):
                files({path: ""})

    def test_rejects_casefolded_duplicates_and_file_directory_conflicts_in_either_order(self):
        for left, right in (("src/Code.py", "SRC/code.py"), ("Src", "src/lib/main.py")):
            for first, second in ((left, right), (right, left)):
                with self.subTest(first=first, second=second), self.assertRaises(UnprocessableEntity):
                    files({first: "", second: ""})
        siblings = {"src": "", "src2/main.py": ""}
        self.assertEqual(files(siblings), siblings)

    def test_size_limit_counts_utf8_bytes_across_all_files(self):
        project = {"a": "x" * (5 * 1024 * 1024 - 3), "b": "中"}
        self.assertEqual(files(project), project)
        with self.assertRaises(RequestEntityTooLarge):
            files({**project, "c": "!"})
