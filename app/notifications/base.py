from __future__ import annotations

import json
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass


class NotificationError(RuntimeError):
    """Ошибка отправки сообщения провайдером."""


@dataclass
class NotificationResult:
    success: bool
    provider_message_id: str | None = None
    error: str | None = None


class NotificationProvider(ABC):
    """Единый интерфейс каналов уведомлений (SMS, MAX и т. д.)."""

    channel: str = ""
    display_name: str = ""

    @abstractmethod
    def send(self, recipient: str, message: str) -> NotificationResult:
        raise NotImplementedError


def post_json(
    url: str,
    payload: dict,
    headers: dict[str, str],
    timeout: int = 12,
) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise NotificationError(f"HTTP {exc.code}: {detail or exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise NotificationError(f"Нет связи с провайдером: {exc.reason}") from exc
    except TimeoutError as exc:
        raise NotificationError("Провайдер не ответил вовремя") from exc

    if not body:
        return {}
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        return {"raw": body}
