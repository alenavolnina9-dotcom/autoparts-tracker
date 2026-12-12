from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

from flask import Flask, Response, g, render_template, url_for

from .config import BASE_DIR, build_config
from .constants import (
    ITEM_STATUS_CHOICES,
    ITEM_STATUS_LABELS,
    NOTIFICATION_CHANNEL_LABELS,
    ORDER_STATUS_CHOICES,
    ROLE_LABELS,
    STATUS_CHOICES,
    STATUS_CLASSES,
    STATUS_LABELS,
)
from .db import run_migrations, seed_defaults
from .security import init_security
from .services.orders import attention_counts, nav_counts
from .services.settings import get_settings
from .utils import (
    format_date_ru,
    format_datetime_ru,
    format_money,
    format_phone,
    greeting_ru,
    human_date_ru,
    initials,
    money_input,
    plural_ru,
    relative_time_ru,
    status_label,
    truncate,
    utc_now,
)


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(build_config(app.instance_path))
    if test_config:
        app.config.update(test_config)

    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    app.config.setdefault("SEED_DEFAULT_USERS", True)

    # Windows-консоль по умолчанию может не поддерживать кириллицу и символы вроде «→».
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (AttributeError, ValueError, OSError):
                pass

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    init_security(app)

    run_migrations(app.config["DATABASE"])
    with app.app_context():
        seed_defaults()

    from . import admin, auth, clients, dashboard, orders

    app.register_blueprint(auth.bp)
    app.register_blueprint(dashboard.bp)
    app.register_blueprint(orders.bp)
    app.register_blueprint(clients.bp)
    app.register_blueprint(admin.bp)

    from .cli import register_cli

    register_cli(app)

    @app.route("/manifest.webmanifest")
    def manifest():
        """Манифест PWA: позволяет добавить сайт на главный экран телефона."""
        try:
            store_name = get_settings().get("store_name") or "АвтоДеталь"
        except Exception:
            store_name = "АвтоДеталь"

        payload = {
            "id": "/",
            "name": f"{store_name} — учёт заказов",
            "short_name": store_name[:12],
            "description": "Внутренняя система учёта заказов автозапчастей",
            "lang": "ru",
            "start_url": "/",
            "scope": "/",
            "display": "standalone",
            "orientation": "any",
            "background_color": "#f3f4f0",
            "theme_color": "#1976d2",
            "icons": [
                {
                    "src": url_for("static", filename="icons/icon-192.png"),
                    "sizes": "192x192",
                    "type": "image/png",
                    "purpose": "any maskable",
                },
                {
                    "src": url_for("static", filename="icons/icon-512.png"),
                    "sizes": "512x512",
                    "type": "image/png",
                    "purpose": "any maskable",
                },
            ],
            "shortcuts": [
                {
                    "name": "Новый заказ",
                    "short_name": "Заказ",
                    "url": "/orders/new",
                },
                {
                    "name": "Ждут уведомления",
                    "short_name": "Уведомления",
                    "url": "/orders/?attention=1",
                },
            ],
        }
        response = Response(
            json.dumps(payload, ensure_ascii=False),
            mimetype="application/manifest+json",
        )
        response.headers["Cache-Control"] = "no-cache"
        return response

    @app.template_filter("dt")
    def datetime_filter(value, fmt: str = "%d.%m.%Y, %H:%M"):
        return format_datetime_ru(value, fmt)

    @app.template_filter("date_ru")
    def date_filter(value):
        return format_date_ru(value)

    @app.template_filter("money")
    def money_filter(value):
        return format_money(value)

    @app.template_filter("money_input")
    def money_input_filter(value):
        return money_input(value)

    @app.template_filter("phone")
    def phone_filter(value):
        return format_phone(value)

    @app.template_filter("initials")
    def initials_filter(value):
        return initials(value)

    @app.template_filter("relative")
    def relative_filter(value):
        return relative_time_ru(value)

    @app.template_filter("plural")
    def plural_filter(number, one, few, many):
        return plural_ru(int(number), one, few, many)

    @app.template_filter("status_label")
    def status_label_filter(value):
        return status_label(value)

    @app.template_filter("truncate_text")
    def truncate_filter(value, limit=80):
        return truncate(value, limit)

    @app.template_filter("human_date")
    def human_date_filter(value=None):
        return human_date_ru(value)

    @app.template_filter("greeting")
    def greeting_filter(value=None):
        return greeting_ru(value)

    @app.context_processor
    def inject_globals():
        context = {
            "statuses": ORDER_STATUS_CHOICES,
            "status_labels": STATUS_LABELS,
            "status_classes": STATUS_CLASSES,
            "item_statuses": ITEM_STATUS_CHOICES,
            "item_status_labels": ITEM_STATUS_LABELS,
            "role_labels": ROLE_LABELS,
            "channel_labels": NOTIFICATION_CHANNEL_LABELS,
            "now": utc_now(),
        }
        try:
            context["store_settings"] = get_settings()
        except Exception:
            context["store_settings"] = {"store_name": "АвтоДеталь"}
        if g.get("user"):
            try:
                context["attention_nav"] = attention_counts()
                context["nav_counts"] = nav_counts()
            except Exception:
                context["attention_nav"] = {"total": 0, "overdue": 0}
                context["nav_counts"] = {"active": 0, "archive": 0, "clients": 0}
        return context

    @app.errorhandler(400)
    def bad_request(error):
        return (
            render_template(
                "error.html",
                code=400,
                title="Запрос устарел",
                message=getattr(error, "description", "Проверьте данные и попробуйте снова."),
            ),
            400,
        )

    @app.errorhandler(403)
    def forbidden(error):
        return (
            render_template(
                "error.html",
                code=403,
                title="Недостаточно прав",
                message=getattr(error, "description", "Действие запрещено."),
            ),
            403,
        )

    @app.errorhandler(404)
    def not_found(error):
        return (
            render_template(
                "error.html",
                code=404,
                title="Страница не найдена",
                message=getattr(
                    error,
                    "description",
                    "Возможно, ссылка устарела или заказ был удалён.",
                ),
            ),
            404,
        )

    @app.errorhandler(500)
    def server_error(error):
        app.logger.exception("Unhandled server error: %s", error)
        return (
            render_template(
                "error.html",
                code=500,
                title="Что-то пошло не так",
                message="Внутренняя ошибка сервера. Попробуйте обновить страницу.",
            ),
            500,
        )

    return app
