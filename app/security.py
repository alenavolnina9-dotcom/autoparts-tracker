from __future__ import annotations

import hmac
import secrets
from functools import wraps
from typing import Callable, TypeVar

from flask import abort, g, redirect, request, session, url_for

from .db import query_one, get_db
from .utils import is_safe_redirect

F = TypeVar("F", bound=Callable)


def load_current_user() -> None:
    user_id = session.get("user_id")
    g.user = None
    if not user_id:
        return
    user = query_one(
        "SELECT id, username, full_name, role, is_active, created_at FROM users WHERE id = ?",
        (user_id,),
    )
    if not user or not user["is_active"]:
        session.clear()
        return
    g.user = user


def csrf_token() -> str:
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def validate_csrf() -> None:
    from flask import current_app

    if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
        return
    if not current_app.config.get("CSRF_ENABLED", True):
        return
    expected = session.get("_csrf_token")
    provided = request.form.get("_csrf_token") or request.headers.get("X-CSRF-Token")
    if not expected or not provided or not hmac.compare_digest(str(expected), str(provided)):
        abort(400, description="Страница устарела. Обновите её и попробуйте снова.")


def login_required(view: F) -> F:
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            next_url = request.full_path if request.query_string else request.path
            return redirect(url_for("auth.login", next=next_url))
        return view(*args, **kwargs)

    return wrapped  # type: ignore[return-value]


def admin_required(view: F) -> F:
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            next_url = request.full_path if request.query_string else request.path
            return redirect(url_for("auth.login", next=next_url))
        if g.user["role"] != "admin":
            abort(403, description="Этот раздел доступен только администратору.")
        return view(*args, **kwargs)

    return wrapped  # type: ignore[return-value]


def safe_next_url(value: str | None, fallback_endpoint: str = "dashboard.index") -> str:
    if is_safe_redirect(value):
        return value or ""
    return url_for(fallback_endpoint)


def init_security(app) -> None:
    @app.before_request
    def ensure_csrf_token() -> None:
        csrf_token()

    app.before_request(load_current_user)
    app.before_request(validate_csrf)

    @app.context_processor
    def inject_security():
        return {
            "csrf_token": csrf_token,
            "current_user": g.get("user"),
        }

    # Явно инициализируем соединение, чтобы SQLite-настройки применились сразу.
    @app.teardown_appcontext
    def close_connection(_: BaseException | None = None) -> None:
        db = g.pop("db", None)
        if db is not None:
            db.close()
