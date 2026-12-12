from __future__ import annotations

import logging

from .base import NotificationError, NotificationProvider, NotificationResult, post_json

logger = logging.getLogger(__name__)


class MaxProvider(NotificationProvider):
    channel = "max"
    display_name = "MAX"

    def __init__(
        self,
        mode: str = "console",
        api_url: str = "",
        bot_token: str = "",
        default_chat_id: str = "",
    ) -> None:
        self.mode = mode or "console"
        self.api_url = api_url
        self.bot_token = bot_token
        self.default_chat_id = default_chat_id

    def send(self, recipient: str, message: str) -> NotificationResult:
        if self.mode == "console":
            logger.info("[MAX → %s] %s", recipient, message)
            print(f"\n[MAX → {recipient}]\n{message}\n", flush=True)
            return NotificationResult(
                success=True,
                provider_message_id="max-console",
            )

        if self.mode != "webhook":
            raise NotificationError(f"Неизвестный режим MAX_MODE: {self.mode}")
        if not self.api_url:
            raise NotificationError("Не задан MAX_API_URL")

        headers: dict[str, str] = {}
        if self.bot_token:
            headers["Authorization"] = f"Bearer {self.bot_token}"
        response = post_json(
            self.api_url,
            {
                "chat_id": self.default_chat_id or recipient,
                "phone": recipient,
                "text": message,
            },
            headers,
        )
        message_id = (
            response.get("message_id")
            or response.get("id")
            or (response.get("message") or {}).get("id")
        )
        return NotificationResult(
            success=True,
            provider_message_id=str(message_id) if message_id else None,
        )
