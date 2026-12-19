"""Single-process production entry point for a same-host TLS reverse proxy."""
import logging
import os
import signal
import sys

import click
from flask import current_app
from flask.cli import with_appcontext
from werkzeug.exceptions import HTTPException

from . import ai_settings, auth, background_tasks
from .core import db, ident, now


@click.command("init-classroom")
@with_appcontext
def init_classroom():
    """在开课前通过终端为内置账户设置初始密码。"""
    pending = auth.accounts_using_demo_passwords()
    if not pending:
        click.echo("内置账户均已设置密码。")
        return
    passwords = {}
    for username in pending:
        password = click.prompt(f"{username} 的新密码", hide_input=True, confirmation_prompt=True)
        try:
            auth.validate_password(password)
        except HTTPException as exc:
            raise click.ClickException(exc.description) from exc
        if password in passwords.values() or any(password == account[1] for account in auth.BUILTIN_ACCOUNTS.values()):
            raise click.ClickException("请为每个账号分别设置不同的非演示密码。")
        passwords[username] = password
    conn = db()
    conn.execute("BEGIN IMMEDIATE")
    still_pending = auth.accounts_using_demo_passwords()
    for user_id, (username, _, _, _) in auth.BUILTIN_ACCOUNTS.items():
        if username in passwords and username in still_pending:
            auth.replace_password(user_id, passwords[username])
            conn.execute("DELETE FROM login_limits WHERE name=?", (username,))
            conn.execute("INSERT INTO audits(id,action,reason,time,actor,user_id) VALUES(?,?,?,?,?,?)",
                         (ident("AUD"), "初始化课堂密码", "通过服务器终端设置", now(), "系统", user_id))
    conn.commit()
    click.echo("课堂账户初始化完成。")


def create_http_server(app, *, port=4173, threads=16):
    """Create the loopback-only Waitress server after checking both privileged accounts."""
    with app.app_context():
        pending = auth.accounts_using_demo_passwords()
        # An explicit classroom reset expires on the next password change.
        allowed_revision = os.environ.get("CODELAB_DEMO_ADMIN_REVISION")
        if "admin" in pending and allowed_revision and db().execute(
            "SELECT 1 FROM users WHERE id='builtin-admin' AND username='admin' AND role='admin' "
            "AND enabled=1 AND revision>1 AND revision=?", (allowed_revision,)
        ).fetchone():
            pending.remove("admin")
        try:
            ai_settings.daily_call_limit(db())
        except ValueError as exc:
            raise click.ClickException(str(exc)) from exc
    if pending:
        raise click.ClickException("请先运行 flask --app app init-classroom，为以下账号设置密码：" + "、".join(pending))
    from waitress import create_server
    app.config["COOKIE_SECURE"] = True
    return create_server(app, host="127.0.0.1", port=port, threads=threads, trusted_proxy="127.0.0.1",
                         trusted_proxy_headers={"x-forwarded-proto"}, clear_untrusted_proxy_headers=True,
                         max_request_body_size=app.config["MAX_CONTENT_LENGTH"], asyncore_use_poll=sys.platform.startswith("linux"),
                         connection_limit=512, asyncore_loop_timeout=1)


@click.command("serve-production")
@click.option("--port", default=4173, type=click.IntRange(1, 65535), show_default=True)
@click.option("--threads", default=16, type=click.IntRange(1, 128), envvar="CODELAB_HTTP_THREADS", show_default=True)
@click.option("--workers", default=2, type=click.IntRange(1, 8), envvar="CODELAB_WORKERS", show_default=True)
@click.option("--model-slots", default=2, type=click.IntRange(1, 10), envvar="CODELAB_MODEL_SLOTS", show_default=True)
@with_appcontext
def serve_production(port, threads, workers, model_slots):
    """在本机 HTTPS 反代后启用生产 WSGI 和课堂后台任务。"""
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        raise click.ClickException("请使用独立的普通服务账号运行平台。")
    app = current_app._get_current_object()
    logging.basicConfig(level=logging.INFO)
    server = create_http_server(app, port=port, threads=threads)

    def terminate(_signal, _frame):
        raise SystemExit(0)

    previous_handler = signal.signal(signal.SIGTERM, terminate)
    try:
        with background_tasks(app, workers, model_slots):
            server.print_listen("CodeLab WSGI http://{}:{}")
            server.run()
    finally:
        server.close()
        signal.signal(signal.SIGTERM, previous_handler)
