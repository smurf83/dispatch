"""Weekly schedule: driver availability, shifts, assignments, declines and
cover requests (a driver asking to take an open shift)."""

from datetime import timedelta

from flask import Blueprint, abort, flash, render_template, request
from flask_login import current_user, login_required

from .. import rules
from ..extensions import db
from ..helpers import admin_required, redirect_back
from ..models import Availability, CoverRequest, Shift, User

bp = Blueprint("schedule", __name__, url_prefix="/schedule")


def check_driver_can_work(driver_id, shift):
    """Load the driver's other shifts and availability for that day, then
    apply the scheduling rules. Raises rules.RuleError if they can't work it."""
    other_shifts = db.session.scalars(
        db.select(Shift).where(Shift.driver_id == driver_id, Shift.date == shift.date, Shift.id != shift.id)
    ).all()
    availability = db.session.scalars(
        db.select(Availability).where(Availability.driver_id == driver_id, Availability.date == shift.date)
    ).all()
    rules.check_driver_can_work(shift, other_shifts, availability)


def _can_work(driver_id, shift):
    try:
        check_driver_can_work(driver_id, shift)
        return True
    except rules.RuleError:
        return False


@bp.route("/")
@login_required
def index():
    today = rules.today()
    try:
        week_start = rules.parse_date(request.args["start"]) if request.args.get("start") else today
    except rules.RuleError:
        week_start = today
    days = [week_start + timedelta(days=i) for i in range(7)]

    shifts = db.session.scalars(
        db.select(Shift).where(Shift.date.between(days[0], days[-1])).order_by(Shift.date, Shift.start_time)
    ).all()
    shifts_by_day = {day: [s for s in shifts if s.date == day] for day in days}

    drivers, eligible = [], {}
    if current_user.is_admin:
        drivers = db.session.scalars(db.select(User).order_by(User.name)).all()
        for shift in shifts:
            if shift.is_open and shift.date >= today:
                eligible[shift.id] = [d for d in drivers if _can_work(d.id, shift)]

    my_request_ids = set(
        db.session.scalars(db.select(CoverRequest.shift_id).where(CoverRequest.driver_id == current_user.id))
    )

    pending_requests = []
    if current_user.is_admin:
        pending_requests = db.session.scalars(
            db.select(CoverRequest).join(Shift).where(Shift.date >= today).order_by(Shift.date, Shift.start_time)
        ).all()

    availability = db.select(Availability).where(Availability.date >= today)
    if not current_user.is_admin:
        availability = availability.where(Availability.driver_id == current_user.id)
    availability = db.session.scalars(availability.order_by(Availability.date, Availability.start_time)).all()

    return render_template(
        "schedule/index.html",
        days=days,
        shifts_by_day=shifts_by_day,
        prev_week=week_start - timedelta(days=7),
        next_week=week_start + timedelta(days=7),
        drivers=drivers,
        eligible=eligible,
        my_request_ids=my_request_ids,
        pending_requests=pending_requests,
        availability=availability,
    )


# --- Availability (each driver manages their own) ------------------------------


@bp.post("/availability")
@login_required
def add_availability():
    try:
        day = rules.parse_date(request.form.get("date"))
        rules.check_not_past(day, "Choose today or a future date.")
        start, end = rules.parse_time_range(request.form.get("start"), request.form.get("end"))
        locations = rules.split_locations(request.form.get("locations"))
        db.session.add(
            Availability(
                driver_id=current_user.id,
                date=day,
                start_time=start,
                end_time=end,
                locations=", ".join(locations)[:200],
            )
        )
        db.session.commit()
        flash("Availability added.", "success")
    except rules.RuleError as error:
        flash(str(error), "error")
    return redirect_back("schedule.index")


@bp.post("/availability/<int:availability_id>/delete")
@login_required
def delete_availability(availability_id):
    slot = db.get_or_404(Availability, availability_id)
    if slot.driver_id != current_user.id:
        abort(404)
    db.session.delete(slot)
    db.session.commit()
    flash("Availability removed.", "success")
    return redirect_back("schedule.index")


# --- Shifts --------------------------------------------------------------------


@bp.post("/shifts")
@admin_required
def create_shift():
    try:
        day = rules.parse_date(request.form.get("date"))
        rules.check_not_past(day, "Choose today or a future date.")
        start, end = rules.parse_time_range(request.form.get("start"), request.form.get("end"))
        shift = Shift(
            date=day,
            start_time=start,
            end_time=end,
            location=rules.required_text(request.form.get("location"), 80, "Location"),
        )
        driver_id = request.form.get("driver_id", type=int)
        if driver_id:
            if db.session.get(User, driver_id) is None:
                raise rules.RuleError("Driver not found.")
            check_driver_can_work(driver_id, shift)
            shift.driver_id = driver_id
        db.session.add(shift)
        db.session.commit()
        flash("Shift created." if driver_id else "Open shift created. Drivers can now request it.", "success")
    except rules.RuleError as error:
        db.session.rollback()
        flash(str(error), "error")
    return redirect_back("schedule.index")


@bp.post("/shifts/<int:shift_id>/assign")
@admin_required
def assign(shift_id):
    shift = db.get_or_404(Shift, shift_id)
    driver = db.get_or_404(User, request.form.get("driver_id", type=int) or 0)
    try:
        rules.check_not_past(shift.date)
        check_driver_can_work(driver.id, shift)
        shift.driver_id = driver.id
        shift.requests.clear()
        db.session.commit()
        flash(f"{driver.name} assigned.", "success")
    except rules.RuleError as error:
        flash(str(error), "error")
    return redirect_back("schedule.index")


@bp.post("/shifts/<int:shift_id>/delete")
@admin_required
def delete_shift(shift_id):
    shift = db.get_or_404(Shift, shift_id)
    db.session.delete(shift)
    db.session.commit()
    flash("Shift deleted.", "success")
    return redirect_back("schedule.index")


@bp.post("/shifts/<int:shift_id>/decline")
@login_required
def decline(shift_id):
    shift = db.get_or_404(Shift, shift_id)
    try:
        if shift.driver_id != current_user.id:
            raise rules.RuleError("You can only decline your own shifts.")
        rules.check_not_past(shift.date)
        shift.driver_id = None
        shift.requests.clear()
        db.session.commit()
        flash("Shift declined. It is now open for other drivers.", "success")
    except rules.RuleError as error:
        flash(str(error), "error")
    return redirect_back("schedule.index")


# --- Cover requests ---------------------------------------------------------------


@bp.post("/shifts/<int:shift_id>/cover")
@login_required
def request_cover(shift_id):
    shift = db.get_or_404(Shift, shift_id)
    try:
        if not shift.is_open or shift.date < rules.today():
            raise rules.RuleError("This shift is no longer available.")
        if any(r.driver_id == current_user.id for r in shift.requests):
            raise rules.RuleError("You have already requested this shift.")
        check_driver_can_work(current_user.id, shift)
        db.session.add(CoverRequest(shift_id=shift.id, driver_id=current_user.id))
        db.session.commit()
        flash("Request sent. A manager will review it.", "success")
    except rules.RuleError as error:
        flash(str(error), "error")
    return redirect_back("schedule.index")


@bp.post("/requests/<int:request_id>/review")
@admin_required
def review_request(request_id):
    cover = db.get_or_404(CoverRequest, request_id)
    shift = cover.shift
    try:
        if request.form.get("decision") == "approve":
            if not shift.is_open or shift.date < rules.today():
                raise rules.RuleError("This shift is no longer available.")
            check_driver_can_work(cover.driver_id, shift)
            name = cover.driver.name
            shift.driver_id = cover.driver_id
            shift.requests.clear()
            flash(f"Approved: {name} is covering the shift.", "success")
        else:
            db.session.delete(cover)
            flash("Request rejected.", "success")
        db.session.commit()
    except rules.RuleError as error:
        flash(str(error), "error")
    return redirect_back("schedule.index")
