"""Deployment checks. Never import the app or migrate the classroom as a side effect."""
import http.client
import json
import os
import socket
import sqlite3
import sys
from pathlib import Path

database = Path(os.environ["CODELAB_DATABASE"])
port = int(os.environ.get("CODELAB_WEB_PORT", "4173"))
action = sys.argv[1]

if action == "health":
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    conn.request("GET", "/api/v1/health")
    response = conn.getresponse()
    if response.status != 200 or json.load(response)["data"]["status"] != "ok":
        sys.exit("Web 服务未就绪")
elif action in ("start", "verify-import"):
    if not database.is_file() or not database.stat().st_size:
        sys.exit("数据卷为空，请先初始化或导入已有数据库。")
    if action == "start":
        # Do not mistake a host service on the same port for our own health check.
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(("127.0.0.1", port))
    else:
        with sqlite3.connect(database.as_uri() + "?mode=rw", uri=True) as db:
            db.execute("SELECT 1 FROM users LIMIT 1")
            if db.execute("PRAGMA quick_check").fetchall() != [("ok",)] or db.execute("PRAGMA foreign_key_check").fetchone():
                sys.exit("导入的数据库未通过完整性校验")
else:
    sys.exit("未知检查项")
