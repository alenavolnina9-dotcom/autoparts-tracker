from __future__ import annotations

import logging

from .base import NotificationError, NotificationProvider, NotificationResult, post_json

logger = logging.getLogger(__name__)


class SmsProvider(NotificationProvider):
    channel = "sms"
    display_name = "SMS"

    def __init__(
        self,
        mode: str = "console",
        api_url: str = "",
        api_key: str = "",
        auth_header: str = "",
    ) -> None:
        self.mode = mode or "console"
        self.api_url = api_url
        self.api_key = api_key
        self.auth_header = auth_header

    def send(self, recipient: str, message: str) -> NotificationResult:
        if self.mode == "console":
            logger.info("[SMS → %s] %s", recipient, message)
            print(f"\n[SMS → {recipient}]\n{message}\n", flush=True)
            return NotificationResult(
                success=True,
                provider_message_id="sms-console",
            )

        if self.mode != "webhook":
            raise NotificationError(f"Неизвестный режим SMS_MODE: {self.mode}")
        if not self.api_url:
            raise NotificationError("Не задан SMS_API_URL")

        headers: dict[str, str] = {}
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        if self.auth_header:
            headers["Authorization"] = self.auth_header
        response = post_json(
            self.api_url,
            {
                "to": recipient,
                "message": message,
                "api_key": self.api_key,
            },
            headers,
        )
        message_id = response.get("message_id") or response.get("id")
        return NotificationResult(
            success=True,
            provider_message_id=str(message_id) if message_id else None,
        )
