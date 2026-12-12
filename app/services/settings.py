from __future__ import annotations

from flask import current_app

from ..constants import (
    NOTIFICATION_CHANNEL_LABELS,
    SETTING_DEFAULTS,
)
from ..db import commit, get_db, query_all
from ..utils import utc_now_iso


def get_settings() -> dict[str, str]:
    values = dict(SETTING_DEFAULTS)
    configured_channel = current_app.config.get("NOTIFICATION_CHANNEL", "sms").lower()
    if configured_channel in NOTIFICATION_CHANNEL_LABELS:
        values["notification_channel"] = configured_channel

    for row in query_all("SELECT key, value FROM settings"):
        values[row["key"]] = row["value"]

    try:
        hours = int(values.get("notification_reminder_hours", "2"))
    except ValueError:
        hours = 2
    values["notification_reminder_hours"] = str(min(max(hours, 1), 168))
    return values


def get_setting(key: str) -> str:
    return get_settings().get(key, "")


def update_settings(data: dict[str, str], user_id: int) -> None:
    now = utc_now_iso()
    db = get_db()
    for key, value in data.items():
        db.execute(
            """
            INSERT INTO settings (key, value, updated_at, updated_by)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = excluded.updated_at,
                updated_by = excluded.updated_by
            """,
            (key, value, now, user_id),
        )
    db.commit()


def reminder_hours() -> int:
    try:
        return int(get_settings()["notification_reminder_hours"])
    except (KeyError, ValueError):
        return 2
