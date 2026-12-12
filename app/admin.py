from __future__ import annotations

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for,
)

from .constants import (
    NOTIFICATION_CHANNELS,
    ROLE_LABELS,
    ROLE_MANAGER,
    ROLE_VALUES,
)
from .security import admin_required
from .services import users as user_service
from .services.notifications import sample_notification_message
from .services.settings import get_settings, update_settings
from .services.users import UserError

bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.get("/users")
@admin_required
def users():
    return render_template(
        "admin/users.html",
        users=user_service.list_users(),
        role_labels=ROLE_LABELS,
    )


@bp.route("/users/new", methods=["GET", "POST"])
@admin_required
def user_create():
    errors: dict[str, str] = {}
    form = request.form
    if request.method == "POST":
        try:
            user_id = user_service.create_user(
                username=form.get("username", ""),
                password=form.get("password", ""),
                full_name=form.get("full_name", ""),
                role=form.get("role", ROLE_MANAGER),
            )
            flash("Сотрудник добавлен.", "success")
            return redirect(url_for("admin.user_edit", user_id=user_id))
        except UserError as exc:
            errors["form"] = str(exc)
    return render_template(
        "admin/user_form.html",
        form=form,
        errors=errors,
        user=None,
        role_labels=ROLE_LABELS,
        mode="create",
    )


@bp.route("/users/<int:user_id>/edit", methods=["GET", "POST"])
@admin_required
def user_edit(user_id: int):
    user = user_service.get_user(user_id)
    if not user:
        abort(404, description="Пользователь не найден")
    errors: dict[str, str] = {}
    if request.method == "POST":
        is_active = request.form.get("is_active") == "1"
        role = request.form.get("role", ROLE_MANAGER)
        if user_id == g.user["id"] and (not is_active or role != "admin"):
            errors["form"] = "Нельзя снять с себя роль администратора или отключить себя"
        else:
            try:
                user_service.update_user(
                    user_id,
                    full_name=request.form.get("full_name", ""),
                    role=role,
                    is_active=is_active,
                    password=request.form.get("password") or None,
                )
                flash("Данные сотрудника обновлены.", "success")
                return redirect(url_for("admin.users"))
            except UserError as exc:
                errors["form"] = str(exc)
    if request.method == "POST":
        form = request.form
        active_checked = request.form.get("is_active") == "1"
    else:
        form = {
            "full_name": user["full_name"],
            "role": user["role"],
            "is_active": str(user["is_active"]),
        }
        active_checked = bool(user["is_active"])
    return render_template(
        "admin/user_form.html",
        form=form,
        errors=errors,
        user=user,
        active_checked=active_checked,
        role_labels=ROLE_LABELS,
        mode="edit",
    )


@bp.route("/settings", methods=["GET", "POST"])
@admin_required
def settings():
    errors: dict[str, str] = {}
    settings_data = get_settings()
    if request.method == "POST":
        channel = request.form.get("notification_channel", "sms")
        template = (request.form.get("notification_template") or "").strip()
        store_name = (request.form.get("store_name") or "").strip()
        store_phone = (request.form.get("store_phone") or "").strip()
        try:
            hours = int(request.form.get("notification_reminder_hours", "2"))
        except ValueError:
            hours = 0

        if channel not in dict(NOTIFICATION_CHANNELS):
            errors["notification_channel"] = "Выберите доступный канал"
        if not template:
            errors["notification_template"] = "Шаблон сообщения не может быть пустым"
        elif len(template) > 1000:
            errors["notification_template"] = "Шаблон слишком длинный (до 1 000 символов)"
        if not store_name:
            errors["store_name"] = "Укажите название магазина"
        if not (1 <= hours <= 168):
            errors["notification_reminder_hours"] = "Укажите значение от 1 до 168 часов"

        if not errors:
            update_settings(
                {
                    "notification_channel": channel,
                    "notification_template": template,
                    "notification_reminder_hours": str(hours),
                    "store_name": store_name,
                    "store_phone": store_phone,
                },
                g.user["id"],
            )
            flash("Настройки уведомлений сохранены.", "success")
            return redirect(url_for("admin.settings"))
        settings_data.update(request.form)

    provider_info = {
        "SMS": current_app.config.get("SMS_MODE", "console"),
        "MAX": current_app.config.get("MAX_MODE", "console"),
    }
    return render_template(
        "admin/settings.html",
        settings=settings_data,
        errors=errors,
        channels=NOTIFICATION_CHANNELS,
        provider_info=provider_info,
        preview_message=sample_notification_message(
            settings_data.get("notification_template", "")
        ),
    )
