from __future__ import annotations

from datetime import timedelta

from ..constants import (
    ARCHIVE_DAYS,
    ITEM_STATUS_CHOICES,
    ITEM_STATUS_LABELS,
    ITEM_STATUS_VALUES,
    ORDER_STATUS_CHOICES,
    ORDER_STATUS_VALUES,
    STATUS_ARRIVED,
    STATUS_CANCELLED,
    STATUS_CLASSES,
    STATUS_HANDED,
    STATUS_LABELS,
    STATUS_TRANSIT,
)
from ..db import commit, execute, query_all, query_one
from ..utils import (
    hours_ago_iso,
    local_date_bounds_utc,
    local_day_bounds_utc,
    local_week_start_utc,
    month_name_ru,
    normalize_phone,
    parse_iso_date,
    parse_money,
    parse_utc,
    phone_digits,
    to_local,
    utc_now,
    utc_now_iso,
)
from .clients import (
    ClientError,
    find_client_by_phone,
    get_client_car,
    resolve_order_client,
)
from .notifications import send_item_notification
from .settings import reminder_hours

ORDER_SELECT = """
    SELECT o.*,
           c.full_name AS client_full_name,
           c.phone AS client_phone_value,
           c.vin AS client_vin,
           c.car_body AS client_car_body,
           cc.vin AS selected_car_vin,
           cc.car_body AS selected_car_body,
           cc.model AS selected_car_model,
           creator.full_name AS creator_name,
           creator.username AS creator_username,
           updater.full_name AS updater_name,
           notifier.full_name AS notifier_name
    FROM orders o
    LEFT JOIN clients c ON c.id = o.client_id
    LEFT JOIN client_cars cc ON cc.id = o.client_car_id
    JOIN users creator ON creator.id = o.created_by
    LEFT JOIN users updater ON updater.id = o.updated_by
    LEFT JOIN users notifier ON notifier.id = o.notified_by
"""

SORT_OPTIONS = {
    "new": "o.created_at DESC, o.id DESC",
    "old": "o.created_at ASC, o.id ASC",
    "status": """
        CASE o.status
            WHEN 'in_transit' THEN 0
            WHEN 'arrived' THEN 1
            WHEN 'handed' THEN 2
            WHEN 'cancelled' THEN 3
            ELSE 4
        END ASC,
        o.created_at DESC
    """,
    "expected": "CASE WHEN o.expected_date IS NULL OR o.expected_date = '' THEN 1 ELSE 0 END, o.expected_date ASC, o.created_at DESC",
}


class OrderError(ValueError):
    pass


def _clip(value: str | None, limit: int) -> str:
    return (value or "").strip()[:limit]


def compute_order_status(statuses) -> str:
    """Статус заказа по приоритету: в пути → поступило → выдано."""
    active = [status for status in statuses if status != STATUS_CANCELLED]
    if not active:
        return STATUS_CANCELLED
    if STATUS_TRANSIT in active:
        return STATUS_TRANSIT
    if STATUS_ARRIVED in active:
        return STATUS_ARRIVED
    return STATUS_HANDED


def _payment_values(total: float, paid: float, fully_paid: bool) -> tuple[float, int, float]:
    total = round(float(total or 0), 2)
    paid = round(float(paid or 0), 2)
    fully = bool(fully_paid) or (total > 0 and paid + 0.005 >= total)
    if fully_paid:
        paid = total
    debt = round(total - paid, 2)
    return paid, 1 if fully else 0, debt


def archive_cutoff() -> str:
    return (utc_now() - timedelta(days=ARCHIVE_DAYS)).replace(tzinfo=None).isoformat()


def _is_archived(created_at: str | None) -> bool:
    parsed = parse_utc(created_at)
    if not parsed:
        return False
    return parsed < utc_now() - timedelta(days=ARCHIVE_DAYS)


def _parse_item_rows(form) -> tuple[list[dict], dict[str, str]]:
    errors: dict[str, str] = {}
    names = form.getlist("item_part_name")
    articles = form.getlist("item_part_article")
    quantities = form.getlist("item_quantity")
    prices = form.getlist("item_price")
    notes = form.getlist("item_note")
    ids = form.getlist("item_id")
    count = max(len(names), len(articles), len(quantities), len(prices), len(notes), len(ids))
    items: list[dict] = []

    def value(collection, index: int) -> str:
        return collection[index] if index < len(collection) else ""

    for index in range(count):
        name = _clip(value(names, index), 200)
        article = _clip(value(articles, index), 80)
        price_raw = value(prices, index)
        note = _clip(value(notes, index), 500)
        if not name and not article and not (price_raw or "").strip():
            continue

        quantity_raw = (value(quantities, index) or "").strip()
        quantity = 1 if not quantity_raw else 0
        if quantity_raw:
            try:
                quantity = int(quantity_raw)
                if quantity < 1:
                    raise ValueError
                if quantity > 9999:
                    errors[f"item_quantity_{index}"] = "Не больше 9 999"
                    quantity = 9999
            except (TypeError, ValueError):
                errors[f"item_quantity_{index}"] = "Целое число от 1"
                quantity = 1

        try:
            price = parse_money(price_raw, "Цена")
        except ValueError as exc:
            errors[f"item_price_{index}"] = str(exc).replace("Цена: ", "")
            price = 0.0

        item_id = None
        raw_id = value(ids, index).strip()
        if raw_id.isdigit():
            item_id = int(raw_id)

        items.append(
            {
                "id": item_id,
                "part_name": name,
                "part_article": article,
                "quantity": quantity,
                "price": round(price, 2),
                "line_total": round(price * quantity, 2),
                "note": note,
            }
        )

    if not items:
        errors["items"] = "Добавьте хотя бы одну позицию заказа"
    return items, errors


def validate_order_form(form) -> tuple[dict, dict[str, str]]:
    errors: dict[str, str] = {}

    client_id = None
    raw_client_id = (form.get("client_id") or "").strip()
    if raw_client_id.isdigit():
        client_id = int(raw_client_id)

    raw_phone = (form.get("client_phone") or "").strip()
    if not raw_phone and client_id:
        existing = query_one("SELECT phone FROM clients WHERE id = ?", (client_id,))
        if existing:
            raw_phone = existing["phone"]
    phone = ""
    if not raw_phone:
        errors["client_phone"] = "Укажите телефон клиента"
    else:
        try:
            phone = normalize_phone(raw_phone)
        except ValueError as exc:
            errors["client_phone"] = str(exc)

    client_name = _clip(form.get("client_name"), 120)
    vehicle_vin = _clip(form.get("vehicle_vin"), 40).upper()
    vehicle_body = _clip(form.get("vehicle_body"), 80)

    client_car_id = None
    raw_car_id = (form.get("client_car_id") or "").strip()
    if raw_car_id.isdigit():
        client_car_id = int(raw_car_id)
    if client_car_id:
        if not client_id:
            errors["client_car_id"] = "Сначала выберите клиента из базы"
            client_car_id = None
        else:
            car = get_client_car(client_id, client_car_id)
            if not car:
                errors["client_car_id"] = (
                    "Автомобиль не найден в гараже выбранного клиента"
                )
                client_car_id = None
            else:
                vehicle_vin = (car["vin"] or vehicle_vin).upper()
                vehicle_body = car["model"] or car["car_body"] or vehicle_body

    supplier = _clip(form.get("supplier"), 120)
    note = _clip(form.get("note"), 2000)

    try:
        expected_date = parse_iso_date(form.get("expected_date"))
    except ValueError:
        errors["expected_date"] = "Укажите корректную дату"
        expected_date = None

    try:
        paid_amount = parse_money(form.get("paid_amount"), "Внесено")
    except ValueError as exc:
        errors["paid_amount"] = str(exc).replace("Внесено: ", "")
        paid_amount = 0.0
    fully_paid = (form.get("is_fully_paid") or "").lower() in {"1", "on", "true", "yes"}

    items, item_errors = _parse_item_rows(form)
    errors.update(item_errors)

    data = {
        "client_id": client_id,
        "client_car_id": client_car_id,
        "client_phone": phone,
        "client_name": client_name,
        "vehicle_vin": vehicle_vin,
        "vehicle_body": vehicle_body,
        "supplier": supplier,
        "expected_date": expected_date,
        "note": note,
        "paid_amount": round(paid_amount, 2),
        "is_fully_paid": fully_paid,
        "items": items,
    }
    return data, errors


def _decorate_item(row) -> dict:
    item = dict(row)
    item["status_label"] = ITEM_STATUS_LABELS.get(item["status"], item["status"])
    item["status_class"] = STATUS_CLASSES.get(item["status"], f"status-{item['status']}")
    item["item_status_class"] = f"item-status-{item['status']}"
    item["is_pending_notification"] = bool(
        item["status"] == STATUS_ARRIVED and not item.get("notified_at")
    )
    return item


def _attach_items(orders: list[dict]) -> None:
    ids = [order["id"] for order in orders]
    grouped: dict[int, list[dict]] = {order_id: [] for order_id in ids}
    if ids:
        placeholders = ", ".join("?" for _ in ids)
        rows = query_all(
            f"""
            SELECT * FROM order_items
            WHERE order_id IN ({placeholders})
            ORDER BY order_id, position, id
            """,
            ids,
        )
        for row in rows:
            grouped.setdefault(row["order_id"], []).append(_decorate_item(row))
    for order in orders:
        order["items"] = grouped.get(order["id"], [])


def _decorate_order(order, items=None, cutoff: str | None = None) -> dict:
    if not isinstance(order, dict):
        order = dict(order)
    order["client_name"] = (
        order.get("client_full_name") or order.get("client_name") or ""
    )
    order["client_phone"] = (
        order.get("client_phone_value") or order.get("client_phone") or ""
    )
    order["vehicle_vin"] = order.get("vehicle_vin") or order.get("client_vin") or ""
    order["vehicle_body"] = (
        order.get("vehicle_body") or order.get("client_car_body") or ""
    )
    order["selected_car_vin"] = order.get("selected_car_vin") or ""
    order["selected_car_body"] = order.get("selected_car_body") or ""
    order["selected_car_model"] = order.get("selected_car_model") or ""
    order["has_selected_car"] = bool(order.get("client_car_id"))
    if items is None:
        items = order.get("items")
    if items is None:
        items = get_order_items(order["id"])
    order["items"] = items
    order["item_count"] = len(items)
    order["total_quantity"] = sum(int(item.get("quantity") or 0) for item in items)
    names = [item.get("part_name") or "" for item in items if item.get("part_name")]
    order["parts_summary"] = ", ".join(names[:3])
    if len(names) > 3:
        order["parts_summary"] += f" и ещё {len(names) - 3}"

    pending = [
        item
        for item in items
        if item["status"] == STATUS_ARRIVED and not item.get("notified_at")
    ]
    order["pending_items"] = pending
    order["awaiting_notification"] = bool(pending)
    order["attention_since"] = (
        min((item.get("status_changed_at") or "") for item in pending)
        if pending
        else None
    )
    if cutoff is None:
        cutoff = hours_ago_iso(reminder_hours())
    order["is_overdue"] = bool(order["attention_since"] and order["attention_since"] <= cutoff)
    order["is_archived"] = _is_archived(order.get("created_at"))
    order["status_label"] = STATUS_LABELS.get(order.get("status"), order.get("status"))
    order["debt"] = round(
        float(order.get("total_sum") or 0) - float(order.get("paid_amount") or 0), 2
    )
    return order


def get_order_items(order_id: int) -> list[dict]:
    rows = query_all(
        "SELECT * FROM order_items WHERE order_id = ? ORDER BY position, id",
        (order_id,),
    )
    return [_decorate_item(row) for row in rows]


def get_order_item(item_id: int) -> dict | None:
    row = query_one("SELECT * FROM order_items WHERE id = ?", (item_id,))
    return _decorate_item(row) if row else None


def get_order(order_id: int) -> dict | None:
    row = query_one(f"{ORDER_SELECT} WHERE o.id = ?", (order_id,))
    return _decorate_order(row) if row else None


def get_order_history(order_id: int) -> list:
    return query_all(
        """
        SELECT h.*, u.full_name AS user_name, u.role AS user_role,
               i.part_name AS item_name, i.part_article AS item_article
        FROM status_history h
        JOIN users u ON u.id = h.changed_by
        LEFT JOIN order_items i
               ON h.entity_type = 'item' AND i.id = h.entity_id
        WHERE (h.entity_type = 'order' AND h.entity_id = ?)
           OR (h.entity_type = 'item'
               AND h.entity_id IN (SELECT id FROM order_items WHERE order_id = ?))
        ORDER BY h.changed_at ASC, h.id ASC
        """,
        (order_id, order_id),
    )


def get_order_notifications(order_id: int) -> list:
    return query_all(
        """
        SELECT n.*, u.full_name AS user_name, i.part_name AS item_name
        FROM notifications n
        LEFT JOIN users u ON u.id = n.sent_by
        LEFT JOIN order_items i ON i.id = n.item_id
        WHERE n.order_id = ?
        ORDER BY n.created_at DESC, n.id DESC
        """,
        (order_id,),
    )


def _order_history(order_id: int, from_status: str | None, to_status: str, user_id: int, comment: str | None = None) -> None:
    execute(
        """
        INSERT INTO status_history
            (entity_type, entity_id, from_status, to_status, changed_by, changed_at, comment)
        VALUES ('order', ?, ?, ?, ?, ?, ?)
        """,
        (order_id, from_status, to_status, user_id, utc_now_iso(), comment),
    )


def _item_history(item_id: int, from_status: str | None, to_status: str, user_id: int, comment: str | None = None) -> None:
    execute(
        """
        INSERT INTO status_history
            (entity_type, entity_id, from_status, to_status, changed_by, changed_at, comment)
        VALUES ('item', ?, ?, ?, ?, ?, ?)
        """,
        (item_id, from_status, to_status, user_id, utc_now_iso(), comment),
    )


def create_order(data: dict, user_id: int) -> int:
    try:
        client = resolve_order_client(data)
    except ClientError as exc:
        raise OrderError(str(exc)) from exc

    items = data["items"]
    total = round(sum(item["line_total"] for item in items), 2)
    status = compute_order_status(item["status"] if "status" in item else STATUS_TRANSIT for item in items)
    paid, fully, debt = _payment_values(total, data["paid_amount"], data["is_fully_paid"])
    first = items[0]
    now = utc_now_iso()

    order_id = execute(
        """
        INSERT INTO orders (
            created_at, client_id, client_car_id, client_phone, client_name,
            vehicle_vin, vehicle_body,
            part_article, part_name, quantity, price, total_sum,
            paid_amount, is_fully_paid, debt,
            note, status, supplier, expected_date,
            status_changed_at, created_by, updated_at, updated_by
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            now,
            client["id"],
            data.get("client_car_id"),
            client["phone"],
            client["full_name"],
            data["vehicle_vin"],
            data["vehicle_body"],
            first["part_article"],
            first["part_name"],
            first["quantity"],
            first["price"],
            total,
            paid,
            fully,
            debt,
            data["note"],
            status,
            data["supplier"],
            data["expected_date"],
            now,
            user_id,
            now,
            user_id,
        ),
    )
    _order_history(order_id, None, status, user_id)

    for position, item in enumerate(items):
        item_id = execute(
            """
            INSERT INTO order_items (
                order_id, position, part_article, part_name, quantity, price,
                line_total, status, status_changed_at, note, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                order_id,
                position,
                item["part_article"],
                item["part_name"],
                item["quantity"],
                item["price"],
                item["line_total"],
                STATUS_TRANSIT,
                now,
                item["note"],
                now,
                now,
            ),
        )
        _item_history(item_id, None, STATUS_TRANSIT, user_id)
    commit()
    return order_id


def update_order(order_id: int, data: dict, user_id: int) -> None:
    order = query_one("SELECT * FROM orders WHERE id = ?", (order_id,))
    if not order:
        raise OrderError("Заказ не найден")
    try:
        client = resolve_order_client(data)
    except ClientError as exc:
        raise OrderError(str(exc)) from exc

    existing_ids = {
        row["id"]
        for row in query_all("SELECT id FROM order_items WHERE order_id = ?", (order_id,))
    }
    kept_ids: set[int] = set()
    now = utc_now_iso()
    items = data["items"]
    total = round(sum(item["line_total"] for item in items), 2)
    paid, fully, debt = _payment_values(total, data["paid_amount"], data["is_fully_paid"])
    first = items[0]

    execute(
        """
        UPDATE orders
        SET client_id = ?, client_car_id = ?, client_phone = ?, client_name = ?,
            vehicle_vin = ?, vehicle_body = ?,
            part_article = ?, part_name = ?, quantity = ?, price = ?,
            total_sum = ?, paid_amount = ?, is_fully_paid = ?, debt = ?,
            note = ?, supplier = ?, expected_date = ?,
            updated_at = ?, updated_by = ?
        WHERE id = ?
        """,
        (
            client["id"],
            data.get("client_car_id"),
            client["phone"],
            client["full_name"],
            data["vehicle_vin"],
            data["vehicle_body"],
            first["part_article"],
            first["part_name"],
            first["quantity"],
            first["price"],
            total,
            paid,
            fully,
            debt,
            data["note"],
            data["supplier"],
            data["expected_date"],
            now,
            user_id,
            order_id,
        ),
    )

    for position, item in enumerate(items):
        item_id = item.get("id")
        if item_id and item_id in existing_ids:
            kept_ids.add(item_id)
            execute(
                """
                UPDATE order_items
                SET position = ?, part_article = ?, part_name = ?, quantity = ?,
                    price = ?, line_total = ?, note = ?, updated_at = ?
                WHERE id = ? AND order_id = ?
                """,
                (
                    position,
                    item["part_article"],
                    item["part_name"],
                    item["quantity"],
                    item["price"],
                    item["line_total"],
                    item["note"],
                    now,
                    item_id,
                    order_id,
                ),
            )
        else:
            new_id = execute(
                """
                INSERT INTO order_items (
                    order_id, position, part_article, part_name, quantity, price,
                    line_total, status, status_changed_at, note, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    order_id,
                    position,
                    item["part_article"],
                    item["part_name"],
                    item["quantity"],
                    item["price"],
                    item["line_total"],
                    STATUS_TRANSIT,
                    now,
                    item["note"],
                    now,
                    now,
                ),
            )
            _item_history(new_id, None, STATUS_TRANSIT, user_id)

    for removed_id in existing_ids - kept_ids:
        execute("DELETE FROM notifications WHERE item_id = ?", (removed_id,))
        execute(
            "DELETE FROM status_history WHERE entity_type = 'item' AND entity_id = ?",
            (removed_id,),
        )
        execute("DELETE FROM order_items WHERE id = ? AND order_id = ?", (removed_id, order_id))

    recalculate_order(order_id, user_id=user_id, record_history=True)
    commit()


def recalculate_order(order_id: int, user_id: int | None = None, record_history: bool = False) -> tuple[str, float]:
    order = query_one("SELECT * FROM orders WHERE id = ?", (order_id,))
    if not order:
        raise OrderError("Заказ не найден")
    items = query_all("SELECT * FROM order_items WHERE order_id = ?", (order_id,))
    status = compute_order_status(row["status"] for row in items)
    total = round(sum(float(row["line_total"] or 0) for row in items), 2)
    paid, fully, debt = _payment_values(total, order["paid_amount"], bool(order["is_fully_paid"]))
    status_changed_at = (
        utc_now_iso()
        if order["status"] != status
        else (order["status_changed_at"] or utc_now_iso())
    )
    execute(
        """
        UPDATE orders
        SET status = ?, status_changed_at = ?,
            total_sum = ?, paid_amount = ?, is_fully_paid = ?, debt = ?
        WHERE id = ?
        """,
        (status, status_changed_at, total, paid, fully, debt, order_id),
    )
    if record_history and user_id and order["status"] != status:
        _order_history(order_id, order["status"], status, user_id)
    return status, total


def change_item_status(
    item_id: int,
    new_status: str,
    user_id: int,
    comment: str | None = None,
):
    item = query_one("SELECT * FROM order_items WHERE id = ?", (item_id,))
    if not item:
        raise OrderError("Позиция заказа не найдена")
    if new_status not in ITEM_STATUS_VALUES:
        raise OrderError("Некорректный статус позиции")
    if item["status"] == new_status:
        return False, get_order(item["order_id"]), None

    now = utc_now_iso()
    if new_status == STATUS_ARRIVED:
        execute(
            """
            UPDATE order_items
            SET status = ?, status_changed_at = ?, updated_at = ?,
                notified_at = NULL, notified_by = NULL, notification_channel = NULL,
                notification_status = NULL, notification_error = NULL
            WHERE id = ?
            """,
            (new_status, now, now, item_id),
        )
    else:
        execute(
            """
            UPDATE order_items
            SET status = ?, status_changed_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (new_status, now, now, item_id),
        )
    _item_history(item_id, item["status"], new_status, user_id, comment)
    recalculate_order(item["order_id"], user_id=user_id, record_history=True)
    commit()

    notification = None
    if new_status == STATUS_ARRIVED:
        notification = send_item_notification(item_id, user_id)
    return True, get_order(item["order_id"]), notification


def change_order_status(order_id: int, new_status: str, user_id: int, comment: str | None = None):
    """Совместимость: применяет статус ко всем неотменённым позициям заказа."""
    if new_status not in ITEM_STATUS_VALUES:
        raise OrderError("Некорректный статус")
    items = query_all(
        "SELECT id FROM order_items WHERE order_id = ? AND status != ?",
        (order_id, STATUS_CANCELLED),
    )
    results = [change_item_status(row["id"], new_status, user_id, comment) for row in items]
    notification = next((result[2] for result in results if result[2]), None)
    return bool(results), get_order(order_id), notification


def update_payment(
    order_id: int, paid_amount: float, is_fully_paid: bool, user_id: int
) -> None:
    order = query_one("SELECT total_sum FROM orders WHERE id = ?", (order_id,))
    if not order:
        raise OrderError("Заказ не найден")
    total = float(order["total_sum"] or 0)
    paid, fully, debt = _payment_values(total, paid_amount, is_fully_paid)
    execute(
        """
        UPDATE orders
        SET paid_amount = ?, is_fully_paid = ?, debt = ?,
            updated_at = ?, updated_by = ?
        WHERE id = ?
        """,
        (paid, fully, debt, utc_now_iso(), user_id, order_id),
    )
    commit()


def list_orders(
    *,
    status: str = "",
    item_status: str = "",
    query: str = "",
    sort: str = "new",
    attention: bool = False,
    tab: str = "active",
    date_from: str = "",
    date_to: str = "",
) -> dict:
    search = (query or "").strip()
    tab = tab if tab in {"active", "archive"} else "active"
    archive_mode = tab == "archive" and not attention

    # Область списка: архив/поиск/даты/очередь уведомлений.
    scope_where: list[str] = []
    scope_params: list = []
    if attention:
        scope_where.append(
            "EXISTS (SELECT 1 FROM order_items i WHERE i.order_id = o.id "
            "AND i.status = 'arrived' AND i.notified_at IS NULL)"
        )
    else:
        if archive_mode:
            scope_where.append("o.created_at < ?")
            scope_params.append(archive_cutoff())
        elif not search:
            scope_where.append("o.created_at >= ?")
            scope_params.append(archive_cutoff())

    start_utc, end_utc = local_date_bounds_utc(date_from, date_to)
    if start_utc:
        scope_where.append("o.created_at >= ?")
        scope_params.append(start_utc)
    if end_utc:
        scope_where.append("o.created_at < ?")
        scope_params.append(end_utc)

    if search:
        pattern = f"%{search.casefold()}%"
        clauses = [
            "casefold(COALESCE(c.full_name, '')) LIKE ?",
            "casefold(COALESCE(c.vin, '')) LIKE ?",
            "casefold(COALESCE(c.car_body, '')) LIKE ?",
            "casefold(COALESCE(o.client_name, '')) LIKE ?",
            "casefold(COALESCE(o.part_name, '')) LIKE ?",
            "casefold(COALESCE(o.part_article, '')) LIKE ?",
            "casefold(COALESCE(o.vehicle_vin, '')) LIKE ?",
            "casefold(COALESCE(o.vehicle_body, '')) LIKE ?",
        ]
        search_params: list = [pattern] * len(clauses)
        clauses.append(
            "EXISTS (SELECT 1 FROM order_items si WHERE si.order_id = o.id AND ("
            "casefold(si.part_name) LIKE ? OR casefold(si.part_article) LIKE ? "
            "OR casefold(COALESCE(si.note, '')) LIKE ?))"
        )
        search_params.extend([pattern, pattern, pattern])
        digits = phone_digits(search)
        if len(digits) >= 3:
            clauses.append("digits(COALESCE(c.phone, o.client_phone)) LIKE ?")
            search_params.append(f"%{digits}%")
        order_number = search.lstrip("# ").strip()
        if order_number.isdigit():
            clauses.append("CAST(o.id AS TEXT) = ?")
            search_params.append(order_number)
        scope_where.append("(" + " OR ".join(clauses) + ")")
        scope_params.extend(search_params)

    where = list(scope_where)
    params = list(scope_params)
    if status in ORDER_STATUS_VALUES:
        where.append("o.status = ?")
        params.append(status)
    if item_status in ITEM_STATUS_VALUES:
        where.append(
            "EXISTS (SELECT 1 FROM order_items i WHERE i.order_id = o.id AND i.status = ?)"
        )
        params.append(item_status)

    where_sql = (" WHERE " + " AND ".join(where)) if where else ""
    scope_sql = (" WHERE " + " AND ".join(scope_where)) if scope_where else ""
    order_by = SORT_OPTIONS.get(sort, SORT_OPTIONS["new"])
    rows = query_all(
        f"{ORDER_SELECT}{where_sql} ORDER BY {order_by}",
        params,
    )
    orders = [dict(row) for row in rows]
    _attach_items(orders)
    cutoff = hours_ago_iso(reminder_hours())
    orders = [_decorate_order(order, order["items"], cutoff) for order in orders]

    # Счётчики для вкладок считаем в той же области, но без фильтра по статусу.
    counts = {value: 0 for value in ORDER_STATUS_VALUES}
    for row in query_all(
        f"""
        SELECT o.status, COUNT(*) AS n
        FROM orders o LEFT JOIN clients c ON c.id = o.client_id
        {scope_sql}
        GROUP BY o.status
        """,
        scope_params,
    ):
        counts[row["status"]] = int(row["n"])

    item_status_counts = {value: 0 for value in ITEM_STATUS_VALUES}
    for row in query_all(
        f"""
        SELECT i.status, COUNT(DISTINCT o.id) AS n
        FROM orders o
        LEFT JOIN clients c ON c.id = o.client_id
        JOIN order_items i ON i.order_id = o.id
        {scope_sql}
        GROUP BY i.status
        """,
        scope_params,
    ):
        item_status_counts[row["status"]] = int(row["n"])

    return {
        "orders": orders,
        "groups": group_orders(orders, sort),
        "total": len(orders),
        "status": status if status in ORDER_STATUS_VALUES else "",
        "item_status": item_status if item_status in ITEM_STATUS_VALUES else "",
        "query": search,
        "sort": sort if sort in SORT_OPTIONS else "new",
        "attention": attention,
        "tab": tab,
        "archive_mode": archive_mode,
        "date_from": date_from or "",
        "date_to": date_to or "",
        "counts": counts,
        "item_status_counts": item_status_counts,
        "counts_total": sum(counts.values()),
    }


def group_orders(orders: list[dict], sort: str = "new") -> list[dict]:
    years: dict[int, dict[int, list[dict]]] = {}
    for order in orders:
        local = to_local(order.get("created_at"))
        if not local:
            continue
        years.setdefault(local.year, {}).setdefault(local.month, []).append(order)

    reverse = sort != "old"
    groups: list[dict] = []
    for year in sorted(years, reverse=reverse):
        months = []
        for month in sorted(years[year], reverse=reverse):
            months.append(
                {
                    "month": month,
                    "label": month_name_ru(month),
                    "orders": years[year][month],
                    "count": len(years[year][month]),
                }
            )
        groups.append(
            {
                "year": year,
                "months": months,
                "count": sum(month["count"] for month in months),
            }
        )
    return groups


def attention_counts() -> dict:
    cutoff = hours_ago_iso(reminder_hours())
    row = query_one(
        """
        SELECT COUNT(DISTINCT o.id) AS total,
               COUNT(DISTINCT CASE WHEN i.status_changed_at <= ? THEN o.id END) AS overdue,
               COUNT(*) AS items
        FROM orders o
        JOIN order_items i ON i.order_id = o.id
        WHERE i.status = 'arrived' AND i.notified_at IS NULL
        """,
        (cutoff,),
    )
    return {
        "total": int(row["total"] or 0),
        "overdue": int(row["overdue"] or 0),
        "items": int(row["items"] or 0),
    }


def attention_orders(limit: int = 8) -> list:
    rows = query_all(
        f"""
        {ORDER_SELECT}
        WHERE EXISTS (
            SELECT 1 FROM order_items i
            WHERE i.order_id = o.id AND i.status = 'arrived' AND i.notified_at IS NULL
        )
        ORDER BY (
            SELECT MIN(i.status_changed_at) FROM order_items i
            WHERE i.order_id = o.id AND i.status = 'arrived' AND i.notified_at IS NULL
        ) ASC
        LIMIT ?
        """,
        (limit,),
    )
    orders = [dict(row) for row in rows]
    _attach_items(orders)
    cutoff = hours_ago_iso(reminder_hours())
    return [_decorate_order(order, order["items"], cutoff) for order in orders]


def nav_counts() -> dict:
    cutoff = archive_cutoff()
    active = query_one(
        "SELECT COUNT(*) AS n FROM orders WHERE created_at >= ?", (cutoff,)
    )["n"]
    archive = query_one(
        "SELECT COUNT(*) AS n FROM orders WHERE created_at < ?", (cutoff,)
    )["n"]
    clients = query_one("SELECT COUNT(*) AS n FROM clients")["n"]
    return {
        "active": int(active),
        "archive": int(archive),
        "clients": int(clients),
    }


def dashboard_data() -> dict:
    today_start, today_end = local_day_bounds_utc()
    week_start = local_week_start_utc()
    status_counts = {value: 0 for value, _ in ORDER_STATUS_CHOICES}
    for row in query_all("SELECT status, COUNT(*) AS n FROM orders GROUP BY status"):
        status_counts[row["status"]] = row["n"]

    today = query_one(
        "SELECT COUNT(*) AS n FROM orders WHERE created_at >= ? AND created_at < ?",
        (today_start, today_end),
    )["n"]
    week = query_one(
        "SELECT COUNT(*) AS n FROM orders WHERE created_at >= ?", (week_start,)
    )["n"]
    failed = query_one(
        """
        SELECT COUNT(*) AS n FROM order_items
        WHERE status = 'arrived' AND notified_at IS NULL
          AND notification_status = 'failed'
        """
    )["n"]
    total = query_one("SELECT COUNT(*) AS n FROM orders")["n"]
    debt = query_one(
        "SELECT COALESCE(SUM(CASE WHEN debt > 0 THEN debt ELSE 0 END), 0) AS n FROM orders"
    )["n"]
    latest = query_all(
        f"{ORDER_SELECT} WHERE o.created_at >= ? ORDER BY o.created_at DESC, o.id DESC LIMIT 6",
        (archive_cutoff(),),
    )
    latest_orders = [dict(row) for row in latest]
    _attach_items(latest_orders)
    cutoff = hours_ago_iso(reminder_hours())
    return {
        "status_counts": status_counts,
        "today": int(today),
        "week": int(week),
        "failed": int(failed),
        "total": int(total),
        "debt_total": float(debt or 0),
        "attention": attention_counts(),
        "attention_orders": attention_orders(5),
        "latest_orders": [_decorate_order(row, row["items"], cutoff) for row in latest_orders],
        "status_labels": STATUS_LABELS,
        "item_statuses": ITEM_STATUS_CHOICES,
        "item_status_labels": ITEM_STATUS_LABELS,
    }
