import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from backend import evaluation, local_runner, student_runner
from backend.core import db
from test.support import ApiTestCase


class LocalRunnerTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.alice, self.user = self.student("device_alice")
        self.device, self.headers = self.pair_runner(self.alice)
        self.run = {"async": True, "problem_version_id": "E1001", "files": {"notes.txt": "Alice's answer"}}

    def test_credential_and_results_are_scoped_to_one_device_and_one_public_task(self):
        bob, _ = self.student("device_bobby")
        other, headers = self.pair_runner(bob)
        job = self.request(self.alice, "POST", "/runs", data=self.run, status=202)
        self.assertIsNone(self.request(other, "POST", "/local-runner/poll", headers=headers, data={})["task"])
        task = self.take_task(self.device, self.headers)
        self.assertEqual(set(task), {"id", "nonce", "project", "runtime", "instruction", "seconds", "memory"})
        self.assertEqual(task["project"], self.run["files"])
        feedback = {"id": task["id"], "nonce": task["nonce"], "output": "public", "code": 0, "timed_out": False}
        self.request(other, "POST", "/local-runner/result", headers=headers, data=feedback, status=409)
        self.request(self.device, "POST", "/local-runner/result", headers=self.headers,
                     data={**feedback, "scores": [100]}, status=422)
        self.request(self.device, "POST", "/local-runner/result", headers=self.headers, data=feedback)
        self.request(self.device, "POST", "/local-runner/result", headers=self.headers, data=feedback, status=409)
        self.assertEqual(self.request(self.alice, "GET", "/jobs/" + job["id"])["result"]["exit_code"], 0)
        self.request(self.device, "GET", "/users/me", headers=self.headers, status=401)
        submission = self.request(self.alice, "POST", "/submissions", data=self.run, status=202,
                                  headers={"Idempotency-Key": "device-immutable-submission"})
        with self.app.app_context():
            grade_id = db().execute("SELECT id FROM evaluation_jobs WHERE submission_id=?", (submission["id"],)).fetchone()[0]
        self.assertIsNone(self.request(self.device, "POST", "/local-runner/poll", headers=self.headers, data={})["task"])
        self.request(self.device, "POST", "/local-runner/result", headers=self.headers,
                     data={**feedback, "id": grade_id}, status=409)
        self.assertEqual(self.request(self.alice, "GET", "/submissions/" + submission["id"])["status"], "QUEUED")

    def test_pairing_is_single_use_device_rotation_and_cookie_separation(self):
        code = self.request(self.alice, "POST", "/local-runner/pair", data={})["code"]
        self.request(self.device, "POST", "/local-runner/connect", data={"code": code}, headers={"Origin": "https://elsewhere"}, status=403)
        self.request(self.alice, "POST", "/local-runner/connect", data={"code": code}, status=403)
        self.request(self.device, "POST", "/local-runner/connect", data={"code": code})
        self.request(self.device, "POST", "/local-runner/connect", data={"code": code}, status=401)
        self.request(self.device, "POST", "/local-runner/poll", headers=self.headers, data={}, status=401)
        expired = self.request(self.alice, "POST", "/local-runner/pair", data={})["code"]
        with self.app.app_context():
            db().execute("UPDATE runner_pairings SET expires=0")
            db().commit()
        self.request(self.device, "POST", "/local-runner/connect", data={"code": expired}, status=401)

    def test_classroom_and_loopback_connections_bypass_the_system_proxy(self):
        with patch.object(student_runner.request, "getproxies", side_effect=AssertionError("local proxy lookup")):
            for host in ("127.0.0.1", "localhost", "[::1]", "192.168.1.2"):
                student_runner.Client("http://" + host + ":4173")
        with patch.object(student_runner.request, "getproxies", return_value={"https": "http://proxy.invalid"}) as proxies:
            student_runner.Client("https://8.8.8.8")
            proxies.assert_called_once_with()

    def test_browser_logout_revokes_its_pairings_and_its_connected_device(self):
        code = self.request(self.alice, "POST", "/local-runner/pair", data={})["code"]
        self.request(self.alice, "POST", "/auth/logout", data={})
        self.request(self.device, "POST", "/local-runner/connect", data={"code": code}, status=401)
        self.request(self.device, "POST", "/local-runner/poll", headers=self.headers, data={}, status=401)

    def test_disconnected_device_and_cancelled_run_never_reach_host_docker(self):
        with patch("backend.sandbox.execute", side_effect=AssertionError("Unexpected host Docker call")):
            job = self.request(self.alice, "POST", "/runs", data=self.run, status=202)
            task = self.take_task(self.device, self.headers)
            self.request(self.alice, "POST", "/jobs/" + job["id"] + "/cancel", data={})
            busy = {"id": task["id"], "nonce": task["nonce"]}
            self.assertFalse(self.request(self.device, "POST", "/local-runner/poll", headers=self.headers,
                                          data={"busy": busy})["active"])
            job = self.request(self.alice, "POST", "/runs", data=self.run, status=202)
            with self.app.app_context():
                db().execute("UPDATE runner_devices SET seen=?", (time.time() - 100,))
                db().commit()
                local_runner.maintain()
                self.assertFalse(evaluation.work_once())
            self.assertEqual(self.request(self.alice, "GET", "/jobs/" + job["id"])["status"], "failed")
            self.request(self.alice, "POST", "/runs", data=self.run, status=503)
            self.request(self.alice, "POST", "/workspaces/practice-E1001/E1001/preview", data={"version": 0}, status=503)

    def test_preview_rejects_remote_resources_and_a_missing_local_image_is_reported(self):
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self.request, self.alice, "POST", "/workspaces/practice-E1001/E1001/preview",
                                 data={"version": 0}, status=422)
            task = self.take_task(self.device, self.headers)
            self.assertEqual(task["instruction"]["action"], "preview")
            self.request(self.device, "POST", "/local-runner/result", headers=self.headers, data={
                "id": task["id"], "nonce": task["nonce"], "code": 0, "timed_out": False,
                "output": '{"image":"https://example.invalid/screenshot.png"}',
            })
            future.result(timeout=3)
        self.request(self.device, "POST", "/local-runner/poll", headers=self.headers, data={"unavailable": "本机镜像拉取失败"})
        info = self.request(self.alice, "GET", "/workspaces/practice-E1001/E1001")
        self.assertEqual((info["runner_status"], info["runner_note"]), ("unavailable", "本机镜像拉取失败"))
        with self.assertRaises(ValueError):
            student_runner.server_origin("http://192.168.5.2:4173")
        self.assertEqual(student_runner.server_origin("http://192.168.5.2:4173", True), "http://192.168.5.2:4173")
