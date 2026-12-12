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

from .security import login_required
from .services.clients import (
    ClientError,
    add_client_car,
    create_client,
    delete_client_car,
    get_client,
    list_clients,
    update_client,
    validate_client_form,
)

bp = Blueprint("clients", __name__, url_prefix="/clients")


@bp.get("")
@bp.get("/")
@login_required
def index():
    query = (request.args.get("q") or "").strip()
    return render_template(
        "clients/list.html",
        clients=list_clients(query),
        query=query,
    )


@bp.get("/<int:client_id>")
@login_required
def detail(client_id: int):
    client = get_client(client_id)
    if not client:
        abort(404, description="Клиент не найден")
    return render_template("clients/detail.html", client=client)


@bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    errors: dict[str, str] = {}
    form = request.form
    if request.method == "POST":
        data, errors = validate_client_form(request.form)
        if not errors:
            try:
                client_id = create_client(data)
            except ClientError as exc:
                errors["phone"] = str(exc)
            else:
                flash("Клиент добавлен в базу.", "success")
                return redirect(url_for("clients.detail", client_id=client_id))
    return render_template(
        "clients/form.html",
        form=form,
        errors=errors,
        client=None,
        mode="create",
    )


@bp.route("/<int:client_id>/edit", methods=["GET", "POST"])
@login_required
def edit(client_id: int):
    client = get_client(client_id)
    if not client:
        abort(404, description="Клиент не найден")
    errors: dict[str, str] = {}
    form = client if request.method == "GET" else request.form
    if request.method == "POST":
        data, errors = validate_client_form(request.form)
        if not errors:
            try:
                update_client(client_id, data)
            except ClientError as exc:
                errors["phone"] = str(exc)
            else:
                flash("Данные клиента сохранены.", "success")
                return redirect(url_for("clients.detail", client_id=client_id))
    return render_template(
        "clients/form.html",
        form=form,
        errors=errors,
        client=client,
        mode="edit",
    )


@bp.post("/<int:client_id>/cars")
@login_required
def add_car(client_id: int):
    client = get_client(client_id)
    if not client:
        abort(404, description="Клиент не найден")
    vin = (request.form.get("vin") or "").strip()
    car_body = (request.form.get("car_body") or "").strip()
    model = (request.form.get("model") or "").strip()
    if not vin and not car_body and not model:
        flash("Укажите хотя бы марку, VIN или номер кузова.", "error")
        return redirect(url_for("clients.detail", client_id=client_id))
    try:
        add_client_car(client_id, vin, car_body, model)
    except ClientError as exc:
        flash(str(exc), "error")
    else:
        flash("Автомобиль добавлен.", "success")
    return redirect(url_for("clients.detail", client_id=client_id))


@bp.post("/<int:client_id>/cars/<int:car_id>/delete")
@login_required
def delete_car(client_id: int, car_id: int):
    client = get_client(client_id)
    if not client:
        abort(404, description="Клиент не найден")
    delete_client_car(client_id, car_id)
    flash("Автомобиль удалён из карточки.", "info")
    return redirect(url_for("clients.detail", client_id=client_id))
