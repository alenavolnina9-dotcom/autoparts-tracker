from __future__ import annotations

import re
import sqlite3

from werkzeug.security import check_password_hash, generate_password_hash

from ..constants import ROLE_VALUES
from ..db import commit, execute, query_all, query_one
from ..utils import utc_now_iso


class UserError(ValueError):
    pass


def get_user(user_id: int):
    return query_one("SELECT * FROM users WHERE id = ?", (user_id,))


def get_user_by_username(username: str):
    return query_one("SELECT * FROM users WHERE username = ? COLLATE NOCASE", (username,))


def list_users():
    return query_all(
        """
        SELECT u.*,
               (SELECT COUNT(*) FROM orders o WHERE o.created_by = u.id) AS order_count
        FROM users u
        ORDER BY CASE WHEN u.role = 'admin' THEN 0 ELSE 1 END, u.full_name
        """
    )


def authenticate(username: str, password: str):
    user = get_user_by_username((username or "").strip())
    if not user or not user["is_active"]:
        return None
    if not check_password_hash(user["password_hash"], password or ""):
        return None
    execute(
        "UPDATE users SET last_login_at = ? WHERE id = ?",
        (utc_now_iso(), user["id"]),
    )
    commit()
    return get_user(user["id"])


def validate_username(username: str) -> str:
    value = (username or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", value):
        raise UserError(
            "Логин: от 3 до 32 символов, латиница, цифры, точка, дефис или подчёркивание"
        )
    return value


def validate_password(password: str) -> str:
    if not password or len(password) < 8:
        raise UserError("Пароль должен содержать минимум 8 символов")
    return password


def create_user(
    username: str,
    password: str,
    full_name: str,
    role: str,
) -> int:
    username = validate_username(username)
    validate_password(password)
    full_name = (full_name or "").strip()
    if len(full_name) < 2:
        raise UserError("Укажите имя сотрудника")
    if role not in ROLE_VALUES:
        raise UserError("Некорректная роль")
    if get_user_by_username(username):
        raise UserError("Пользователь с таким логином уже существует")
    try:
        user_id = execute(
            """
            INSERT INTO users (username, password_hash, full_name, role, is_active, created_at)
            VALUES (?, ?, ?, ?, 1, ?)
            """,
            (
                username,
                generate_password_hash(password),
                full_name,
                role,
                utc_now_iso(),
            ),
        )
        commit()
    except sqlite3.IntegrityError as exc:
        raise UserError("Пользователь с таким логином уже существует") from exc
    return user_id


def update_user(
    user_id: int,
    full_name: str,
    role: str,
    is_active: bool,
    password: str | None = None,
) -> None:
    user = get_user(user_id)
    if not user:
        raise UserError("Пользователь не найден")
    full_name = (full_name or "").strip()
    if len(full_name) < 2:
        raise UserError("Укажите имя сотрудника")
    if role not in ROLE_VALUES:
        raise UserError("Некорректная роль")

    if user["role"] == "admin" and (role != "admin" or not is_active):
        admins = query_one(
            "SELECT COUNT(*) AS n FROM users WHERE role = 'admin' AND is_active = 1"
        )
        if admins and admins["n"] <= 1:
            raise UserError("Нельзя оставить систему без активного администратора")

    fields = ["full_name = ?", "role = ?", "is_active = ?"]
    params: list = [full_name, role, 1 if is_active else 0]
    if password:
        validate_password(password)
        fields.append("password_hash = ?")
        params.append(generate_password_hash(password))
    params.append(user_id)
    execute(f"UPDATE users SET {', '.join(fields)} WHERE id = ?", params)
    commit()


def set_password(user_id: int, password: str) -> None:
    validate_password(password)
    execute(
        "UPDATE users SET password_hash = ? WHERE id = ?",
        (generate_password_hash(password), user_id),
    )
    commit()
