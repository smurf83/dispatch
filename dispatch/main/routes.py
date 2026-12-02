"""Overview (home) page and the example-data buttons."""

from flask import Blueprint, flash, redirect, render_template, url_for
from flask_login import current_user, login_required

from .. import rules, sample
from ..extensions import db
from ..helpers import admin_required
from ..models import CoverRequest, Delivery, Settings, Shift

bp = Blueprint("main", __name__)


@bp.route("/")
@login_required
def overview():
    today = rules.today()
    my_shifts = db.session.scalars(
        db.select(Shift)
        .where(Shift.driver_id == current_user.id, Shift.date >= today)
        .order_by(Shift.date, Shift.start_time)
        .limit(5)
    ).all()

    deliveries = db.select(Delivery)
    if not current_user.is_admin:
        deliveries = deliveries.where(Delivery.driver_id == current_user.id)
    todays = db.session.scalars(deliveries.where(Delivery.date == today)).all()
    unpaid = db.session.scalars(deliveries.where(Delivery.paid.is_(False), Delivery.status != "failed")).all()

    stats = {
        "today_count": len(todays),
        "today_pending": sum(1 for d in todays if d.status in ("pending", "enroute")),
        "today_earned": sum(d.fee_cents for d in todays if d.status != "failed"),
        "unpaid_total": sum(d.fee_cents for d in unpaid),
    }

    open_shifts, pending_requests = [], []
    if current_user.is_admin:
        open_shifts = db.session.scalars(
            db.select(Shift)
            .where(Shift.driver_id.is_(None), Shift.date >= today)
            .order_by(Shift.date, Shift.start_time)
        ).all()
        pending_requests = db.session.scalars(
            db.select(CoverRequest).join(Shift).where(Shift.date >= today).order_by(CoverRequest.created_at)
        ).all()

    return render_template(
        "main/overview.html",
        my_shifts=my_shifts,
        stats=stats,
        open_shifts=open_shifts,
        pending_requests=pending_requests,
        settings=Settings.get(),
    )


@bp.post("/sample/load")
@admin_required
def load_sample():
    try:
        sample.load_sample(current_user)
        flash("Example data loaded. You can remove it again from this page.", "success")
    except rules.RuleError as error:
        flash(str(error), "error")
    return redirect(url_for("main.overview"))


@bp.post("/sample/clear")
@admin_required
def clear_sample():
    sample.clear_sample(current_user)
    flash("Example data removed.", "success")
    return redirect(url_for("main.overview"))
