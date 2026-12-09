"""Small helpers shared by the blueprints."""

from functools import wraps
from urllib.parse import urlparse

from flask import abort, current_app, redirect, request, url_for
from flask_login import current_user, login_required


def admin_required(view):
    """Like @login_required, but also requires an Admin or Super User."""

    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)

    return wrapped


def is_superuser_email(email):
    return (email or "").strip().lower() in current_app.config["SUPERUSER_EMAILS"]


def is_safe_path(target):
    """Only allow redirects to paths on this site (prevents open redirects)."""
    if not target or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return False
    parsed = urlparse(target)
    return not parsed.scheme and not parsed.netloc


def redirect_back(fallback_endpoint, **values):
    """Redirect to the form's hidden `next` field if it's safe, else to fallback."""
    target = request.form.get("next") or request.args.get("next")
    if is_safe_path(target):
        return redirect(target)
    return redirect(url_for(fallback_endpoint, **values))
