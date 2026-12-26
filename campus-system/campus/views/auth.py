"""登入、登出、修改密碼。"""

from datetime import timedelta

from flask import Blueprint, current_app, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from ..clock import now, stamp
from ..db import execute, log, one
from ..seed import DEMO_PASSWORD, demo_accounts
from ..security import log_in, role_required

bp = Blueprint("auth", __name__)

MAX_FAILURES = 5
LOCK_MINUTES = 10
# 帳號不存在時也比對一次，讓回應時間相同，無法用來猜測哪些帳號存在
_DUMMY_HASH = generate_password_hash("not-a-real-password")


def _locked(account, address):
    since = stamp(now() - timedelta(minutes=LOCK_MINUTES))
    execute("DELETE FROM login_failures WHERE at < ?", since)
    row = one("SELECT COUNT(*) AS n FROM login_failures WHERE account = ? AND address = ?", account, address)
    return row["n"] >= MAX_FAILURES


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("main.home"))
    account = ""
    if request.method == "POST":
        account = request.form.get("account", "").strip().lower()[:50]
        address = request.remote_addr or ""
        if _locked(account, address):
            flash(f"登入失敗次數過多，請 {LOCK_MINUTES} 分鐘後再試。", "error")
        else:
            user = one("SELECT * FROM users WHERE account = ? AND active = 1", account)
            hashed = user["password_hash"] if user else _DUMMY_HASH
            if check_password_hash(hashed, request.form.get("password", "")) and user:
                execute("DELETE FROM login_failures WHERE account = ? AND address = ?", account, address)
                log_in(user)
                return redirect(url_for("main.home"))
            execute("INSERT INTO login_failures VALUES (?, ?, ?)", account, address, stamp())
            flash("帳號或密碼不正確。", "error")
    demo = demo_accounts() if current_app.config["DEMO"] else []
    return render_template("login.html", account=account, demo=demo, demo_password=DEMO_PASSWORD)


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login"))


@bp.route("/password", methods=["GET", "POST"])
@role_required()
def password():
    if request.method == "POST":
        new = request.form.get("new", "")
        if not check_password_hash(g.user["password_hash"], request.form.get("old", "")):
            flash("目前的密碼不正確。", "error")
        elif len(new) < 8:
            flash("新密碼至少要 8 個字元。", "error")
        elif new != request.form.get("again", ""):
            flash("兩次輸入的新密碼不同。", "error")
        elif check_password_hash(g.user["password_hash"], new):
            flash("新密碼不能和目前的密碼相同。", "error")
        else:
            execute(
                "UPDATE users SET password_hash = ?, must_change_password = 0,"
                " session_version = session_version + 1 WHERE id = ?",
                generate_password_hash(new), g.user["id"],
            )  # fmt: skip
            log("修改密碼", g.user["account"])
            log_in(one("SELECT * FROM users WHERE id = ?", g.user["id"]))  # 其他裝置會被登出
            flash("密碼已更新，其他裝置已登出。", "ok")
            return redirect(url_for("main.home"))
    return render_template("password.html")
