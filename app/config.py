from __future__ import annotations

import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
SECRETS_DIR = BASE_DIR / "secrets"

# Обычные настройки лежат в .env в корне проекта.
load_dotenv(BASE_DIR / ".env")

# Пароли, ключи и токены — в отдельной папке secrets/, она в .gitignore.
# Файлы secrets/*.env перекрывают значения из корневого .env.
if SECRETS_DIR.is_dir():
    for secrets_file in sorted(SECRETS_DIR.iterdir()):
        if secrets_file.is_file() and secrets_file.name.endswith(".env"):
            load_dotenv(secrets_file, override=True)


def _bool_env(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _int_env(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default
    return min(max(value, minimum), maximum)


def _secret_key(instance_path: str) -> str:
    configured = os.getenv("SECRET_KEY", "").strip()
    if configured:
        return configured

    # Удобно для локального запуска: ключ создаётся один раз и переживает рестарты.
    key_file = Path(instance_path) / "secret_key"
    key_file.parent.mkdir(parents=True, exist_ok=True)
    if key_file.exists():
        return key_file.read_text(encoding="utf-8").strip()
    key = secrets.token_urlsafe(48)
    key_file.write_text(key, encoding="utf-8")
    return key


def build_config(instance_path: str) -> dict:
    database_path = os.getenv(
        "DATABASE_PATH", str(Path(instance_path) / "autoparts.sqlite3")
    )
    return {
        "SECRET_KEY": _secret_key(instance_path),
        "DATABASE": database_path,
        "APP_HOST": os.getenv("APP_HOST", "0.0.0.0").strip() or "0.0.0.0",
        "APP_PORT": _int_env("APP_PORT", 5000, 1, 65535),
        "APP_DEBUG": _bool_env("APP_DEBUG", False),
        "APP_TIMEZONE": os.getenv("APP_TIMEZONE", "Europe/Moscow"),
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "PERMANENT_SESSION_LIFETIME": 60 * 60 * 24 * 7,
        "CSRF_ENABLED": True,
        "SEED_DEFAULT_USERS": _bool_env("SEED_DEFAULT_USERS", True),
        "SEED_ADMIN_USERNAME": os.getenv("SEED_ADMIN_USERNAME", "admin"),
        "SEED_ADMIN_PASSWORD": os.getenv("SEED_ADMIN_PASSWORD", "").strip(),
        "SEED_MANAGER_USERNAME": os.getenv("SEED_MANAGER_USERNAME", "manager"),
        "SEED_MANAGER_PASSWORD": os.getenv("SEED_MANAGER_PASSWORD", "").strip(),
        "DEMO_ACCESS": _bool_env("DEMO_ACCESS", False),
        "NOTIFICATION_CHANNEL": os.getenv("NOTIFICATION_CHANNEL", "sms").lower(),
        "NOTIFICATION_FORCE_FAILURE": _bool_env("NOTIFICATION_FORCE_FAILURE", False),
        "SMS_MODE": os.getenv("SMS_MODE", "console").strip().lower(),
        "SMS_API_URL": os.getenv("SMS_API_URL", "").strip(),
        "SMS_API_KEY": os.getenv("SMS_API_KEY", "").strip(),
        "SMS_AUTH_HEADER": os.getenv("SMS_AUTH_HEADER", "").strip(),
        "MAX_MODE": os.getenv("MAX_MODE", "console").strip().lower(),
        "MAX_API_URL": os.getenv("MAX_API_URL", "").strip(),
        "MAX_BOT_TOKEN": os.getenv("MAX_BOT_TOKEN", "").strip(),
        "MAX_CHAT_ID": os.getenv("MAX_CHAT_ID", "").strip(),
    }
