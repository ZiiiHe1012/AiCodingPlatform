"""Online SQLite snapshots for a local CodeLab deployment."""
import hashlib
import json
import os
import re
import sqlite3
import struct
import subprocess
import tempfile
import zipfile
import zlib
from contextlib import closing, contextmanager, nullcontext
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import click
from flask import current_app
from flask.cli import with_appcontext


# These tables hold durable user work. Newer optional settings are migrated on startup.
REQUIRED_TABLES = {
    "users", "sessions", "access_keys", "audits", "classes", "memberships",
    "banks", "projects", "problem_versions", "project_imports", "exams", "participants",
    "leases", "drafts", "sheets", "submissions", "reviews", "adjustments",
    "leaderboard_freezes", "evaluation_jobs", "evaluation_events", "evaluation_usage",
    "evaluation_model_steps",
}


def _restrict(path, directory=False):
    if os.name != "nt":
        path.chmod(0o700 if directory else 0o600)
        return
    # On pre-3.13 Windows chmod does not set ACLs. Create a protected DACL
    # for the service account and LocalSystem before any database bytes are written.
    script = """
$ErrorActionPreference = 'Stop'
$p = $env:CODELAB_PRIVATE_TARGET
$item = Get-Item -LiteralPath $p
if ($item.PSIsContainer) {
    $acl = New-Object Security.AccessControl.DirectorySecurity
    $inherit = [Security.AccessControl.InheritanceFlags]'ContainerInherit,ObjectInherit'
} else {
    $acl = New-Object Security.AccessControl.FileSecurity
    $inherit = [Security.AccessControl.InheritanceFlags]::None
}
$acl.SetAccessRuleProtection($true, $false)
$user = [Security.Principal.WindowsIdentity]::GetCurrent().User
$system = [Security.Principal.SecurityIdentifier]::new('S-1-5-18')
foreach ($sid in @($user, $system)) {
    $rule = [Security.AccessControl.FileSystemAccessRule]::new($sid,'FullControl',$inherit,'None','Allow')
    $acl.AddAccessRule($rule)
}
Set-Acl -LiteralPath $p -AclObject $acl
"""
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    try:
        subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", script],
                       env={**os.environ, "CODELAB_PRIVATE_TARGET": str(path)}, check=True,
                       timeout=30, capture_output=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise OSError("无法为备份设置 Windows 私有访问权限，请使用本地 NTFS 目录。") from exc


@lru_cache(maxsize=32)
def _private_directory(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink() or not path.is_dir():
        raise ValueError("备份目录必须是实际目录")
    _restrict(path, directory=True)
    return path


def _locations():
    source = Path(current_app.config["DATABASE"]).resolve()
    root = current_app.config.get("BACKUP_DIR") or os.environ.get("CODELAB_BACKUP_DIR")
    base = Path(root).expanduser().resolve() if root else source.parent / "backups"
    namespace = hashlib.sha256(os.path.normcase(str(source)).encode()).hexdigest()[:12]
    folder = base / f"{source.stem}-{namespace}"
    if not folder.is_dir():
        _private_directory.cache_clear()
    return source, _private_directory(folder)


def _readonly(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)


def _publish(temp, target):
    # Windows rename and POSIX hard-link installation both fail if target exists.
    if os.name == "nt":
        os.rename(temp, target)
    else:
        os.link(temp, target)
        temp.unlink()
        fd = os.open(target.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _sync_and_publish(temp, target):
    with temp.open("rb+") as f:
        os.fsync(f.fileno())
    _publish(temp, target)


def _copy_database(source, target, *, restore=False):
    if os.path.lexists(target) or any(os.path.lexists(str(target) + suffix) for suffix in ("-wal", "-shm", "-journal")):
        raise FileExistsError(f"目标文件或其 SQLite 日志已存在：{target}")
    if not target.parent.is_dir():
        raise ValueError("目标所在目录必须已存在")
    # A restore destination outside our backup directory may inherit a shared
    # ACL. Keep all intermediate SQLite journals inside a private directory.
    scratch = tempfile.TemporaryDirectory(prefix=".codelab-restore-", dir=target.parent) if restore else nullcontext(target.parent)
    with scratch as dirname:
        directory = Path(dirname)
        if restore:
            _restrict(directory, directory=True)
        return _copy_into(source, target, directory, restore)


def _copy_into(source, target, directory, restore):
    fd, name = tempfile.mkstemp(prefix=".codelab-backup-", dir=directory)
    os.close(fd)
    temp = Path(name)
    try:
        _restrict(temp)
        with closing(_readonly(source)) as src, closing(sqlite3.connect(temp)) as dst:
            src.execute("BEGIN")
            tables = {row[0] for row in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            missing = REQUIRED_TABLES - tables
            if missing:
                raise ValueError("CodeLab 数据库缺少必要的数据表：" + "、".join(sorted(missing)))
            src.backup(dst, pages=256, sleep=0.05)
            dst.execute("PRAGMA journal_mode=DELETE")
            if restore:
                with dst:
                    dst.execute("DELETE FROM sessions")
                    dst.execute("DELETE FROM leases")
                    dst.execute("UPDATE access_keys SET revoked=1 WHERE revoked=0")
                    if "runner_devices" in tables:
                        dst.execute("DELETE FROM runner_devices")
                        dst.execute("DELETE FROM runner_pairings")
                        dst.execute("DELETE FROM local_tasks")
                        dst.execute("""UPDATE evaluation_jobs SET state='failed',error='恢复备份后需重新配对本机运行器'
                                       WHERE kind='run' AND state IN ('local_queued','local_running')""")
                    if "exam_sandboxes" in tables:
                        dst.execute("""UPDATE exam_sandboxes SET ready=0,next_check=0,last_error=''""")
                        sandbox_columns = {r[1] for r in dst.execute("PRAGMA table_info(exam_sandboxes)")}
                        if "busy_until" in sandbox_columns:
                            dst.execute("UPDATE exam_sandboxes SET busy_until=0")
            if dst.execute("PRAGMA quick_check").fetchall() != [("ok",)] or dst.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("数据库完整性检查失败")
        _sync_and_publish(temp, target)
    finally:
        for suffix in ("", "-wal", "-shm", "-journal"):
            Path(str(temp) + suffix).unlink(missing_ok=True)
    return target


DELTA_FORMAT = "codelab-exam-pages-v1"
PAGE_INDEX = struct.Struct(">I")


def _write_delta(base, snapshot, target):
    """Write changed pages relative to one immutable daily backup, never to another delta."""
    with closing(_readonly(snapshot)) as db:
        page_size = db.execute("PRAGMA page_size").fetchone()[0]
    base_digest, snapshot_digest = hashlib.sha256(), hashlib.sha256()
    fd, name = tempfile.mkstemp(prefix=".codelab-backup-", dir=target.parent)
    os.close(fd)
    temp = Path(name)
    try:
        _restrict(temp)
        with zipfile.ZipFile(temp, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            count = changed = 0
            with base.open("rb") as previous, snapshot.open("rb") as current, archive.open("pages.bin", "w", force_zip64=True) as pages:
                while page := current.read(page_size):
                    old = previous.read(page_size)
                    base_digest.update(old)
                    snapshot_digest.update(page)
                    if len(page) != page_size:
                        raise ValueError("恢复点含不完整的 SQLite 页")
                    if old != page:
                        pages.write(PAGE_INDEX.pack(count))
                        pages.write(page)
                        changed += 1
                    count += 1
                for chunk in iter(lambda: previous.read(1024 * 1024), b""):
                    base_digest.update(chunk)
            manifest = {"format": DELTA_FORMAT, "base": base.name, "base_sha256": base_digest.hexdigest(),
                        "target_sha256": snapshot_digest.hexdigest(), "page_size": page_size,
                        "pages": count, "changed": changed}
            archive.writestr("manifest.json", json.dumps(manifest, separators=(",", ":")))
        _sync_and_publish(temp, target)
    finally:
        temp.unlink(missing_ok=True)


def _manifest(archive):
    if sorted(archive.namelist()) != ["manifest.json", "pages.bin"] or archive.getinfo("manifest.json").file_size > 4096:
        raise ValueError("考试增量归档目录无效")
    data = json.loads(archive.read("manifest.json"))
    if not isinstance(data, dict) or data.get("format") != DELTA_FORMAT:
        raise ValueError("不支持的考试增量格式")
    if not isinstance(data.get("base"), str) or not re.fullmatch(r"daily-\d{8}\.sqlite3", data["base"]):
        raise ValueError("考试增量缺少有效的每日基线")
    if any(not isinstance(data.get(key), str) or not re.fullmatch(r"[0-9a-f]{64}", data[key])
           for key in ("base_sha256", "target_sha256")):
        raise ValueError("考试增量缺少有效的基线或目标校验值")
    if any(type(data.get(k)) is not int for k in ("page_size", "pages", "changed")):
        raise ValueError("考试增量的页参数无效")
    size, pages, changed = data["page_size"], data["pages"], data["changed"]
    if size not in {1 << n for n in range(9, 17)} or not 0 <= changed <= pages or not 0 < pages <= 0xFFFFFFFE:
        raise ValueError("考试增量的页参数超出范围")
    if archive.getinfo("pages.bin").file_size != changed * (size + PAGE_INDEX.size):
        raise ValueError("考试增量的变更页长度不匹配")
    return data


def _materialize_delta(archive, manifest, base, output):
    size = manifest["page_size"]
    length = size * manifest["pages"]
    if length > base.stat().st_size + size * manifest["changed"]:
        raise ValueError("考试增量没有提供扩展数据库所需的页")
    base_hash = hashlib.sha256()
    with base.open("rb") as original, output.open("xb+") as reconstructed:
        for chunk in iter(lambda: original.read(1024 * 1024), b""):
            reconstructed.write(chunk)
            base_hash.update(chunk)
        if base_hash.hexdigest() != manifest["base_sha256"]:
            raise ValueError("每日基线 SHA-256 与考试增量不匹配")
        reconstructed.truncate(length)
        prior = -1
        with archive.open("pages.bin") as changes:
            for _ in range(manifest["changed"]):
                index, = PAGE_INDEX.unpack(changes.read(PAGE_INDEX.size))
                if not prior < index < manifest["pages"]:
                    raise ValueError("考试增量页号无效")
                reconstructed.seek(index * size)
                page = changes.read(size)
                if len(page) != size:
                    raise ValueError("考试增量包含不完整的变更页")
                reconstructed.write(page)
                prior = index
        reconstructed.seek(0)
        if hashlib.file_digest(reconstructed, "sha256").hexdigest() != manifest["target_sha256"]:
            raise ValueError("恢复后数据库 SHA-256 与考试恢复点不匹配")


def _restore_delta(snapshot, base, target):
    with zipfile.ZipFile(snapshot) as archive:
        manifest = _manifest(archive)
        base = base or snapshot.parent / manifest["base"]
        with tempfile.TemporaryDirectory(prefix=".codelab-restore-", dir=target.parent) as name:
            directory = Path(name)
            _restrict(directory, directory=True)
            raw = directory / "reconstructed.sqlite3"
            _materialize_delta(archive, manifest, base, raw)
            return _copy_database(raw, target, restore=True)


@contextmanager
def _schedule_lock(folder):
    # Keep the coordination transaction off the live examination database.
    with closing(sqlite3.connect(folder / ".scheduler.sqlite3", timeout=0)) as conn:
        try:
            conn.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if getattr(exc, "sqlite_errorcode", None) not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise
            yield False
        else:
            yield True


def _prune(folder, now):
    first_slot = (now - timedelta(days=1)).strftime("%Y%m%dT%H%MZ")
    paths = list(folder.iterdir())
    days = sorted((p.name for p in paths if re.fullmatch(r"daily-\d{8}\.sqlite3", p.name)), reverse=True)
    keep = set(days[:7])
    for pending in (folder / ".exam-pending").glob("exam-*.sqlite3"):
        match = re.fullmatch(r"exam-(\d{8})T\d{4}Z\.sqlite3", pending.name)
        if match:
            keep.add(f"daily-{match[1]}.sqlite3")
    if set(days) - keep:
        for path in paths:
            archive = re.fullmatch(r"exam-(\d{8}T\d{4}Z)\.cldelta", path.name)
            if archive and archive[1] >= first_slot:
                try:
                    with zipfile.ZipFile(path) as z:
                        keep.add(_manifest(z)["base"])
                except (OSError, ValueError, zipfile.BadZipFile, zlib.error, EOFError):
                    # Keep possible bases until this unreadable recovery point expires.
                    keep.update(days)
                    break
    for path in paths:
        exam = re.fullmatch(r"exam-(\d{8}T\d{4}Z)\.(?:sqlite3|cldelta)", path.name)
        if (path.name in days and path.name not in keep) or (exam and exam[1] < first_slot):
            path.unlink(missing_ok=True)
        elif path.name.startswith(".codelab-backup-"):
            try:
                if path.stat().st_mtime < now.timestamp() - 86400:
                    path.unlink(missing_ok=True)
            except FileNotFoundError:
                pass  # A concurrent manual snapshot has just been published.


def _finish_exam_snapshot(snapshot, folder):
    delta = folder / snapshot.with_suffix(".cldelta").name
    if not delta.exists():
        day = snapshot.name.removeprefix("exam-").split("T", 1)[0]
        _write_delta(folder / f"daily-{day}.sqlite3", snapshot, delta)
    snapshot.unlink()


def maintain(at=None):
    source, folder = _locations()
    now = (at or datetime.now(timezone.utc)).astimezone(timezone.utc)
    with _schedule_lock(folder) as acquired:
        if not acquired:
            return
        _prune(folder, now)  # Free expired space before retrying a disk-full checkpoint.
        staging = folder / ".exam-pending"
        if staging.is_dir():
            # Only the schedule lock holder writes here. Finish a committed snapshot
            # using its original day, even when the next poll falls on another day.
            for item in sorted(staging.iterdir()):
                if re.fullmatch(r"exam-\d{8}T\d{4}Z\.sqlite3", item.name):
                    _finish_exam_snapshot(item, folder)
                elif item.name.startswith(".codelab-backup-"):
                    item.unlink(missing_ok=True)  # Interrupted before the snapshot was installed.
        stamp = now.isoformat(timespec="milliseconds")
        # Include one checkpoint after the deadline so a final hand-in between
        # the last slot and the closing bell also reaches the recovery media.
        closing_window = (now - timedelta(minutes=11)).isoformat(timespec="milliseconds")
        with closing(_readonly(source)) as conn:
            active = conn.execute("SELECT 1 FROM exams WHERE state='published' AND start<=? AND end>? LIMIT 1",
                                  (stamp, closing_window)).fetchone()
        daily = folder / f"daily-{now:%Y%m%d}.sqlite3"
        if not daily.exists():
            _copy_database(source, daily)
            _prune(folder, now)  # Retire the seventh prior daily only after the new copy is complete.
        if active:
            slot = now.replace(minute=now.minute // 10 * 10, second=0, microsecond=0)
            legacy = folder / f"exam-{slot:%Y%m%dT%H%MZ}.sqlite3"
            delta = legacy.with_suffix(".cldelta")
            if not delta.exists():
                if legacy.exists():
                    _write_delta(daily, legacy, delta)
                else:
                    snapshot = _private_directory(staging) / legacy.name
                    _copy_database(source, snapshot)
                    _finish_exam_snapshot(snapshot, folder)


@click.command("backup")
@with_appcontext
def backup_command():
    """在线备份当前数据库，并显示快照的绝对路径。"""
    try:
        source, folder = _locations()
        path = folder / f"manual-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}.sqlite3"
        click.echo(_copy_database(source, path))
    except (OSError, ValueError, sqlite3.Error) as exc:
        raise click.ClickException(str(exc)) from exc


@click.command("restore")
@click.argument("snapshot", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.argument("new_database", type=click.Path(dir_okay=False, path_type=Path))
@click.option("--base", type=click.Path(exists=True, dir_okay=False, path_type=Path),
              help="指定考试增量对应的每日基线文件。默认在增量归档旁查找。")
def restore_command(snapshot, new_database, base):
    """从 SNAPSHOT 恢复到新文件 NEW_DATABASE。撤销旧会话、编辑租约与 API 凭证。"""
    try:
        target = new_database.absolute()
        if snapshot.suffix.lower() == ".cldelta" or zipfile.is_zipfile(snapshot):
            click.echo(_restore_delta(snapshot, base, target))
        elif base:
            raise ValueError("--base 仅用于恢复考试增量归档")
        else:
            click.echo(_copy_database(snapshot, target, restore=True))
    except (OSError, ValueError, sqlite3.Error, zipfile.BadZipFile, zlib.error, EOFError, struct.error) as exc:
        raise click.ClickException(str(exc)) from exc


def init_app(app):
    app.cli.add_command(backup_command)
    app.cli.add_command(restore_command)


if __name__ == "__main__":
    # The recovery route also works when the configured live database cannot open.
    click.Group(commands={"restore": restore_command})()
