from __future__ import annotations

from flask import Blueprint, render_template

from .security import login_required
from .services.orders import dashboard_data

bp = Blueprint("dashboard", __name__)


@bp.get("/")
@login_required
def index():
    return render_template("dashboard.html", **dashboard_data())
