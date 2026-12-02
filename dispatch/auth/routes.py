"""Register, log in and log out.

Who can register:
- The very first person to register becomes an Admin.
- After that, only people an Admin has added on the Team page (matched by email),
  plus anyone listed in the SUPERUSER_EMAILS setting.
"""

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from .. import rules
from ..extensions import db
from ..helpers import is_safe_path, is_superuser_email
from ..models import User

bp = Blueprint("auth", __name__)


def _no_users_yet():
    return db.session.scalar(db.select(db.func.count(User.id))) == 0


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("main.overview"))

    first_user = _no_users_yet()
    if request.method == "POST":
        try:
            email = rules.validate_email(request.form.get("email"))
            name = request.form.get("name", "").strip()
            password = rules.validate_password(request.form.get("password", ""), request.form.get("confirm", ""))
            user = db.session.scalar(db.select(User).filter_by(email=email))

            if user and user.has_password:
                raise rules.RuleError("This email already has an account. Please log in.")
            if user:  # added by an Admin, registering for the first time
                if name:
                    user.name = rules.required_text(name, 80, "Name")
            elif first_user or is_superuser_email(email):
                user = User(name=rules.required_text(name, 80, "Name"), email=email, role="admin")
                db.session.add(user)
            else:
                raise rules.RuleError(
                    "This email isn't on the team yet. Ask your manager to add you on the Team page."
                )

            if is_superuser_email(email):
                user.role = "superuser"
            user.set_password(password)
            db.session.commit()
            login_user(user)
            flash(f"Welcome, {user.name}!", "success")
            return redirect(url_for("main.overview"))
        except rules.RuleError as error:
            db.session.rollback()
            flash(str(error), "error")

    return render_template("auth/register.html", first_user=first_user)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.overview"))
    if _no_users_yet():
        return redirect(url_for("auth.register"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = db.session.scalar(db.select(User).filter_by(email=email))
        if user is None or not user.check_password(request.form.get("password", "")):
            flash("Incorrect email or password.", "error")
        else:
            if is_superuser_email(email) and user.role != "superuser":
                user.role = "superuser"
                db.session.commit()
            login_user(user, remember=bool(request.form.get("remember")))
            target = request.args.get("next")
            return redirect(target if is_safe_path(target) else url_for("main.overview"))

    return render_template("auth/login.html")


@bp.post("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))
