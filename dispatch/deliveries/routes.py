"""Deliveries: log them (typed in, pasted, or read from a docket photo),
update status and payment, search the ledger and export it as CSV."""

import csv
import io

from flask import Blueprint, Response, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from .. import rules
from ..extensions import db
from ..helpers import redirect_back
from ..models import DELIVERY_STATUSES, Delivery, Settings, User

bp = Blueprint("deliveries", __name__, url_prefix="/deliveries")


def filtered_deliveries():
    """Deliveries the current user may see, narrowed by the search filters in the URL."""
    query = db.select(Delivery)
    if not current_user.is_admin:
        query = query.where(Delivery.driver_id == current_user.id)

    args = request.args
    if search := args.get("q", "").strip():
        query = query.where(
            db.or_(
                Delivery.customer_name.icontains(search, autoescape=True),
                Delivery.address.icontains(search, autoescape=True),
                Delivery.eircode.icontains(search.replace(" ", ""), autoescape=True),
                Delivery.phone.icontains(search, autoescape=True),
                Delivery.notes.icontains(search, autoescape=True),
            )
        )
    if args.get("status") in DELIVERY_STATUSES:
        query = query.where(Delivery.status == args["status"])
    if args.get("paid") in ("paid", "unpaid"):
        query = query.where(Delivery.paid.is_(args["paid"] == "paid"))
    if current_user.is_admin and args.get("driver", type=int):
        query = query.where(Delivery.driver_id == args.get("driver", type=int))

    return db.session.scalars(query.order_by(Delivery.date.desc(), Delivery.created_at.desc())).all()


def _own_or_admin(delivery_id):
    delivery = db.get_or_404(Delivery, delivery_id)
    if not current_user.is_admin and delivery.driver_id != current_user.id:
        abort(404)
    return delivery


def _team():
    return db.session.scalars(db.select(User).order_by(User.name)).all() if current_user.is_admin else []


@bp.route("/")
@login_required
def index():
    deliveries = filtered_deliveries()
    return render_template(
        "deliveries/index.html",
        deliveries=deliveries,
        total_cents=sum(d.fee_cents for d in deliveries if d.status != "failed"),
        drivers=_team(),
    )


@bp.route("/new", methods=["GET", "POST"])
@login_required
def new():
    settings = Settings.get()
    if request.method == "POST":
        form = request.form
        try:
            driver_id = current_user.id
            if current_user.is_admin and form.get("driver_id", type=int):
                driver_id = form.get("driver_id", type=int)
                if db.session.get(User, driver_id) is None:
                    raise rules.RuleError("Driver not found.")
            distance = rules.parse_distance(form.get("distance_km"))
            delivery = Delivery(
                driver_id=driver_id,
                date=rules.parse_date(form.get("date")) if form.get("date") else rules.today(),
                customer_name=rules.required_text(form.get("customer_name"), 80, "Customer name"),
                address=rules.required_text(form.get("address"), 400, "Address"),
                eircode=rules.normalise_eircode(form.get("eircode")),
                phone=rules.validate_phone(form.get("phone")),
                distance_km=distance,
                fee_cents=rules.calculate_fee_cents(distance, settings.base_fee_cents, settings.per_km_cents),
                paid=bool(form.get("paid")),
                notes=rules.optional_text(form.get("notes"), 500),
            )
            db.session.add(delivery)
            db.session.commit()
            flash(f"Delivery for {delivery.customer_name} saved.", "success")
            return redirect(url_for("deliveries.index"))
        except rules.RuleError as error:
            flash(str(error), "error")

    return render_template("deliveries/new.html", settings=settings, drivers=_team(), form=request.form)


@bp.post("/extract")
@login_required
def extract():
    """Turn docket text into suggested form fields (called by static/js/scan.js)."""
    data = request.get_json(silent=True) or {}
    text = str(data.get("text", ""))[:20000]
    return rules.extract_docket(text)


@bp.post("/<int:delivery_id>/status")
@login_required
def update_status(delivery_id):
    delivery = _own_or_admin(delivery_id)
    status = request.form.get("status")
    if status not in DELIVERY_STATUSES:
        flash("Invalid delivery status.", "error")
    else:
        delivery.status = status
        db.session.commit()
        flash(f"{delivery.customer_name}: {delivery.status_label}.", "success")
    return redirect_back("deliveries.index")


@bp.post("/<int:delivery_id>/paid")
@login_required
def update_paid(delivery_id):
    delivery = _own_or_admin(delivery_id)
    delivery.paid = request.form.get("paid") == "1"
    db.session.commit()
    flash(f"{delivery.customer_name}: marked {'paid' if delivery.paid else 'unpaid'}.", "success")
    return redirect_back("deliveries.index")


@bp.route("/export.csv")
@login_required
def export_csv():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "Date",
            "Driver",
            "Customer",
            "Address",
            "Eircode",
            "Phone",
            "Distance (km)",
            "Fee (EUR)",
            "Status",
            "Paid",
            "Notes",
        ]
    )
    for d in filtered_deliveries():
        writer.writerow(
            [
                rules.csv_safe(value)
                for value in (
                    d.date.isoformat(),
                    d.driver.name,
                    d.customer_name,
                    d.address,
                    d.eircode,
                    d.phone,
                    f"{d.distance_km:.2f}",
                    f"{d.fee_cents / 100:.2f}",
                    d.status_label,
                    "Yes" if d.paid else "No",
                    d.notes,
                )
            ]
        )
    filename = f"deliveries-{rules.today().isoformat()}.csv"
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
