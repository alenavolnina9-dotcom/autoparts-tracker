from __future__ import annotations

from flask import current_app

from .base import NotificationProvider
from .max import MaxProvider
from .sms import SmsProvider


def create_notification_provider(channel: str) -> NotificationProvider:
    channel = (channel or "sms").lower()
    config = current_app.config

    if channel == "sms":
        return SmsProvider(
            mode=config.get("SMS_MODE", "console"),
            api_url=config.get("SMS_API_URL", ""),
            api_key=config.get("SMS_API_KEY", ""),
            auth_header=config.get("SMS_AUTH_HEADER", ""),
        )
    if channel == "max":
        return MaxProvider(
            mode=config.get("MAX_MODE", "console"),
            api_url=config.get("MAX_API_URL", ""),
            bot_token=config.get("MAX_BOT_TOKEN", ""),
            default_chat_id=config.get("MAX_CHAT_ID", ""),
        )
    raise ValueError(f"Неизвестный канал уведомлений: {channel}")
