"""Team management (Admins only): add people and change their access."""

from flask import Blueprint, flash, redirect, render_template, request, url_for

from .. import rules
from ..extensions import db
from ..helpers import admin_required
from ..models import ADMIN_ROLES, User

bp = Blueprint("team", __name__, url_prefix="/team")


@bp.route("/")
@admin_required
def index():
    members = db.session.scalars(db.select(User).order_by(User.name)).all()
    return render_template("team/index.html", members=members)


@bp.post("/add")
@admin_required
def add():
    try:
        email = rules.validate_email(request.form.get("email"))
        if db.session.scalar(db.select(User).filter_by(email=email)):
            raise rules.RuleError("This email is already on the team.")
        role = request.form.get("role", "driver")
        if role not in ("admin", "driver"):
            raise rules.RuleError("Choose Admin or Driver access.")
        member = User(
            name=rules.required_text(request.form.get("name"), 80, "Name"),
            email=email,
            phone=rules.validate_phone(request.form.get("phone")),
            role=role,
        )
        db.session.add(member)
        db.session.commit()
        flash(f"{member.name} added. They can now register with {email}.", "success")
    except rules.RuleError as error:
        flash(str(error), "error")
    return redirect(url_for("team.index"))


@bp.post("/<int:user_id>/role")
@admin_required
def change_role(user_id):
    member = db.get_or_404(User, user_id)
    role = request.form.get("role")
    try:
        if member.is_sample:
            raise rules.RuleError("Example team members can't be changed.")
        if member.role == "superuser":
            raise rules.RuleError("Super User access is managed in the app's configuration.")
        if role not in ("admin", "driver"):
            raise rules.RuleError("Choose Admin or Driver access.")
        if role == "driver" and member.is_admin:
            other_admins = db.session.scalar(
                db.select(db.func.count(User.id)).where(User.role.in_(ADMIN_ROLES), User.id != member.id)
            )
            if other_admins == 0:
                raise rules.RuleError("The team must keep at least one Admin.")
        member.role = role
        db.session.commit()
        flash(f"{member.name} is now {member.role_label}.", "success")
    except rules.RuleError as error:
        flash(str(error), "error")
    return redirect(url_for("team.index"))
