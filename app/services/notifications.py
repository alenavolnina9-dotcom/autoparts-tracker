from __future__ import annotations

import logging
from dataclasses import dataclass

from flask import current_app

from ..constants import NOTIFICATION_CHANNEL_LABELS, STATUS_ARRIVED
from ..db import commit, execute, query_all, query_one
from ..notifications.base import NotificationError
from ..notifications.factory import create_notification_provider
from ..utils import format_phone, utc_now_iso
from .settings import get_settings

logger = logging.getLogger(__name__)


@dataclass
class NotificationSendResult:
    success: bool
    channel: str
    message: str
    error: str | None = None
    provider_message_id: str | None = None

    @property
    def channel_label(self) -> str:
        return NOTIFICATION_CHANNEL_LABELS.get(self.channel, self.channel.upper())


def render_notification_message(template: str, values: dict[str, str]) -> str:
    message = template
    for key, value in values.items():
        message = message.replace("{" + key + "}", str(value))
    return message.strip()


def build_notification_message(order, settings: dict[str, str], item=None) -> str:
    source = item if item is not None else order
    client_name = (
        order.get("client_full_name")
        or order.get("client_name")
        or order.get("display_client_name")
        or "клиент"
    )
    values = {
        "client_name": str(client_name).strip(),
        "part_name": (source.get("part_name") or "запчасть").strip(),
        "article": (source.get("part_article") or "—").strip(),
        "quantity": str(source.get("quantity", 1)),
        "order_id": str(order.get("id")),
        "store_name": settings.get("store_name", "АвтоДеталь"),
        "store_phone": settings.get("store_phone", ""),
    }
    template = settings.get("notification_template") or (
        "Здравствуйте, {client_name}! Заказ №{order_id}: "
        "«{part_name}» прибыл в магазин. {store_name}"
    )
    return render_notification_message(template, values)


def sample_notification_message(template: str) -> str:
    return render_notification_message(
        template,
        {
            "client_name": "Иван",
            "part_name": "Колодки тормозные",
            "article": "04465-33450",
            "quantity": "2",
            "order_id": "1042",
            "store_name": "АвтоДеталь",
            "store_phone": "+7 (495) 120-45-45",
        },
    )


def _load_item(item_id: int):
    row = query_one(
        """
        SELECT i.*, o.id AS order_id, o.created_by,
               COALESCE(c.full_name, o.client_name) AS client_full_name,
               COALESCE(c.phone, o.client_phone) AS client_phone_value
        FROM order_items i
        JOIN orders o ON o.id = i.order_id
        LEFT JOIN clients c ON c.id = o.client_id
        WHERE i.id = ?
        """,
        (item_id,),
    )
    return dict(row) if row else None


def _load_order(order_id: int):
    row = query_one(
        """
        SELECT o.*,
               COALESCE(c.full_name, o.client_name) AS client_full_name,
               COALESCE(c.phone, o.client_phone) AS client_phone_value
        FROM orders o
        LEFT JOIN clients c ON c.id = o.client_id
        WHERE o.id = ?
        """,
        (order_id,),
    )
    return dict(row) if row else None


def _mark_order_notification_state(order_id: int, channel: str, status: str, error: str | None, user_id: int):
    pending = query_one(
        """
        SELECT COUNT(*) AS n FROM order_items
        WHERE order_id = ? AND status = ? AND notified_at IS NULL
        """,
        (order_id, STATUS_ARRIVED),
    )["n"]
    now = utc_now_iso()
    if pending:
        execute(
            """
            UPDATE orders
            SET notification_channel = ?, notification_status = ?,
                notification_error = ?, notified_at = NULL, notified_by = NULL
            WHERE id = ?
            """,
            (channel, status, error, order_id),
        )
    else:
        execute(
            """
            UPDATE orders
            SET notification_channel = ?, notification_status = ?,
                notification_error = ?, notified_at = ?, notified_by = ?
            WHERE id = ?
            """,
            (channel, status, error, now if status == "sent" else None, user_id, order_id),
        )


def send_item_notification(item_id: int, user_id: int) -> NotificationSendResult:
    item = _load_item(item_id)
    if not item:
        raise ValueError("Позиция заказа не найдена")
    order = _load_order(item["order_id"])
    if not order:
        raise ValueError("Заказ не найден")

    settings = get_settings()
    channel = settings.get("notification_channel", "sms").lower()
    message = build_notification_message(order, settings, item)
    recipient = order["client_phone_value"] or order["client_phone"]
    now = utc_now_iso()
    attempt_row = query_one(
        "SELECT COUNT(*) AS n FROM notifications WHERE item_id = ?",
        (item_id,),
    )
    attempt = int(attempt_row["n"] if attempt_row else 0) + 1

    try:
        if current_app.config.get("NOTIFICATION_FORCE_FAILURE"):
            raise NotificationError(
                "Тестовая ошибка отправки (NOTIFICATION_FORCE_FAILURE=1)"
            )
        provider = create_notification_provider(channel)
        result = provider.send(recipient, message)
        if not result.success:
            raise NotificationError(result.error or "Провайдер отклонил сообщение")
    except Exception as exc:  # провайдер не должен ломать смену статуса
        error = str(exc)[:500]
        logger.warning("Notification failed for item %s: %s", item_id, error)
        execute(
            """
            INSERT INTO notifications
                (order_id, item_id, channel, recipient, message, status, error,
                 provider_message_id, attempt, created_at, sent_by)
            VALUES (?, ?, ?, ?, ?, 'failed', ?, NULL, ?, ?, ?)
            """,
            (
                order["id"],
                item_id,
                channel,
                recipient,
                message,
                error,
                attempt,
                now,
                user_id,
            ),
        )
        execute(
            """
            UPDATE order_items
            SET notification_channel = ?, notification_status = 'failed',
                notification_error = ?
            WHERE id = ?
            """,
            (channel, error, item_id),
        )
        _mark_order_notification_state(order["id"], channel, "failed", error, user_id)
        commit()
        return NotificationSendResult(
            success=False,
            channel=channel,
            message=message,
            error=error,
        )

    execute(
        """
        INSERT INTO notifications
            (order_id, item_id, channel, recipient, message, status, error,
             provider_message_id, attempt, created_at, sent_by)
        VALUES (?, ?, ?, ?, ?, 'sent', NULL, ?, ?, ?, ?)
        """,
        (
            order["id"],
            item_id,
            channel,
            recipient,
            message,
            result.provider_message_id,
            attempt,
            now,
            user_id,
        ),
    )
    execute(
        """
        UPDATE order_items
        SET notified_at = ?, notified_by = ?, notification_channel = ?,
            notification_status = 'sent', notification_error = NULL
        WHERE id = ?
        """,
        (now, user_id, channel, item_id),
    )
    _mark_order_notification_state(order["id"], channel, "sent", None, user_id)
    commit()
    logger.info(
        "Notification sent for item %s (order %s) via %s to %s",
        item_id,
        order["id"],
        channel,
        format_phone(recipient),
    )
    return NotificationSendResult(
        success=True,
        channel=channel,
        message=message,
        provider_message_id=result.provider_message_id,
    )


def send_order_notifications(order_id: int, user_id: int) -> list[NotificationSendResult]:
    """Отправляет уведомления по всем прибывшим и ещё не оповещённым позициям."""
    items = query_all(
        """
        SELECT id FROM order_items
        WHERE order_id = ? AND status = ? AND notified_at IS NULL
        ORDER BY position, id
        """,
        (order_id, STATUS_ARRIVED),
    )
    results: list[NotificationSendResult] = []
    for item in items:
        results.append(send_item_notification(item["id"], user_id))
    return results


def send_order_notification(order_id: int, user_id: int) -> NotificationSendResult | None:
    """Совместимость со старым кодом: отправляет уведомление по первой позиции."""
    results = send_order_notifications(order_id, user_id)
    return results[0] if results else None
