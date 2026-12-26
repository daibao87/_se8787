"""登入狀態、權限、CSRF 防護與回應標頭。"""

import hmac
import secrets
from functools import wraps

from flask import abort, g, redirect, request, session, url_for

from .db import one


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def log_in(user):
    session.clear()  # 換新 session，避免 session fixation
    session["user_id"] = user["id"]
    session["version"] = user["session_version"]


def role_required(*roles):
    """限制身分。沒列出身分代表登入即可。"""

    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                return redirect(url_for("auth.login"))
            if roles and g.user["role"] not in roles:
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    return decorator


def init_app(app):
    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.before_request
    def load_user():
        g.user = None
        if request.endpoint == "static":
            return None
        if "user_id" in session:
            user = one("SELECT * FROM users WHERE id = ? AND active = 1", session["user_id"])
            if user and user["session_version"] == session.get("version"):
                g.user = user
            else:
                session.clear()

        if request.method == "POST":
            sent = request.form.get("csrf_token", "")
            if not hmac.compare_digest(sent.encode(), session.get("csrf", "").encode()) or not sent:
                abort(400)

        if g.user and g.user["must_change_password"]:
            if request.endpoint not in ("auth.password", "auth.logout"):
                return redirect(url_for("auth.password"))
        return None

    @app.after_request
    def headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"  # 公用電腦登出後按上一頁不會看到資料
        return response
