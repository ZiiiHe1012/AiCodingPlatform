import csv
from io import StringIO
from unittest.mock import patch

from backend import assessments, grading
from backend.core import db
from test.support import ApiTestCase


class ResultTests(ApiTestCase):

    def test_explanation_citations_require_exact_lines_and_nonempty_reasons(self):
        sources = {"D6": {None: {7: "运行两组边界测试"}}}
        mark = {"reason": "说明了验证方法", "line": 7, "quote": "边界测试", "score": 75}
        citation = grading._evidence("D6", "analysis", mark, sources)
        self.assertEqual(citation["source"], "explanation")
        for invalid in ({"line": True}, {"quote": "其他内容"}, {"reason": " "}, {"quote": ""}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                grading._evidence("D6", "analysis", {**mark, **invalid}, sources)
