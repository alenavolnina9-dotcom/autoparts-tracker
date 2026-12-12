from __future__ import annotations

import secrets
import sqlite3
from pathlib import Path

from flask import current_app, g
from werkzeug.security import generate_password_hash

from .constants import ROLE_ADMIN, ROLE_MANAGER


def connect_database(path: str) -> sqlite3.Connection:
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA busy_timeout = 5000")
    # SQLite не умеет регистронезависимый LIKE для кириллицы. Свои функции
    # дают одинаковый поиск для русских имён, адресов и названий запчастей.
    connection.create_function(
        "casefold", 1, lambda value: str(value or "").casefold(), deterministic=True
    )
    connection.create_function(
        "digits",
        1,
        lambda value: "".join(ch for ch in str(value or "") if ch.isdigit()),
        deterministic=True,
    )
    return connection


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = connect_database(current_app.config["DATABASE"])
    return g.db


def close_db(_: BaseException | None = None) -> None:
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


def query_all(sql: str, params: tuple | list = ()) -> list[sqlite3.Row]:
    return get_db().execute(sql, params).fetchall()


def query_one(sql: str, params: tuple | list = ()) -> sqlite3.Row | None:
    return get_db().execute(sql, params).fetchone()


def execute(sql: str, params: tuple | list = ()) -> int:
    cursor = get_db().execute(sql, params)
    return int(cursor.lastrowid or 0)


def commit() -> None:
    get_db().commit()


def run_migrations(database_path: str) -> None:
    migrations_dir = Path(__file__).resolve().parent / "migrations"
    Path(database_path).parent.mkdir(parents=True, exist_ok=True)
    connection = connect_database(database_path)
    try:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                applied_at TEXT NOT NULL DEFAULT (datetime('now'))
            )
            """
        )
        applied = {
            row["version"]
            for row in connection.execute(
                "SELECT version FROM schema_migrations"
            ).fetchall()
        }
        for migration in sorted(migrations_dir.glob("*.sql")):
            if migration.name in applied:
                continue
            connection.executescript(migration.read_text(encoding="utf-8"))
            connection.execute(
                "INSERT INTO schema_migrations (version) VALUES (?)",
                (migration.name,),
            )
            connection.commit()
    finally:
        connection.close()


def _seed_password(username: str, configured: str) -> str:
    """Возвращает пароль из secrets/.env или генерирует его при первом запуске."""
    if configured:
        return configured

    password = secrets.token_urlsafe(12)
    path = Path(current_app.config["DATABASE"]).parent / "initial_passwords.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"{username}: {password}\n")
    current_app.logger.warning(
        "Пароль пользователя %s сгенерирован и сохранён в %s", username, path
    )
    return password


def seed_defaults() -> None:
    db = get_db()
    count = db.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"]
    if count or not current_app.config.get("SEED_DEFAULT_USERS", True):
        return

    from .utils import utc_now_iso

    now = utc_now_iso()
    admin_username = current_app.config["SEED_ADMIN_USERNAME"]
    admin_password = _seed_password(
        admin_username, current_app.config["SEED_ADMIN_PASSWORD"]
    )
    manager_username = current_app.config["SEED_MANAGER_USERNAME"]
    manager_password = _seed_password(
        manager_username, current_app.config["SEED_MANAGER_PASSWORD"]
    )

    db.execute(
        """
        INSERT INTO users (username, password_hash, full_name, role, is_active, created_at)
        VALUES (?, ?, ?, ?, 1, ?)
        """,
        (
            admin_username,
            generate_password_hash(admin_password),
            "Администратор",
            ROLE_ADMIN,
            now,
        ),
    )
    db.execute(
        """
        INSERT INTO users (username, password_hash, full_name, role, is_active, created_at)
        VALUES (?, ?, ?, ?, 1, ?)
        """,
        (
            manager_username,
            generate_password_hash(manager_password),
            "Анна Смирнова",
            ROLE_MANAGER,
            now,
        ),
    )
    db.commit()
