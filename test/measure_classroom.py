"""Measure simultaneous saves and hand-ins against a disposable local database."""
import argparse
import concurrent.futures
import http.client
import json
import logging
import statistics
import threading
import time
from collections import Counter
from datetime import datetime, timedelta, timezone

from werkzeug.serving import make_server

from backend.auth import COOKIE
from test.support import ApiTestCase


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--students", type=int, default=16)
    args = parser.parse_args()
    if args.students < 1:
        parser.error("students must be positive")
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    fixture = ApiTestCase()
    fixture.setUp()
    server = None
    try:
        room = fixture.request(fixture.teacher, "POST", "/classes", status=201, data={"name": "并发测量班"})
        users = []
        for index in range(args.students):
            client, uid = fixture.student(f"load_user_{index:04}")
            fixture.request(client, "POST", "/classes/join", data={"code": room["code"]})
            users.append((client.get_cookie(COOKIE).value, uid))
        now = datetime.now(timezone.utc)
        exam = fixture.request(fixture.teacher, "POST", "/exams", status=201, data={
            "title": "并发测量", "classId": room["id"], "problemIds": ["E1002"], "weights": [100],
            "start": (now - timedelta(minutes=1)).isoformat(), "end": (now + timedelta(minutes=30)).isoformat(),
        })
        exam_path = "/exams/" + exam["id"]
        fixture.request(fixture.teacher, "POST", exam_path + "/publish", data={})
        server = make_server("127.0.0.1", 0, fixture.app, threaded=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        start_save = threading.Barrier(args.students)
        start_handin = threading.Barrier(args.students)

        def perform(user):
            cookie, uid = user
            connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=30)
            headers = {"Cookie": f"{COOKIE}={cookie}", "X-CodeLab-User": uid, "Content-Type": "application/json"}

            def request(method, path, data):
                start = time.perf_counter()
                connection.request(method, "/api/v1" + path, json.dumps(data), headers)
                response = connection.getresponse()
                body = json.loads(response.read())
                return response.status, (time.perf_counter() - start) * 1000, body

            try:
                status, _, lease = request("POST", exam_path + "/sessions", {"client_id": "load"})
                if status != 200:
                    raise RuntimeError(f"session returned {status}")
                headers["X-Exam-Session"] = lease["data"]["session_id"]
                start_save.wait(timeout=30)
                save = request("PUT", f"/drafts/{uid}:{exam['id']}:E1002", {
                    "files": {"work.txt": "load test"}, "activeFile": "work.txt", "version": 0,
                })
                start_handin.wait(timeout=30)
                handin = request("POST", exam_path + "/answer-sheet", {})
                return save[:2], handin[:2]
            except Exception:
                start_save.abort()
                start_handin.abort()
                raise
            finally:
                connection.close()

        with concurrent.futures.ThreadPoolExecutor(max_workers=args.students) as pool:
            rows = list(pool.map(perform, users))
        for index, label in enumerate(("save", "handin")):
            values = [row[index] for row in rows]
            print(f"{label}: statuses={dict(Counter(status for status, _ in values))} "
                  f"median_ms={statistics.median(ms for _, ms in values):.0f} "
                  f"max_ms={max(ms for _, ms in values):.0f}")
    finally:
        if server is not None:
            server.shutdown()
            thread.join()
            server.server_close()
        fixture.doCleanups()


if __name__ == "__main__":
    main()
