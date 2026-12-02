"""Earnings summary and fee settings."""

from datetime import timedelta

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from .. import rules
from ..extensions import db
from ..helpers import admin_required
from ..models import Delivery, Settings

bp = Blueprint("earnings", __name__, url_prefix="/earnings")

PERIODS = {"week": "This week", "month": "This month", "all": "All time"}


def _summarise(deliveries):
    return {
        "count": len(deliveries),
        "km": sum(d.distance_km for d in deliveries),
        "total": sum(d.fee_cents for d in deliveries),
        "paid": sum(d.fee_cents for d in deliveries if d.paid),
        "unpaid": sum(d.fee_cents for d in deliveries if not d.paid),
    }


@bp.route("/")
@login_required
def index():
    today = rules.today()
    period = request.args.get("period") if request.args.get("period") in PERIODS else "week"

    # Failed deliveries don't earn anything.
    query = db.select(Delivery).where(Delivery.status != "failed")
    if period == "week":
        query = query.where(Delivery.date >= today - timedelta(days=today.weekday()))  # since Monday
    elif period == "month":
        query = query.where(Delivery.date >= today.replace(day=1))
    if not current_user.is_admin:
        query = query.where(Delivery.driver_id == current_user.id)
    deliveries = db.session.scalars(query.order_by(Delivery.date.desc())).all()

    by_driver = {}
    for d in deliveries:
        by_driver.setdefault(d.driver, []).append(d)
    by_day = {}
    for d in deliveries:
        by_day.setdefault(d.date, []).append(d)

    return render_template(
        "earnings/index.html",
        periods=PERIODS,
        period=period,
        summary=_summarise(deliveries),
        by_driver=sorted(
            ((driver, _summarise(items)) for driver, items in by_driver.items()),
            key=lambda pair: pair[1]["total"],
            reverse=True,
        ),
        by_day=[(day, _summarise(items)) for day, items in by_day.items()],
        settings=Settings.get(),
    )


@bp.post("/settings")
@admin_required
def update_settings():
    settings = Settings.get()
    try:
        settings.base_fee_cents = rules.parse_money_to_cents(request.form.get("base_fee"), "Base fee")
        settings.per_km_cents = rules.parse_money_to_cents(request.form.get("per_km"), "Per-km rate")
        db.session.commit()
        flash("Fees updated. They apply to new deliveries; existing deliveries keep their fee.", "success")
    except rules.RuleError as error:
        db.session.rollback()
        flash(str(error), "error")
    return redirect(url_for("earnings.index"))
