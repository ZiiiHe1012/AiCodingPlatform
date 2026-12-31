"""Open API usage. Keep only append-only daily logs outside the business database."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock

import click
from flask import current_app, g, request
from flask.cli import with_appcontext

from .core import obj

_lock = Lock()


def _now():
    return datetime.now(timezone(timedelta(hours=8)))


def _directory():
    database = Path(current_app.config["DATABASE"])
    return database.parent / (database.name + ".api-logs")


def record(status):
    stamp = _now().isoformat(timespec="milliseconds")
    line = obj({"time": stamp, "key_id": g.api_key_id, "request_id": g.request_id,
                "method": request.method, "route": request.url_rule.rule, "status": status})
    try:
        folder = _directory()
        with _lock:
            folder.mkdir(mode=0o700, exist_ok=True)
            with (folder / (stamp[:10] + ".jsonl")).open("a", encoding="utf-8") as log:
                log.write(line + "\n")
    except OSError:
        current_app.logger.exception("开放 API 用量日志写入失败 request_id=%s", g.request_id)


@click.command("api-usage")
@click.option("--days", type=click.IntRange(1, 365), default=7, show_default=True)
@with_appcontext
def report(days):
    """按北京时间汇总保留的开放 API 日志，输出最近 DAYS 天的每日调用趋势。"""
    today = _now().date()
    dates = [(today - timedelta(days=i)).isoformat() for i in reversed(range(days))]

    def summary():
        return {"total": 0, "last_call": None, "today": 0, "daily": dict.fromkeys(dates, 0)}

    overall = summary()
    keys = {}
    skipped = 0
    for path in sorted(_directory().glob("????-??-??.jsonl")):
        with path.open("rb") as log:
            for line in log:
                try:
                    event = json.loads(line)
                    key, stamp = event["key_id"], event["time"]
                    if not isinstance(key, str) or not isinstance(stamp, str):
                        raise ValueError
                    day = datetime.fromisoformat(stamp).date().isoformat()
                except (ValueError, KeyError, TypeError):
                    skipped += 1
                    continue
                if key not in keys:
                    keys[key] = summary()
                for stats in (overall, keys[key]):
                    stats["total"] += 1
                    stats["last_call"] = max(stats["last_call"] or "", stamp)
                    if day in stats["daily"]:
                        stats["daily"][day] += 1
                    if day == dates[-1]:
                        stats["today"] += 1
    for stats in (overall, *keys.values()):
        counts = stats["daily"].values()
        peak = max(counts) or 1
        stats["trend"] = "".join(" .:-=+*#%@"[(9 * n + peak - 1) // peak] for n in counts)
    click.echo(json.dumps({"overall": overall, "by_key": keys, "skipped_lines": skipped}, indent=2))
