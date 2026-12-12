from __future__ import annotations

import contextlib
import os
import re
import sqlite3
import tempfile
import unittest

from app import create_app


class AutoPartsAppTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(prefix="autoparts_tests_")
        self.database = os.path.join(self.temp_dir.name, "test.sqlite3")
        self.app = create_app(
            {
                "TESTING": True,
                "DATABASE": self.database,
                "SECRET_KEY": "test-secret",
                "SEED_DEFAULT_USERS": True,
                "SEED_ADMIN_PASSWORD": "admin123",
                "SEED_MANAGER_PASSWORD": "manager123",
                "CSRF_ENABLED": True,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    # ------------------------------------------------------------------ utils
    @staticmethod
    def csrf(response) -> str:
        html = response.get_data(as_text=True)
        match = re.search(r'name="_csrf_token" value="([^"]+)"', html)
        if not match:
            raise AssertionError("CSRF token not found")
        return match.group(1)

    def login(self, username: str = "manager", password: str = "manager123"):
        response = self.client.get("/auth/login")
        return self.client.post(
            "/auth/login",
            data={
                "_csrf_token": self.csrf(response),
                "username": username,
                "password": password,
            },
            follow_redirects=True,
        )

    def token(self, path: str) -> str:
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        return self.csrf(response)

    def create_order(
        self,
        *,
        phone: str = "+7 (999) 123-45-67",
        name: str = "Тест Клиент",
        vin: str = "",
        body: str = "",
        items: list[tuple[str, str, str, str]] | None = None,
        paid: str = "0",
        fully: bool = False,
        note: str = "Позвонить после обеда",
    ) -> int:
        items = items or [("Тестовая деталь", "ABC-1", "2", "1000")]
        data = {
            "_csrf_token": self.token("/orders/new"),
            "client_phone": phone,
            "client_name": name,
            "vehicle_vin": vin,
            "vehicle_body": body,
            "supplier": "Тестовый поставщик",
            "expected_date": "",
            "note": note,
            "paid_amount": paid,
        }
        if fully:
            data["is_fully_paid"] = "1"
        # Flask test client requires lists for repeated fields.
        for field, values in (
            ("item_part_name", [row[0] for row in items]),
            ("item_part_article", [row[1] for row in items]),
            ("item_quantity", [row[2] for row in items]),
            ("item_price", [row[3] for row in items]),
            ("item_note", ["" for _ in items]),
            ("item_id", ["" for _ in items]),
        ):
            data[field] = values
        response = self.client.post("/orders/new", data=data, follow_redirects=True)
        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200, html[:2000])
        for part_name, *_ in items:
            self.assertIn(part_name, html)
        match = re.search(r"/orders/(\d+)/edit", html)
        self.assertIsNotNone(match)
        return int(match.group(1))

    def item_ids(self, order_id: int) -> list[int]:
        with contextlib.closing(sqlite3.connect(self.database)) as connection:
            rows = connection.execute(
                "SELECT id FROM order_items WHERE order_id = ? ORDER BY position, id",
                (order_id,),
            ).fetchall()
        return [row[0] for row in rows]

    def change_item(self, order_id: int, item_id: int, status: str):
        return self.client.post(
            f"/orders/{order_id}/items/{item_id}/status",
            data={
                "_csrf_token": self.token(f"/orders/{order_id}"),
                "status": status,
            },
            follow_redirects=True,
        )

    # ------------------------------------------------------------------- tests
    def test_login_dashboard_and_role_protection(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/auth/login", response.headers["Location"])

        response = self.login()
        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Сводка", html)
        self.assertIn("Анна", html)
        self.assertIn("Активные заказы", html)
        self.assertIn("Клиенты", html)
        self.assertIn("Архив", html)
        self.assertIn("nav-chip-green", html)
        self.assertIn("nav-chip-orange", html)

        response = self.client.get("/admin/users")
        self.assertEqual(response.status_code, 403)
        self.assertIn("Недостаточно прав", response.get_data(as_text=True))

        self.client.post(
            "/auth/logout",
            data={"_csrf_token": self.csrf(response)},
            follow_redirects=True,
        )
        response = self.login("admin", "admin123")
        self.assertIn("Сотрудники", self.client.get("/admin/users").get_data(as_text=True))
        self.assertIn("Уведомления", self.client.get("/admin/settings").get_data(as_text=True))

    def test_multi_item_statuses_and_computed_order_status(self):
        self.login()
        order_id = self.create_order(
            items=[
                ("Колодки передние", "PAD-1", "2", "1000"),
                ("Фильтр масляный", "OIL-2", "1", "500"),
            ]
        )
        first, second = self.item_ids(order_id)

        html = self.client.get(f"/orders/{order_id}").get_data(as_text=True)
        self.assertIn("Колодки передние", html)
        self.assertIn("Фильтр масляный", html)
        self.assertIn("2 500 ₽", html)
        self.assertIn("2 позиции", html)
        self.assertIn("item-status-in_transit", html)

        # Одна позиция поступила — заказ всё ещё «В пути», потому что вторая едет.
        response = self.change_item(order_id, first, "arrived")
        html = response.get_data(as_text=True)
        self.assertIn("Клиент уведомлён", html)
        self.assertIn("В пути", html)  # статус оставшейся позиции/заказа
        with contextlib.closing(sqlite3.connect(self.database)) as connection:
            self.assertEqual(
                connection.execute("SELECT status FROM orders WHERE id = ?", (order_id,)).fetchone()[0],
                "in_transit",
            )

        # Вторая тоже поступила — статус заказа «Поступило».
        response = self.change_item(order_id, second, "arrived")
        self.assertIn("Поступило", response.get_data(as_text=True))
        with contextlib.closing(sqlite3.connect(self.database)) as connection:
            self.assertEqual(
                connection.execute("SELECT status FROM orders WHERE id = ?", (order_id,)).fetchone()[0],
                "arrived",
            )

        # Выдаём первую — заказ остаётся «Поступило», пока вторая не выдана.
        self.change_item(order_id, first, "handed")
        with contextlib.closing(sqlite3.connect(self.database)) as connection:
            self.assertEqual(
                connection.execute("SELECT status FROM orders WHERE id = ?", (order_id,)).fetchone()[0],
                "arrived",
            )

        # Выдаём вторую — все позиции выданы, заказ «Выдано».
        response = self.change_item(order_id, second, "handed")
        html = response.get_data(as_text=True)
        self.assertIn("Выдано", html)
        self.assertIn("item-status-handed", html)
        with contextlib.closing(sqlite3.connect(self.database)) as connection:
            statuses = [
                row[0]
                for row in connection.execute(
                    "SELECT status FROM order_items WHERE order_id = ? ORDER BY position", (order_id,)
                )
            ]
            self.assertEqual(statuses, ["handed", "handed"])
            self.assertEqual(
                connection.execute("SELECT status FROM orders WHERE id = ?", (order_id,)).fetchone()[0],
                "handed",
            )

        # Отмена всех позиций даёт статус «Отменено» и зачёркивание в карточке.
        self.change_item(order_id, first, "cancelled")
        response = self.change_item(order_id, second, "cancelled")
        html = response.get_data(as_text=True)
        self.assertIn("Отменено", html)
        self.assertIn("item-status-cancelled", html)

    def test_payment_tracking_and_debt(self):
        self.login()
        order_id = self.create_order(
            items=[("Деталь", "ART-1", "2", "1000")], paid="500"
        )
        html = self.client.get(f"/orders/{order_id}").get_data(as_text=True)
        self.assertIn("Итого", html)
        self.assertIn("Долг", html)
        self.assertIn("1 500 ₽", html)  # 2000 - 500

        token = self.token(f"/orders/{order_id}")
        response = self.client.post(
            f"/orders/{order_id}/payment",
            data={"_csrf_token": token, "paid_amount": "2000"},
            follow_redirects=True,
        )
        html = response.get_data(as_text=True)
        self.assertIn("Оплата обновлена", html)
        self.assertIn("оплачен", html)
        with contextlib.closing(sqlite3.connect(self.database)) as connection:
            paid, fully, debt = connection.execute(
                "SELECT paid_amount, is_fully_paid, debt FROM orders WHERE id = ?", (order_id,)
            ).fetchone()
        self.assertEqual(paid, 2000)
        self.assertEqual(fully, 1)
        self.assertEqual(debt, 0)

        # Галочка «Оплачено полностью» без суммы закрывает долг.
        token = self.token(f"/orders/{order_id}")
        self.client.post(
            f"/orders/{order_id}/payment",
            data={"_csrf_token": token, "paid_amount": "0", "is_fully_paid": "1"},
            follow_redirects=True,
        )
        with contextlib.closing(sqlite3.connect(self.database)) as connection:
            paid, fully, debt = connection.execute(
                "SELECT paid_amount, is_fully_paid, debt FROM orders WHERE id = ?", (order_id,)
            ).fetchone()
        self.assertEqual((paid, fully, debt), (2000, 1, 0))

        # Частичная оплата снимает признак полной оплаты и снова показывает долг.
        token = self.token(f"/orders/{order_id}")
        response = self.client.post(
            f"/orders/{order_id}/payment",
            data={"_csrf_token": token, "paid_amount": "700"},
            follow_redirects=True,
        )
        self.assertIn("1 300 ₽", response.get_data(as_text=True))
        with contextlib.closing(sqlite3.connect(self.database)) as connection:
            paid, fully, debt = connection.execute(
                "SELECT paid_amount, is_fully_paid, debt FROM orders WHERE id = ?", (order_id,)
            ).fetchone()
        self.assertEqual((paid, fully, debt), (700, 0, 1300))

    def test_clients_database_and_card(self):
        self.login()
        order_id = self.create_order(
            phone="+7 (926) 111-22-33",
            name="Иван Петров",
            vin="XW8ZZZ61Z12345678",
            body="Camry",
        )
        with contextlib.closing(sqlite3.connect(self.database)) as connection:
            client_id = connection.execute(
                "SELECT client_id FROM orders WHERE id = ?", (order_id,)
            ).fetchone()[0]
        self.assertIsNotNone(client_id)

        html = self.client.get("/clients/").get_data(as_text=True)
        self.assertIn("Иван Петров", html)
        self.assertIn("+7 (926) 111-22-33", html)
        self.assertIn("XW8ZZZ61Z12345678", html)

        # Поиск по VIN и части телефона.
        self.assertIn("Иван Петров", self.client.get("/clients/?q=XW8ZZZ").get_data(as_text=True))
        self.assertIn("Иван Петров", self.client.get("/clients/?q=1112233").get_data(as_text=True))
        self.assertNotIn("Иван Петров", self.client.get("/clients/?q=нет-такого").get_data(as_text=True))

        html = self.client.get(f"/clients/{client_id}").get_data(as_text=True)
        self.assertIn("Заказы клиента", html)
        self.assertIn("Тестовая деталь", html)
        self.assertIn("Всего заказов", html)

        # Добавление автомобиля в «гараж».
        token = self.token(f"/clients/{client_id}")
        response = self.client.post(
            f"/clients/{client_id}/cars",
            data={
                "_csrf_token": token,
                "model": "Toyota Camry",
                "vin": "JT2BF22K1W0123456",
                "car_body": "XW8ZZZ61Z",
            },
            follow_redirects=True,
        )
        html = response.get_data(as_text=True)
        self.assertIn("Toyota Camry", html)
        self.assertIn("JT2BF22K1W0123456", html)
        self.assertIn("Автомобиль добавлен", html)

        # Отдельная карточка клиента создаётся и без заказа.
        token = self.token("/clients/new")
        response = self.client.post(
            "/clients/new",
            data={
                "_csrf_token": token,
                "phone": "+7 (903) 555-66-77",
                "full_name": "Мария Орлова",
                "vin": "",
                "car_body": "Kia Rio",
                "note": "Постоянный клиент",
            },
            follow_redirects=True,
        )
        self.assertIn("Клиент добавлен в базу", response.get_data(as_text=True))
        self.assertIn("Мария Орлова", response.get_data(as_text=True))

    def test_order_can_use_car_from_client_garage(self):
        self.login()
        order_id = self.create_order(
            phone="+7 (926) 222-33-44",
            name="Сергей Волков",
            items=[("Фильтр масляный", "FLT-9", "1", "900")],
        )
        with contextlib.closing(sqlite3.connect(self.database)) as connection:
            client_id = connection.execute(
                "SELECT client_id FROM orders WHERE id = ?", (order_id,)
            ).fetchone()[0]

        # Добавляем автомобиль в гараж клиента.
        token = self.token(f"/clients/{client_id}")
        response = self.client.post(
            f"/clients/{client_id}/cars",
            data={
                "_csrf_token": token,
                "model": "Skoda Octavia",
                "vin": "TMBJF7NE0J0123456",
                "car_body": "A7",
            },
            follow_redirects=True,
        )
        self.assertIn("Автомобиль добавлен", response.get_data(as_text=True))

        with contextlib.closing(sqlite3.connect(self.database)) as connection:
            car_id = connection.execute(
                "SELECT id FROM client_cars WHERE client_id = ? ORDER BY id DESC LIMIT 1",
                (client_id,),
            ).fetchone()[0]

        # Форма заказа получает автомобили выбранного клиента.
        html = self.client.get(f"/orders/new?client_id={client_id}").get_data(as_text=True)
        self.assertIn("Skoda Octavia", html)

        # Создаём заказ с автомобилем из гаража.
        response = self.client.post(
            "/orders/new",
            data={
                "_csrf_token": self.token(f"/orders/new?client_id={client_id}"),
                "client_id": str(client_id),
                "client_car_id": str(car_id),
                "client_phone": "+7 (926) 222-33-44",
                "client_name": "Сергей Волков",
                "vehicle_vin": "",
                "vehicle_body": "",
                "supplier": "",
                "expected_date": "",
                "note": "",
                "paid_amount": "0",
                "item_part_name": ["Щётка стеклоочистителя"],
                "item_part_article": ["WIP-2"],
                "item_quantity": ["1"],
                "item_price": ["650"],
                "item_note": [""],
                "item_id": [""],
            },
            follow_redirects=True,
        )
        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200, html[:2000])
        self.assertIn("Skoda Octavia", html)

        with contextlib.closing(sqlite3.connect(self.database)) as connection:
            connection.row_factory = sqlite3.Row
            row = connection.execute(
                "SELECT id, client_car_id, vehicle_vin, vehicle_body FROM orders "
                "WHERE client_id = ? ORDER BY id DESC LIMIT 1",
                (client_id,),
            ).fetchone()
        self.assertNotEqual(row["id"], order_id)
        self.assertEqual(row["client_car_id"], car_id)
        self.assertEqual(row["vehicle_vin"], "TMBJF7NE0J0123456")
        self.assertEqual(row["vehicle_body"], "Skoda Octavia")

    def test_unified_search_archive_and_grouping(self):
        self.login()
        active_id = self.create_order(
            phone="+7 (916) 000-11-22",
            name="Активный Клиент",
            items=[("Активная деталь", "ACT-1", "1", "700")],
        )
        archive_id = self.create_order(
            phone="+7 (977) 333-44-55",
            name="Архивный Клиент",
            items=[("Архивная деталь", "ARC-9", "1", "900")],
        )
        with contextlib.closing(sqlite3.connect(self.database)) as connection:
            connection.execute(
                "UPDATE orders SET created_at = '2024-01-15T09:00:00' WHERE id = ?",
                (archive_id,),
            )
            connection.commit()

        # Активная вкладка не показывает архив.
        html = self.client.get("/orders/").get_data(as_text=True)
        self.assertIn("Активная деталь", html)
        self.assertNotIn("Архивная деталь", html)

        # Архивная вкладка показывает только старый заказ.
        html = self.client.get("/orders/?tab=archive").get_data(as_text=True)
        self.assertIn("Архивная деталь", html)
        self.assertNotIn("Активная деталь", html)

        # Единый поиск по активной вкладке находит архив и помечает его.
        for query in ("Архивная", "ARC-9", "9773334455", "Архивный Клиент"):
            html = self.client.get("/orders/", query_string={"q": query}).get_data(as_text=True)
            self.assertIn("Архивная деталь", html, query)
            self.assertIn("архивный", html, query)

        # Поиск по номеру заказа и по имени/артикулу активного заказа.
        html = self.client.get("/orders/", query_string={"q": f"#{active_id}"}).get_data(as_text=True)
        self.assertIn("Активная деталь", html)
        self.assertNotIn("Архивная деталь", html)

        # Группировка по годам и месяцам.
        html = self.client.get("/orders/?tab=archive").get_data(as_text=True)
        self.assertIn("2024", html)
        self.assertIn("Январь", html)
        self.assertIn("order-group", html)
        self.assertIn("order-month", html)

        # Фильтр по статусу позиции.
        html = self.client.get("/orders/?item_status=arrived").get_data(as_text=True)
        self.assertNotIn("Активная деталь", html)

    def test_validation_and_csrf(self):
        self.login()
        token = self.token("/orders/new")
        response = self.client.post(
            "/orders/new",
            data={
                "_csrf_token": token,
                "client_phone": "123",
                "client_name": "",
                "item_part_name": ["Деталь"],
                "item_part_article": ["ART-1"],
                "item_quantity": ["0"],
                "item_price": ["-10"],
                "item_note": [""],
                "item_id": [""],
            },
        )
        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Введите корректный номер телефона", html)
        self.assertIn("Целое число от 1", html)
        self.assertIn("значение не может быть отрицательным", html)

        # Запрос без CSRF-токена отклоняется.
        response = self.client.post(
            "/orders/new",
            data={
                "client_phone": "+79991234567",
                "item_part_name": ["Деталь"],
                "item_quantity": ["1"],
                "item_price": ["1"],
            },
        )
        self.assertEqual(response.status_code, 400)

    def test_notification_failure_and_retry(self):
        self.login()
        order_id = self.create_order()
        item_id = self.item_ids(order_id)[0]
        self.app.config["NOTIFICATION_FORCE_FAILURE"] = True
        response = self.change_item(order_id, item_id, "arrived")
        html = response.get_data(as_text=True)
        self.assertIn("уведомление клиенту не отправлено", html.lower())
        self.assertIn("Ошибка отправки", html)

        with contextlib.closing(sqlite3.connect(self.database)) as connection:
            item = connection.execute(
                "SELECT notified_at, notification_status FROM order_items WHERE id = ?",
                (item_id,),
            ).fetchone()
        self.assertIsNone(item[0])
        self.assertEqual(item[1], "failed")

        self.app.config["NOTIFICATION_FORCE_FAILURE"] = False
        token = self.token(f"/orders/{order_id}")
        response = self.client.post(
            f"/orders/{order_id}/notify",
            data={"_csrf_token": token},
            follow_redirects=True,
        )
        html = response.get_data(as_text=True)
        self.assertIn("Клиент уведомлён", html)
        self.assertIn("Уведомления отправлены", html)

        with contextlib.closing(sqlite3.connect(self.database)) as connection:
            item = connection.execute(
                "SELECT notified_at, notification_status FROM order_items WHERE id = ?",
                (item_id,),
            ).fetchone()
            notifications = connection.execute(
                "SELECT status, channel, item_id FROM notifications WHERE order_id = ?",
                (order_id,),
            ).fetchall()
        self.assertIsNotNone(item[0])
        self.assertEqual(item[1], "sent")
        self.assertGreaterEqual(len(notifications), 2)
        sent_rows = [row for row in notifications if row[0] == "sent"]
        self.assertTrue(sent_rows)
        self.assertIn("sms", {row[1] for row in sent_rows})
        self.assertTrue(any(row[0] == "failed" for row in notifications))
        self.assertTrue(all(row[2] == item_id for row in notifications))

    def test_attention_queue_and_settings(self):
        self.login()
        order_id = self.create_order()
        item_id = self.item_ids(order_id)[0]
        self.app.config["NOTIFICATION_FORCE_FAILURE"] = True
        self.change_item(order_id, item_id, "arrived")

        html = self.client.get("/orders?attention=1").get_data(as_text=True)
        self.assertIn("Тестовая деталь", html)
        self.assertIn("Не уведомлён", html)

        # Повторный перевод в «В пути» сбрасывает уведомление, снова «Поступило» — снова очередь.
        self.change_item(order_id, item_id, "in_transit")
        self.change_item(order_id, item_id, "arrived")
        html = self.client.get("/orders?attention=1").get_data(as_text=True)
        self.assertIn("Тестовая деталь", html)

        self.client.post("/auth/logout", data={"_csrf_token": self.csrf(self.client.get("/"))})
        self.login("admin", "admin123")
        token = self.token("/admin/settings")
        response = self.client.post(
            "/admin/settings",
            data={
                "_csrf_token": token,
                "notification_channel": "max",
                "notification_template": "Привет, {client_name}! Заказ {order_id} прибыл.",
                "notification_reminder_hours": "4",
                "store_name": "АвтоДеталь",
                "store_phone": "+7 (495) 000-00-00",
            },
            follow_redirects=True,
        )
        html = response.get_data(as_text=True)
        self.assertIn("Настройки уведомлений сохранены", html)
        self.assertIn("Привет, Иван! Заказ 1042 прибыл.", html)


if __name__ == "__main__":
    unittest.main()
