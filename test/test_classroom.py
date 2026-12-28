import json
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from backend import evaluation
from backend.core import db
from test.support import ApiTestCase


class ClassroomTests(ApiTestCase):
    def test_countdown_starts_at_publication_even_for_old_drafts(self):
        student, _ = self.student("exam_learner")
        room = self.request(self.teacher, "POST", "/classes", data={"name": "课堂短测"}, status=201)
        self.request(student, "POST", "/classes/join", data={"code": room["code"]})
        spec = {"title": "随堂测验", "classId": room["id"], "problemIds": ["E1002"], "weights": [100]}
        for minutes in (0, True, 1.5, 1441):
            self.request(self.teacher, "POST", "/exams", data={**spec, "durationMinutes": minutes}, status=422)
        draft = self.request(self.teacher, "POST", "/exams", data={**spec, "durationMinutes": 5}, status=201)
        url = "/exams/" + draft["id"]
        later = datetime.now(timezone.utc) + timedelta(days=14)
        with patch("backend.exams.now", return_value=later.isoformat(timespec="milliseconds")):
            paper = self.request(self.teacher, "POST", url + "/publish", data={})
            self.assertEqual(paper["status"], "进行中")
            self.assertEqual(paper["start"], later.isoformat(timespec="milliseconds"))
            self.assertEqual(paper["end"], (later + timedelta(minutes=5)).isoformat(timespec="milliseconds"))
            self.assertEqual(self.request(student, "GET", url + "/clock")["deadline"], paper["end"])
            self.request(self.teacher, "POST", url + "/publish", data={}, status=409)
        scheduled = self.request(self.teacher, "POST", "/exams", data={**spec, "durationMinutes": 5}, status=201)
        fixed = self.request(self.teacher, "PATCH", "/exams/" + scheduled["id"], data={
            "durationMinutes": None, "start": later.isoformat(), "end": (later + timedelta(hours=1)).isoformat()})
        self.assertIsNone(fixed.get("durationMinutes"))
        self.assertEqual(fixed["start"], later.isoformat(timespec="milliseconds"))

    def test_learner_sees_effective_model_only_and_no_connection_details(self):
        student, _ = self.student("ai_learner")
        admin = self.login_builtin("builtin-admin")
        self.request(admin, "PUT", "/settings/ai", data={"url": "https://example.invalid/chat",
                     "name": "course-model", "key": "private", "daily_call_limit": 0})
        self.request(student, "GET", "/settings/ai", status=403)
        self.assertEqual(self.request(student, "GET", "/settings/ai/status"),
                         {"model": "course-model", "strength": "high", "available": False, "max_steps": None})
        usage = self.request(student, "GET", "/ai/usage?scope=practice-E1002")
        self.assertEqual((usage["model"], usage["available"]), ("course-model", False))
        self.assertTrue({"url", "key", "api_key", "daily_call_limit"}.isdisjoint(usage))
        self.request(admin, "PUT", "/settings/ai", data={"url": "https://example.invalid/chat",
                     "name": "course-model", "daily_call_limit": None})
        self.assertTrue(self.request(student, "GET", "/ai/usage?scope=practice-E1002")["available"])

    def test_pending_practice_limit_allows_a_retry_of_an_accepted_submission(self):
        student, _ = self.student("repeat_practice")
        work = {"problem_version_id": "E1002", "files": {"notes.txt": "draft"}}
        for index in range(5):
            last = self.request(student, "POST", "/submissions", data=work, status=202,
                                headers={"Idempotency-Key": str(index)})
        self.request(student, "POST", "/submissions", data=work, status=429, headers={"Idempotency-Key": "new"})
        duplicate = self.request(student, "POST", "/submissions", data=work, status=202,
                                 headers={"Idempotency-Key": "4"})
        self.assertEqual(last["id"], duplicate["id"])

    def test_invalid_json_values_are_rejected_without_breaking_autosave(self):
        student, user_id = self.student("save_invalid")
        path = f"/drafts/{user_id}:practice-E1002:E1002"
        work = {"version": 0, "activeFile": "work.py", "files": {"work.py": "pass"}}
        for invalid in [float("inf"), "\ud800"]:
            response = student.put("/api/v1" + path, data=json.dumps({**work, "explanation": invalid}),
                                   content_type="application/json")
            self.assertEqual(response.status_code, 400)
        self.assertEqual(self.request(student, "PUT", path, data=work)["version"], 1)
        item = self.request(student, "GET", "/problems?view=summary&q=E1002")["items"][0]
        self.assertTrue(item["draftAt"])

    def test_invite_only_signup_joins_once_and_honours_code_rotation(self):
        self.app.config["INVITE_ONLY"] = True
        room = self.request(self.teacher, "POST", "/classes", status=201, data={"name": "C7"})
        path = "/classes/" + room["id"]
        account = {"username": "learner1", "nickname": "小林", "password": "test-password"}
        self.assertTrue(self.request(self.client, "GET", "/auth/registration")["invite_required"])
        self.request(self.client, "POST", "/auth/register", data=account, status=422)
        new_code = self.request(self.teacher, "POST", path + "/invitation/reset", data={})["code"]
        self.request(self.client, "POST", "/auth/register", data={**account, "code": room["code"]}, status=422)
        member = self.request(self.client, "POST", "/auth/register", status=201,
                              data={**account, "code": new_code.lower(), "role": "admin"})
        self.assertEqual(member["role"], "student")
        joined, = self.request(self.client, "GET", "/classes")
        self.assertEqual((joined["id"], joined["memberCount"], joined["code"]), (room["id"], 1, ""))
        self.request(self.teacher, "PATCH", path, data={"archived": True})
        self.request(self.app.test_client(), "POST", "/auth/register", status=422,
                     data={**account, "code": new_code, "username": "learner2"})

    def test_disabling_model_drops_key_before_a_different_endpoint_is_saved(self):
        admin = self.login_builtin("builtin-admin")
        endpoint = "/settings/ai"
        self.request(admin, "PUT", endpoint, data={"url": "https://one.invalid/api", "name": "m", "key": "fixture"})
        self.request(admin, "PUT", endpoint, data={"url": "", "name": ""})
        saved = self.request(admin, "PUT", endpoint, data={"url": "https://two.invalid/api", "name": "m"})
        self.assertFalse(saved["key_configured"])

    def test_catalog_matches_detail_without_downloading_the_statement(self):
        student, _ = self.student("catalog_student")
        rows = self.request(student, "GET", "/problems?view=catalog&page_size=100")["items"]
        for pid in ("E1002", "E1036"):
            item = next(p for p in rows if p["id"] == pid)
            detail = self.request(student, "GET", "/problems/" + pid)
            for key in ("title", "type", "difficulty", "stack", "weights", "tags", "version"):
                self.assertEqual(item[key], detail[key])
            self.assertEqual(item.get("codeLines"), detail.get("codeLines"))
            self.assertFalse({"files", "requirements", "acceptance", "description"} & item.keys())

    def test_summary_omits_project_files_and_detail_can_still_download_them(self):
        student, _ = self.student("compact")
        items = self.request(student, "GET", "/problems?view=summary")["items"]
        self.assertNotIn("files", items[0])
        problem = self.request(student, "GET", "/problems/E1002")
        upload = {"problem_version_id": "E1002", "files": problem["files"], "explanation": "my notes"}
        receipt = self.request(student, "POST", "/submissions", data=upload, status=202,
                               headers={"Idempotency-Key": "summary-1"})
        item, = self.request(student, "GET", "/submissions?view=summary")
        for field in ("files", "aiHistory", "explanation"):
            self.assertNotIn(field, item)
        self.assertNotIn("files", item["problemSnapshot"])
        self.assertEqual(item["problemSnapshot"]["weights"], problem["weights"])
        self.assertEqual(self.request(student, "GET", "/submissions/" + item["id"]), receipt)

    def test_manual_grade_resolves_pending_job_and_rejects_stale_update(self):
        admin = self.login_builtin("builtin-admin")
        student, _ = self.student("my_student")
        receipt = self.request(student, "POST", "/submissions", status=202,
                               headers={"Idempotency-Key": "manual"},
                               data={"problem_version_id": "E1002", "files": {"work.py": "pass"}})
        with self.app.app_context(), patch.object(evaluation, "_grade", return_value=("review", {}, "待复核")):
            self.assertTrue(evaluation.work_once())
        url = "/submissions/" + receipt["id"] + "/adjustments"
        body = {"reason": "复核通过", "grade_version": 1, "dimensions": [80] * 6}
        self.request(admin, "POST", url, data=body)
        self.request(admin, "POST", url, data=body, status=409)
        monitor = self.request(admin, "GET", "/admin/tasks")
        self.assertEqual(monitor["counts"]["review"], 0)
        self.assertEqual(monitor["items"][0]["state"], "done")
        self.assertEqual(monitor["items"][0]["reason"], "")
        self.assertEqual(self.request(student, "GET", "/submissions/" + receipt["id"] + "/report")["score"], 80)
        with self.app.app_context():
            self.assertEqual(db().execute("SELECT count(*) FROM adjustments").fetchone()[0], 1)

    def test_no_usage_metadata_still_charges_a_request_and_preserves_context(self):
        student, _ = self.student("chat_user")
        admin = self.login_builtin("builtin-admin")
        self.request(admin, "PUT", "/settings/ai", data={"url": "https://one.invalid/api", "name": "m"})
        data = {"problem_version_id": "E1002", "files": {"answer.py": "pass"}, "active_file": "answer.py"}
        with patch("backend.model_client.chat", return_value=({"action": "finish", "text": "已定位重复回调"}, None)) as chat:
            for text in ["检查幂等性", "第二步怎么改"]:
                self.request(student, "POST", "/ai/messages", data={**data, "message": text})
        self.assertIn("已定位重复回调", chat.call_args.args[0][1]["content"])
        usage = self.request(student, "GET", "/ai/usage?scope=practice-E1002")
        self.assertEqual(usage["requests"], 2)
        self.assertGreater(usage["tokens"], 0)
        other, _ = self.student("other_chat")
        with patch("backend.model_client.chat", return_value=({"action": "finish", "text": "ok"}, 12)) as fresh:
            self.request(other, "POST", "/ai/messages", data={**data, "message": "检查文件"})
        self.assertNotIn("已定位重复回调", fresh.call_args.args[0][1]["content"])
