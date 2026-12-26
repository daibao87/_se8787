"""校務系統（Flask + SQLite）。"""

import os
import secrets
from pathlib import Path

from flask import Flask, render_template

from . import db, schedule, security
from .clock import now
from .rules import RuleError

SCHOOL = "浯洲大學"


def _secret_key(folder):
    """第一次執行時產生金鑰並存檔，不寫死在程式碼裡。"""
    if os.environ.get("CAMPUS_SECRET_KEY"):
        return os.environ["CAMPUS_SECRET_KEY"]
    path = Path(folder) / "secret_key"
    if not path.exists():
        path.write_text(secrets.token_hex(32))
        path.chmod(0o600)
    return path.read_text().strip()


def create_app(config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.update(
        DATABASE=os.path.join(app.instance_path, "campus.db"),
        DEMO=os.environ.get("CAMPUS_DEMO", "1") == "1",  # 登入頁顯示示範帳號
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("CAMPUS_HTTPS") == "1",
        MAX_CONTENT_LENGTH=1024 * 1024,
    )
    app.config.update(config or {})
    if not app.config.get("SECRET_KEY"):
        os.makedirs(app.instance_path, exist_ok=True)
        app.config["SECRET_KEY"] = _secret_key(app.instance_path)

    db.init_app(app)
    security.init_app(app)

    from .views import admin, auth, main, student, teacher

    for module in (auth, main, student, teacher, admin):
        app.register_blueprint(module.bp)

    app.jinja_env.filters["times"] = schedule.format_times
    app.jinja_env.globals.update(SCHOOL=SCHOOL, WEEKDAYS=schedule.WEEKDAYS, now=now)

    def error_page(error):
        code = getattr(error, "code", 500)
        messages = {
            400: "這個請求已失效。請回上一頁重新整理後再試一次。",
            403: "你的身分沒有權限查看這個頁面。",
            404: "找不到這個頁面，可能已被移除或網址有誤。",
            413: "送出的資料太大。",
            500: "系統發生錯誤，請稍後再試。",
        }
        return render_template("error.html", code=code, message=messages.get(code, "無法處理這個請求。")), code

    for code in (400, 403, 404, 405, 413, 500):
        app.register_error_handler(code, error_page)

    return app


__all__ = ["create_app", "RuleError"]
