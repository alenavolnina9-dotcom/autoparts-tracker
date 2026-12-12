from __future__ import annotations

from flask import (
    Blueprint,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from .security import safe_next_url
from .services.users import authenticate

bp = Blueprint("auth", __name__, url_prefix="/auth")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.get("user"):
        return redirect(url_for("dashboard.index"))

    next_url = request.args.get("next") or request.form.get("next")
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        user = authenticate(username, password)
        if user:
            session.clear()
            session.permanent = True
            session["user_id"] = user["id"]
            flash(
                f"Добро пожаловать, {user['full_name'].split()[0]}!",
                "success",
            )
            return redirect(safe_next_url(next_url))
        flash("Неверный логин или пароль. Проверьте данные и попробуйте ещё раз.", "error")

    return render_template("login.html", next_url=next_url or "")


@bp.post("/logout")
def logout():
    session.clear()
    flash("Вы вышли из системы.", "info")
    return redirect(url_for("auth.login"))
