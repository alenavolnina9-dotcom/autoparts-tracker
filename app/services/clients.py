from __future__ import annotations

import sqlite3

from ..db import commit, execute, query_all, query_one
from ..utils import normalize_phone, phone_digits, utc_now_iso


class ClientError(ValueError):
    pass


def _clip(value: str | None, limit: int) -> str:
    return (value or "").strip()[:limit]


def _fallback_name(phone: str) -> str:
    return f"Клиент {phone}" if phone else "Клиент без имени"


def validate_client_form(form) -> tuple[dict, dict[str, str]]:
    errors: dict[str, str] = {}
    raw_phone = (form.get("phone") or form.get("client_phone") or "").strip()
    phone = ""
    if not raw_phone:
        errors["phone"] = "Укажите телефон клиента"
    else:
        try:
            phone = normalize_phone(raw_phone)
        except ValueError as exc:
            errors["phone"] = str(exc)

    full_name = _clip(form.get("full_name") or form.get("client_name"), 120)
    if not full_name and phone:
        full_name = _fallback_name(phone)

    data = {
        "full_name": full_name,
        "phone": phone,
        "vin": _clip(form.get("vin") or form.get("vehicle_vin"), 40).upper(),
        "car_body": _clip(form.get("car_body") or form.get("vehicle_body"), 80),
        "note": _clip(form.get("note") or form.get("client_note"), 2000),
    }
    return data, errors


def find_client_by_phone(phone: str):
    if not phone:
        return None
    return query_one(
        "SELECT * FROM clients WHERE phone = ?",
        (phone,),
    )


def get_client(client_id: int) -> dict | None:
    row = query_one("SELECT * FROM clients WHERE id = ?", (client_id,))
    if not row:
        return None
    client = dict(row)
    client["cars"] = client_cars(client_id)
    client["orders"] = client_orders(client_id)
    client["stats"] = client_stats(client_id)
    return client


def client_cars(client_id: int) -> list:
    return query_all(
        """
        SELECT * FROM client_cars
        WHERE client_id = ?
        ORDER BY created_at ASC, id ASC
        """,
        (client_id,),
    )


def get_client_car(client_id: int, car_id: int) -> dict | None:
    row = query_one(
        "SELECT * FROM client_cars WHERE id = ? AND client_id = ?",
        (car_id, client_id),
    )
    return dict(row) if row else None


def client_cars_index() -> dict[str, list[dict]]:
    """Автомобили всех клиентов для выбора в форме заказа."""
    cars: dict[str, list[dict]] = {}
    for row in query_all(
        "SELECT id, client_id, vin, car_body, model FROM client_cars "
        "ORDER BY created_at ASC, id ASC"
    ):
        cars.setdefault(str(row["client_id"]), []).append(
            {
                "id": row["id"],
                "vin": row["vin"] or "",
                "car_body": row["car_body"] or "",
                "model": row["model"] or "",
            }
        )
    return cars


def client_orders(client_id: int) -> list:
    return query_all(
        """
        SELECT o.*,
               (SELECT COUNT(*) FROM order_items i WHERE i.order_id = o.id) AS item_count,
               (SELECT GROUP_CONCAT(i.part_name, ', ')
                  FROM order_items i WHERE i.order_id = o.id) AS parts_summary
        FROM orders o
        WHERE o.client_id = ?
        ORDER BY o.created_at DESC, o.id DESC
        """,
        (client_id,),
    )


def client_stats(client_id: int) -> dict:
    row = query_one(
        """
        SELECT COUNT(*) AS orders_count,
               COALESCE(SUM(total_sum), 0) AS orders_sum,
               COALESCE(SUM(CASE WHEN debt > 0 THEN debt ELSE 0 END), 0) AS debt_sum,
               MAX(created_at) AS last_order_at
        FROM orders
        WHERE client_id = ?
        """,
        (client_id,),
    )
    return {
        "orders_count": int(row["orders_count"] or 0),
        "orders_sum": float(row["orders_sum"] or 0),
        "debt_sum": float(row["debt_sum"] or 0),
        "last_order_at": row["last_order_at"],
    }


def list_clients(query: str = "") -> list:
    where = ""
    params: list = []
    search = (query or "").strip()
    if search:
        pattern = f"%{search.casefold()}%"
        digits = phone_digits(search)
        clauses = [
            "casefold(c.full_name) LIKE ?",
            "casefold(c.vin) LIKE ?",
            "casefold(c.car_body) LIKE ?",
            "casefold(COALESCE(c.note, '')) LIKE ?",
        ]
        params.extend([pattern, pattern, pattern, pattern])
        if len(digits) >= 3:
            clauses.append("digits(c.phone) LIKE ?")
            params.append(f"%{digits}%")
        where = " WHERE " + " OR ".join(clauses)

    return query_all(
        f"""
        SELECT c.*,
               COUNT(o.id) AS orders_count,
               COALESCE(SUM(o.total_sum), 0) AS orders_sum,
               COALESCE(SUM(CASE WHEN o.debt > 0 THEN o.debt ELSE 0 END), 0) AS debt_sum,
               MAX(o.created_at) AS last_order_at
        FROM clients c
        LEFT JOIN orders o ON o.client_id = c.id
        {where}
        GROUP BY c.id
        ORDER BY casefold(c.full_name), c.id
        """,
        params,
    )


def client_options() -> list:
    return query_all(
        """
        SELECT id, full_name, phone, vin, car_body
        FROM clients
        ORDER BY casefold(full_name), id
        """
    )


def create_client(data: dict) -> int:
    now = utc_now_iso()
    try:
        client_id = execute(
            """
            INSERT INTO clients (full_name, phone, vin, car_body, note, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                data["full_name"],
                data["phone"],
                data.get("vin", ""),
                data.get("car_body", ""),
                data.get("note", ""),
                now,
            ),
        )
    except sqlite3.IntegrityError as exc:
        raise ClientError("Клиент с таким телефоном уже существует") from exc
    commit()
    return client_id


def update_client(client_id: int, data: dict) -> None:
    existing = query_one("SELECT id FROM clients WHERE id = ?", (client_id,))
    if not existing:
        raise ClientError("Клиент не найден")
    try:
        execute(
            """
            UPDATE clients
            SET full_name = ?, phone = ?, vin = ?, car_body = ?, note = ?
            WHERE id = ?
            """,
            (
                data["full_name"],
                data["phone"],
                data.get("vin", ""),
                data.get("car_body", ""),
                data.get("note", ""),
                client_id,
            ),
        )
    except sqlite3.IntegrityError as exc:
        raise ClientError("Клиент с таким телефоном уже существует") from exc
    commit()


def resolve_order_client(data: dict) -> dict:
    """Находит клиента по id/телефону или создаёт нового и возвращает его запись."""
    client_id = data.get("client_id")
    phone = data.get("client_phone") or ""
    full_name = data.get("client_name") or ""

    client = None
    if client_id:
        client = query_one("SELECT * FROM clients WHERE id = ?", (client_id,))
        if not client:
            raise ClientError("Выбранный клиент не найден")
    elif phone:
        client = find_client_by_phone(phone)

    if client:
        updates = {}
        if full_name and full_name != (client["full_name"] or ""):
            updates["full_name"] = full_name
        if phone and phone != (client["phone"] or ""):
            updates["phone"] = phone
        # Если выбран конкретный автомобиль из гаража, не перезаписываем
        # основной VIN/кузов клиента данными заказа.
        if not data.get("client_car_id"):
            if data.get("vehicle_vin") and data["vehicle_vin"] != (client["vin"] or ""):
                updates["vin"] = data["vehicle_vin"]
            if data.get("vehicle_body") and data["vehicle_body"] != (client["car_body"] or ""):
                updates["car_body"] = data["vehicle_body"]
        if updates:
            assignments = ", ".join(f"{key} = ?" for key in updates)
            try:
                execute(
                    f"UPDATE clients SET {assignments} WHERE id = ?",
                    [*updates.values(), client["id"]],
                )
                commit()
            except sqlite3.IntegrityError as exc:
                raise ClientError("Клиент с таким телефоном уже существует") from exc
            client = query_one("SELECT * FROM clients WHERE id = ?", (client["id"],))
        return dict(client)

    return dict(
        query_one(
            "SELECT * FROM clients WHERE id = ?",
            (
                create_client(
                    {
                        "full_name": full_name or _fallback_name(phone),
                        "phone": phone,
                        "vin": data.get("vehicle_vin", ""),
                        "car_body": data.get("vehicle_body", ""),
                        "note": "",
                    }
                ),
            ),
        )
    )


def add_client_car(client_id: int, vin: str, car_body: str, model: str = "") -> int:
    existing = query_one("SELECT id FROM clients WHERE id = ?", (client_id,))
    if not existing:
        raise ClientError("Клиент не найден")
    now = utc_now_iso()
    car_id = execute(
        """
        INSERT INTO client_cars (client_id, vin, car_body, model, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (client_id, _clip(vin, 40).upper(), _clip(car_body, 80), _clip(model, 120), now),
    )
    commit()
    return car_id


def delete_client_car(client_id: int, car_id: int) -> None:
    execute(
        "DELETE FROM client_cars WHERE id = ? AND client_id = ?",
        (car_id, client_id),
    )
    commit()
