"""Read-only preflight for an existing classroom, without loading Flask."""
import argparse
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

parser = argparse.ArgumentParser(description="切换前检查考试、写入会话和后台任务")
parser.add_argument("database", type=Path)
parser.add_argument("--minutes", type=int, default=10, help="同时检查此后几分钟即将开始的考试")
args = parser.parse_args()
if args.minutes < 0:
    parser.error("minutes must be non-negative")

now = datetime.now(timezone.utc)
soon = now + timedelta(minutes=args.minutes)
db = sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
db.execute("BEGIN")
checks = {
    "进行中或即将开始的考试": ("""
        SELECT count(*) FROM exams WHERE state='published'
        AND (julianday(start) IS NULL OR julianday(end) IS NULL
             OR (julianday(start)<=julianday(?) AND julianday(end)>julianday(?)))
        """, (soon.isoformat(), now.isoformat())),
    "有效答题租约": ("SELECT count(*) FROM leases WHERE until>?", (now.timestamp(),)),
    "待执行或执行中的任务": ("""
        SELECT count(*) FROM evaluation_jobs WHERE state IN
        ('queued','running','grade_v2_queued','grade_v2_running','local_queued','local_running')
        """, ()),
    "未完成的本机运行任务": ("SELECT count(*) FROM local_tasks WHERE result IS NULL AND expires>?",
                      (now.timestamp(),)),
}
busy = False
for label, (sql, params) in checks.items():
    count = db.execute(sql, params).fetchone()[0]
    print(label, count)
    busy = busy or bool(count)
db.close()
if busy:
    sys.exit("仍有活动，暂缓切换。")
