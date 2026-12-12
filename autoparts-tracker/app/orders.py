from __future__ import annotations

from flask import (
    Blueprint,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for,
)

from .constants import (
    ITEM_STATUS_CHOICES,
    ITEM_STATUS_LABELS,
    ITEM_STATUS_VALUES,
    ORDER_STATUS_CHOICES,
    ORDER_STATUS_LABELS,
    STATUS_ARRIVED,
    STATUS_CLASSES,
)
from .security import login_required
from .services.clients import client_cars_index, client_options, get_client
from .services.notifications import build_notification_message, send_item_notification
from .services.orders import (
    OrderError,
    change_item_status,
    change_order_status,
    create_order,
    get_order,
    get_order_history,
    get_order_item,
    get_order_notifications,
    list_orders,
    update_order,
    update_payment,
    validate_order_form,
)
from .services.settings import get_settings
from .utils import format_date_input, money_input, parse_money

bp = Blueprint("orders", __name__, url_prefix="/orders")

ITEM_CLASSES = {value: f"item-status-{value}" for value in ITEM_STATUS_VALUES}


def _blank_item() -> dict:
    return {
        "id": None,
        "part_name": "",
        "part_article": "",
        "quantity": 1,
        "price": 0,
        "line_total": 0,
        "note": "",
        "status": "in_transit",
    }


def _items_from_form(form) -> list[dict]:
    names = form.getlist("item_part_name")
    articles = form.getlist("item_part_article")
    quantities = form.getlist("item_quantity")
    prices = form.getlist("item_price")
    notes = form.getlist("item_note")
    ids = form.getlist("item_id")
    count = max(len(names), len(articles), len(quantities), len(prices), len(notes), len(ids))
    items = []
    for index in range(count):
        def value(collection):
            return collection[index] if index < len(collection) else ""

        item_id = value(ids).strip()
        items.append(
            {
                "id": int(item_id) if item_id.isdigit() else None,
                "part_name": value(names),
                "part_article": value(articles),
                "quantity": value(quantities) or "1",
                "price": value(prices) or "0",
                "line_total": 0,
                "note": value(notes),
                "status": "in_transit",
            }
        )
    return items or [_blank_item()]


def _form_from_order(order: dict) -> dict:
    return {
        "client_id": str(order.get("client_id") or ""),
        "client_car_id": str(order.get("client_car_id") or ""),
        "client_phone": order["client_phone"],
        "client_name": order["client_name"] or "",
        "vehicle_vin": order.get("vehicle_vin") or "",
        "vehicle_body": order.get("vehicle_body") or "",
        "supplier": order["supplier"] or "",
        "expected_date": format_date_input(order["expected_date"]),
        "note": order["note"] or "",
        "paid_amount": money_input(order.get("paid_amount")),
        "is_fully_paid": "1" if order.get("is_fully_paid") else "",
    }


@bp.get("")
@bp.get("/")
@login_required
def index():
    attention = request.args.get("attention") == "1"
    data = list_orders(
        status=request.args.get("status", ""),
        item_status=request.args.get("item_status", ""),
        query=request.args.get("q", ""),
        sort=request.args.get("sort", "new"),
        attention=attention,
        tab=request.args.get("tab", "active"),
        date_from=request.args.get("date_from", ""),
        date_to=request.args.get("date_to", ""),
    )
    return render_template(
        "orders/list.html",
        **data,
        statuses=ORDER_STATUS_CHOICES,
        item_statuses=ITEM_STATUS_CHOICES,
        item_status_labels=ITEM_STATUS_LABELS,
        item_status_classes=ITEM_CLASSES,
    )


@bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    errors: dict[str, str] = {}
    form = request.form
    if request.method == "GET":
        requested_client = (request.args.get("client_id") or "").strip()
        if requested_client.isdigit():
            selected_client = get_client(int(requested_client))
            if selected_client:
                form = {
                    "client_id": str(selected_client["id"]),
                    "client_car_id": "",
                    "client_phone": selected_client["phone"],
                    "client_name": selected_client["full_name"],
                    "vehicle_vin": selected_client["vin"] or "",
                    "vehicle_body": selected_client["car_body"] or "",
                }
    form_items = _items_from_form(request.form) if request.method == "POST" else [_blank_item()]
    if request.method == "POST":
        data, errors = validate_order_form(request.form)
        if not errors:
            try:
                order_id = create_order(data, g.user["id"])
            except OrderError as exc:
                errors["client_phone"] = str(exc)
            else:
                flash(f"Заказ №{order_id} создан.", "success")
                return redirect(url_for("orders.detail", order_id=order_id))
    return render_template(
        "orders/form.html",
        form=form,
        form_items=form_items,
        errors=errors,
        order=None,
        mode="create",
        clients=client_options(),
        client_cars=client_cars_index(),
        item_statuses=ITEM_STATUS_CHOICES,
        item_status_labels=ITEM_STATUS_LABELS,
    )


@bp.get("/<int:order_id>")
@login_required
def detail(order_id: int):
    order = get_order(order_id)
    if not order:
        abort(404, description="Заказ не найден")
    settings = get_settings()
    preview_item = next(
        (item for item in order["items"] if item.get("is_pending_notification")),
        order["items"][0] if order["items"] else None,
    )
    return render_template(
        "orders/detail.html",
        order=order,
        history=get_order_history(order_id),
        notifications=get_order_notifications(order_id),
        statuses=ORDER_STATUS_CHOICES,
        status_labels=ORDER_STATUS_LABELS,
        item_statuses=ITEM_STATUS_CHOICES,
        item_status_labels=ITEM_STATUS_LABELS,
        item_status_classes=ITEM_CLASSES,
        settings=settings,
        preview_message=build_notification_message(order, settings, preview_item),
    )


@bp.route("/<int:order_id>/edit", methods=["GET", "POST"])
@login_required
def edit(order_id: int):
    order = get_order(order_id)
    if not order:
        abort(404, description="Заказ не найден")
    errors: dict[str, str] = {}
    form = _form_from_order(order) if request.method == "GET" else request.form
    form_items = order["items"] if request.method == "GET" else _items_from_form(request.form)
    if request.method == "POST":
        data, errors = validate_order_form(request.form)
        if not errors:
            try:
                update_order(order_id, data, g.user["id"])
            except OrderError as exc:
                errors["client_phone"] = str(exc)
            else:
                flash("Изменения сохранены.", "success")
                return redirect(url_for("orders.detail", order_id=order_id))
    return render_template(
        "orders/form.html",
        form=form,
        form_items=form_items,
        errors=errors,
        order=order,
        mode="edit",
        clients=client_options(),
        client_cars=client_cars_index(),
        item_statuses=ITEM_STATUS_CHOICES,
        item_status_labels=ITEM_STATUS_LABELS,
    )


@bp.post("/<int:order_id>/items/<int:item_id>/status")
@login_required
def item_status(order_id: int, item_id: int):
    order = get_order(order_id)
    item = get_order_item(item_id)
    if not order or not item or item["order_id"] != order_id:
        abort(404, description="Позиция заказа не найдена")
    new_status = request.form.get("status", "")
    if new_status not in ITEM_STATUS_VALUES:
        flash("Выберите корректный статус позиции.", "error")
        return redirect(url_for("orders.detail", order_id=order_id))
    try:
        changed, updated_order, notification = change_item_status(
            item_id, new_status, g.user["id"], request.form.get("comment") or None
        )
    except OrderError as exc:
        flash(str(exc), "error")
        return redirect(url_for("orders.detail", order_id=order_id))

    label = ITEM_STATUS_LABELS[new_status]
    if not changed:
        flash("Статус позиции уже установлен.", "info")
    elif notification and not notification.success:
        flash(
            f"Статус позиции изменён на «{label}», но уведомление клиенту "
            f"не отправлено. Причина: {notification.error}",
            "error",
        )
    elif notification and notification.success:
        flash(
            f"Позиция переведена в «{label}». Клиент уведомлён по каналу "
            f"{notification.channel_label}.",
            "success",
        )
    else:
        flash(f"Статус позиции изменён на «{label}».", "success")

    next_url = request.form.get("next", "")
    if next_url.startswith("/") and not next_url.startswith("//"):
        return redirect(next_url)
    return redirect(url_for("orders.detail", order_id=order_id))


@bp.post("/<int:order_id>/status")
@login_required
def change_status(order_id: int):
    """Массово применяет статус ко всем неотменённым позициям заказа."""
    order = get_order(order_id)
    if not order:
        abort(404, description="Заказ не найден")
    new_status = request.form.get("status", "")
    if new_status not in ITEM_STATUS_VALUES:
        flash("Выберите корректный статус.", "error")
        return redirect(url_for("orders.detail", order_id=order_id))
    try:
        changed, updated_order, notification = change_order_status(
            order_id, new_status, g.user["id"], request.form.get("comment") or None
        )
    except OrderError as exc:
        flash(str(exc), "error")
        return redirect(url_for("orders.detail", order_id=order_id))

    label = ITEM_STATUS_LABELS[new_status]
    if not changed:
        flash("Позиции уже находятся в этом статусе.", "info")
    elif notification and not notification.success:
        flash(
            f"Статус позиций изменён на «{label}», но уведомление клиенту "
            f"не отправлено. Причина: {notification.error}",
            "error",
        )
    else:
        flash(f"Статус позиций заказа изменён на «{label}».", "success")

    next_url = request.form.get("next", "")
    if next_url.startswith("/") and not next_url.startswith("//"):
        return redirect(next_url)
    return redirect(url_for("orders.detail", order_id=order_id))


@bp.post("/<int:order_id>/notify")
@login_required
def notify(order_id: int):
    order = get_order(order_id)
    if not order:
        abort(404, description="Заказ не найден")
    pending = [item for item in order["items"] if item.get("is_pending_notification")]
    if not pending:
        flash("Нет прибывших позиций, ожидающих уведомления.", "info")
        return redirect(url_for("orders.detail", order_id=order_id))

    successes = 0
    failures = []
    for item in pending:
        try:
            result = send_item_notification(item["id"], g.user["id"])
        except Exception as exc:
            failures.append(str(exc))
            continue
        if result.success:
            successes += 1
        else:
            failures.append(result.error or "неизвестная ошибка")

    if failures:
        flash(
            f"Отправлено: {successes}. Не удалось отправить: {len(failures)}. "
            f"Причина: {failures[0]}",
            "error",
        )
    else:
        flash(
            f"Уведомления отправлены клиенту по {successes} "
            f"{'позиции' if successes == 1 else 'позициям'}.",
            "success",
        )
    return redirect(url_for("orders.detail", order_id=order_id))


@bp.post("/<int:order_id>/items/<int:item_id>/notify")
@login_required
def notify_item(order_id: int, item_id: int):
    order = get_order(order_id)
    item = get_order_item(item_id)
    if not order or not item or item["order_id"] != order_id:
        abort(404, description="Позиция заказа не найдена")
    if item["status"] != STATUS_ARRIVED:
        flash(
            "Уведомление можно отправить, когда позиция перейдёт в статус «Поступило».",
            "error",
        )
        return redirect(url_for("orders.detail", order_id=order_id))
    try:
        result = send_item_notification(item_id, g.user["id"])
    except Exception as exc:
        flash(f"Не удалось отправить уведомление: {exc}", "error")
        return redirect(url_for("orders.detail", order_id=order_id))

    if result.success:
        flash(
            f"Уведомление по позиции «{item['part_name'] or 'без названия'}» "
            f"отправлено по каналу {result.channel_label}.",
            "success",
        )
    else:
        flash(
            f"Отправка не удалась: {result.error}. "
            "Проверьте настройки канала и попробуйте снова.",
            "error",
        )
    return redirect(url_for("orders.detail", order_id=order_id))


@bp.post("/<int:order_id>/payment")
@login_required
def payment(order_id: int):
    order = get_order(order_id)
    if not order:
        abort(404, description="Заказ не найден")
    try:
        paid_amount = parse_money(request.form.get("paid_amount"), "Внесено")
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("orders.detail", order_id=order_id))
    fully_paid = (request.form.get("is_fully_paid") or "").lower() in {
        "1",
        "on",
        "true",
        "yes",
    }
    update_payment(order_id, paid_amount, fully_paid, g.user["id"])
    flash("Оплата обновлена.", "success")
    return redirect(url_for("orders.detail", order_id=order_id))
