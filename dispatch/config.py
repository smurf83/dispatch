"""App settings. Values can be overridden with environment variables."""

import os

DEV_SECRET_KEY = "dev-only-change-me"  # noqa: S105 - placeholder for local development only


def _email_set(raw):
    return {email.strip().lower() for email in raw.split(",") if email.strip()}


class Config:
    # Used to sign session cookies and CSRF tokens. Set a long random value in production.
    SECRET_KEY = os.environ.get("SECRET_KEY", DEV_SECRET_KEY)

    # SQLite database file. Left empty here so create_app() can place it in the
    # Flask "instance" folder (instance/dispatch.sqlite).
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL")

    # Comma-separated emails that always get Super User access when they sign in,
    # e.g. SUPERUSER_EMAILS="you@example.com,other@example.com"
    SUPERUSER_EMAILS = _email_set(os.environ.get("SUPERUSER_EMAILS", ""))

    # Reject request bodies larger than 1 MB.
    MAX_CONTENT_LENGTH = 1024 * 1024

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    # Set SECURE_COOKIES=1 when the site is served over HTTPS (e.g. on PythonAnywhere)
    # so login cookies are never sent over plain HTTP. Leave unset for local development.
    SESSION_COOKIE_SECURE = os.environ.get("SECURE_COOKIES") == "1"
    REMEMBER_COOKIE_SECURE = SESSION_COOKIE_SECURE
