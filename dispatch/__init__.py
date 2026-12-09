"""Dispatch: delivery driver scheduling and earnings app (Flask + SQLite)."""

import os
import secrets
import sqlite3

from flask import Flask, flash, redirect, render_template, request, url_for
from flask_wtf.csrf import CSRFError
from sqlalchemy import event
from sqlalchemy.engine import Engine

from . import rules
from .config import Config
from .extensions import csrf, db, login_manager


@event.listens_for(Engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, _record):
    # SQLite ignores FOREIGN KEY constraints unless this is switched on per connection.
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    os.makedirs(app.instance_path, exist_ok=True)
    if not app.config.get("SQLALCHEMY_DATABASE_URI"):
        app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + os.path.join(app.instance_path, "dispatch.sqlite")

    if not app.config.get("SECRET_KEY"):
        # Never fall back to a fixed, publicly known key: anyone who knew it could forge
        # login cookies. A random key is safe, but logins reset whenever the app restarts.
        app.config["SECRET_KEY"] = secrets.token_hex(32)
        app.logger.warning("SECRET_KEY is not set, so a random key is being used. Set it in production.")

    db.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please log in to continue."
    login_manager.login_message_category = "info"

    from .models import User

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    from .auth.routes import bp as auth_bp
    from .deliveries.routes import bp as deliveries_bp
    from .earnings.routes import bp as earnings_bp
    from .main.routes import bp as main_bp
    from .schedule.routes import bp as schedule_bp
    from .team.routes import bp as team_bp

    for blueprint in (auth_bp, main_bp, team_bp, schedule_bp, deliveries_bp, earnings_bp):
        app.register_blueprint(blueprint)

    _register_template_helpers(app)
    _register_error_handlers(app)

    with app.app_context():
        db.create_all()  # creates any missing tables; existing data is left alone

    return app


def _register_template_helpers(app):
    from .models import DELIVERY_STATUSES

    @app.template_filter("euro")
    def euro(cents):
        return f"€{(cents or 0) / 100:,.2f}"

    @app.template_filter("nice_date")
    def nice_date(value):
        return f"{value:%a} {value.day} {value:%b}"

    @app.template_filter("hm")
    def hm(value):
        return value.strftime("%H:%M")

    @app.context_processor
    def inject_globals():
        return {"today": rules.today(), "DELIVERY_STATUSES": DELIVERY_STATUSES}


def _register_error_handlers(app):
    @app.errorhandler(403)
    def forbidden(_error):
        return render_template("errors.html", code=403, message="You don't have access to that page."), 403

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("errors.html", code=404, message="That page or record doesn't exist."), 404

    @app.errorhandler(413)
    def too_large(_error):
        return render_template("errors.html", code=413, message="That request was too large."), 413

    @app.errorhandler(CSRFError)
    def csrf_error(_error):
        if request.is_json:
            return {"error": "Your session expired. Refresh the page and try again."}, 400
        flash("Your form expired. Please try again.", "error")
        return redirect(request.referrer or url_for("main.overview"))
