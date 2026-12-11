import hashlib
import json
from unittest.mock import patch

from backend import curriculum
from backend.core import db
from test.support import ApiTestCase


class CurriculumTests(ApiTestCase):
    def test_readme_refresh_preserves_edited_files_exam_drafts_and_history(self):
        student, user_id = self.student("readme_student")
        pid = "E1013"
        old, edited = "original handout", "student notes"
        practice = f"practice-{pid}"
        original = self.request(student, "GET", "/problems/" + pid)["files"]["README.md"]
        checks = {pid: hashlib.sha256(old.encode()).hexdigest()}
        with self.app.app_context(), patch.dict(curriculum._PREVIOUS_READMES, checks, clear=True):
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
