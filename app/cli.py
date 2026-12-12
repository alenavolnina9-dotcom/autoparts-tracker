from __future__ import annotations

import random
from datetime import timedelta

import click
from flask import current_app
from flask.cli import with_appcontext

from .constants import ROLE_ADMIN, ROLE_MANAGER
from .db import commit, execute, query_all, query_one
from .services.orders import create_order
from .services.users import UserError, create_user, set_password
from .utils import utc_now, utc_now_iso


def register_cli(app) -> None:
    @app.cli.command("create-user")
    @click.option("--username", prompt="Логин")
    @click.option("--full-name", prompt="Имя сотрудника")
    @click.option(
        "--role",
        type=click.Choice([ROLE_MANAGER, ROLE_ADMIN]),
        default=ROLE_MANAGER,
        prompt="Роль",
    )
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    @with_appcontext
    def create_user_command(username: str, full_name: str, role: str, password: str):
        """Создать менеджера или администратора."""
        try:
            user_id = create_user(username, password, full_name, role)
        except UserError as exc:
            raise click.ClickException(str(exc)) from exc
        click.echo(f"Пользователь создан: #{user_id} {username} ({role})")

    @app.cli.command("set-password")
    @click.argument("username")
    @with_appcontext
    def set_password_command(username: str):
        """Сменить пароль пользователя."""
        user = query_one("SELECT id FROM users WHERE username = ? COLLATE NOCASE", (username,))
        if not user:
            raise click.ClickException("Пользователь не найден")
        password = click.prompt("Новый пароль", hide_input=True, confirmation_prompt=True)
        try:
            set_password(user["id"], password)
        except UserError as exc:
            raise click.ClickException(str(exc)) from exc
        click.echo(f"Пароль пользователя {username} изменён.")

    @app.cli.command("list-users")
    @with_appcontext
    def list_users_command():
        """Показать пользователей."""
        for user in query_all(
            "SELECT id, username, full_name, role, is_active FROM users ORDER BY id"
        ):
            state = "активен" if user["is_active"] else "отключён"
            click.echo(
                f"#{user['id']:<3} {user['username']:<18} "
                f"{user['full_name']:<28} {user['role']:<8} {state}"
            )

    @app.cli.command("seed-demo")
    @with_appcontext
    def seed_demo_command():
        """Добавить демонстрационные заказы (для показа интерфейса)."""
        manager = query_one(
            "SELECT id FROM users WHERE role = 'manager' AND is_active = 1 ORDER BY id LIMIT 1"
        )
        if not manager:
            raise click.ClickException("Сначала создайте менеджера")
        if query_one("SELECT COUNT(*) AS n FROM orders")["n"] > 0:
            raise click.ClickException("В базе уже есть заказы — демо-данные не добавлены")

        samples = [
            ("+7 (926) 114-72-30", "Игорь Лебедев", [("04465-33450", "Колодки тормозные передние Toyota", 1, 4250)], "in_transit", "ЕвроАвто", 2, "Клиент просил позвонить после 18:00", 0),
            ("+7 (903) 880-12-45", "Мария Орлова", [("BP-9237", "Фильтр масляный Bosch", 2, 890), ("BP-9240", "Фильтр воздушный Bosch", 1, 1150)], "in_transit", "АвтоПартс", 1, "", 1),
            ("+7 (985) 761-02-18", "Дмитрий Волков", [("8K0-615-301-A", "Диск тормозной Audi A4", 2, 7850)], "in_transit", "Немецкий дом", 4, "Нужна доставка в сервис", 0),
            ("+7 (916) 240-55-77", "Елена Крылова", [("2110-3707010", "Аккумулятор 60Ah Lada", 1, 6300)], "arrived", "Аккум-Центр", None, "Позвонить сразу, как прибудет", 0),
            ("+7 (925) 330-91-06", "", [("FR-7G9", "Свечи зажигания Ford Focus", 4, 650)], "handed", "Форд-Сервис", None, "", 0),
            ("+7 (909) 154-88-20", "Алексей Гордеев", [("3130-3414010", "Тяга рулевая ВАЗ 2110", 1, 1950)], "cancelled", "", None, "Клиент передумал", 0),
            ("+7 (977) 603-44-12", "Ольга Соколова", [("5Q0-407-271", "Ступица передняя Volkswagen", 1, 11200)], "arrived", "VAG Parts", None, "Клиент ждёт срочно", 0),
            ("+7 (962) 118-37-90", "Роман Павлов", [("KIA-26300", "Фильтр АКПП Kia Sportage", 1, 3400)], "in_transit", "Корея-Моторс", 3, "", 0),
        ]
        now = utc_now()
        created = []
        for idx, sample in enumerate(samples):
            phone, name, items, status, supplier, expected_days, note, paid_extra = sample
            order_id = create_order(
                {
                    "client_phone": phone,
                    "client_name": name,
                    "items": [
                        {
                            "part_article": article,
                            "part_name": part,
                            "quantity": quantity,
                            "price": float(price),
                            "line_total": float(price * quantity),
                            "note": "",
                        }
                        for article, part, quantity, price in items
                    ],
                    "note": note,
                    "supplier": supplier,
                    "expected_date": (now.date() + timedelta(days=expected_days)).isoformat()
                    if expected_days
                    else None,
                    "paid_amount": float(paid_extra),
                    "is_fully_paid": False,
                },
                manager["id"],
            )
            item_rows = query_all(
                "SELECT id FROM order_items WHERE order_id = ?", (order_id,)
            )
            changed_at = (now - timedelta(hours=idx * 6 + 1)).isoformat()
            for position, row in enumerate(item_rows):
                item_status = status
                # В одном демо-заказе покажем разные статусы позиций.
                if idx == 1 and position == 1:
                    item_status = "arrived"
                execute(
                    "UPDATE order_items SET status = ?, status_changed_at = ? WHERE id = ?",
                    (item_status, changed_at, row["id"]),
                )
                execute(
                    """
                    INSERT INTO status_history
                        (entity_type, entity_id, from_status, to_status, changed_by, changed_at)
                    VALUES ('item', ?, 'in_transit', ?, ?, ?)
                    """,
                    (row["id"], item_status, manager["id"], changed_at),
                )
            from .services.orders import recalculate_order

            recalculate_order(order_id, user_id=manager["id"], record_history=True)
            execute(
                "UPDATE orders SET created_at = ?, updated_at = ? WHERE id = ?",
                (
                    (now - timedelta(days=idx % 4, hours=idx + 1)).isoformat(),
                    (now - timedelta(hours=idx)).isoformat(),
                    order_id,
                ),
            )
            created.append(order_id)

        commit()
        click.echo(f"Добавлено демонстрационных заказов: {len(created)}")
