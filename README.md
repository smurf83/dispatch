# Dispatch: Driver Desk

A responsive web app for small delivery teams in Ireland, built with **Python, Flask and SQLite**.
Managers schedule shifts, drivers set their availability and log deliveries, and everyone can see
what they've earned.

## Features

- **Team:** the first person to register becomes an Admin. Admins add team members by email
  and choose Driver or Admin access. Each person then registers with that email to set a password.
- **Schedule:** drivers add their availability (date, times, locations). Admins create shifts and
  assign them. A driver can only be assigned when their availability covers the whole shift and its
  location, and never to overlapping shifts. Drivers can decline their own shifts or request to cover
  open ones, and Admins approve or reject those requests.
- **Deliveries:** log a delivery by typing it in, pasting docket text, or photographing the docket
  (read in the browser with Tesseract.js). Links open Google Maps or Apple Maps directions, and a
  button calls the customer. Each delivery has a status (pending / on the way / delivered / failed)
  and a paid/unpaid flag. The list can be searched and filtered, and exported as CSV.
- **Earnings:** configurable base fee + per-km rate. The fee is fixed when a delivery is saved,
  so later rate changes don't alter it. Totals are shown by week, month or all time, per driver and per day.
- **Example data:** Admins can load example drivers, shifts and deliveries, and remove them again.
- **Access control:** drivers only see their own deliveries and availability. Admins see everything.

## Run it locally

You need Python 3.11 or newer.

```sh
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python run.py                    # or, with the debugger: FLASK_DEBUG=1 python run.py
```

Open http://127.0.0.1:5000 and create the first account (it becomes the Admin).
The SQLite database is created automatically at `instance/dispatch.sqlite`.
Delete that file to start again with an empty database.

Run the tests:

```sh
pytest
```

Check code style and common mistakes with [Ruff](https://docs.astral.sh/ruff/) (settings are in `pyproject.toml`):

```sh
ruff check .          # lint: unused imports, likely bugs, security issues, import order
ruff check . --fix    # fix what can be fixed automatically
ruff format .         # reformat code to a consistent style
```

## Security scanning

Three scanners run on every push in GitHub Actions (`.github/workflows/ci.yml`), and can be run locally:

```sh
bandit -r . -x ./.venv,./tests -ll                                   # Python security issues
pip-audit -r requirements-dev.txt                                    # known vulnerabilities in dependencies
pip install semgrep                                                  # Linux, macOS or PythonAnywhere
semgrep scan --config p/python --config p/flask --config security/semgrep-rules/ --metrics=off
```

`security/semgrep-rules/dispatch.yml` holds custom Semgrep rules written for this app. The before/after scan
results are in `security/`, and the triage and fixes are written up in
[`docs/security-report.md`](docs/security-report.md).

## Settings

Set these as environment variables (all optional for local development):

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Signs login sessions and form tokens. **Set a long random value in production.** If it's missing, a random key is generated at startup, so logins reset whenever the app restarts. |
| `FLASK_DEBUG` | Set to `1` to turn on the debugger when running `python run.py`. **Never on a public host:** the debugger lets visitors run code on the server. |
| `SECURE_COOKIES` | Set to `1` when served over HTTPS so login cookies are never sent over plain HTTP. |
| `SUPERUSER_EMAILS` | Comma-separated emails that always get Super User access when they sign in. |
| `DATABASE_URL` | Use a different SQLite file, e.g. `sqlite:////home/me/dispatch.sqlite`. |

## Project structure

```
run.py                  start the app
dispatch/
  __init__.py           create_app(): config, extensions, blueprints, filters, error pages
  config.py             settings
  extensions.py         SQLAlchemy, Flask-Login, CSRF protection
  models.py             database tables: User, Availability, Shift, CoverRequest, Delivery, Settings
  rules.py              business rules and validation (plain Python, unit tested)
  helpers.py            admin_required decorator, safe redirects
  sample.py             load / remove example data
  auth/ main/ team/ schedule/ deliveries/ earnings/
                        one Flask blueprint per area (routes.py)
  templates/            Jinja HTML templates
  static/               CSS, favicon, scan.js (docket photo reader)
tests/
  test_rules.py         unit tests for rules.py
  test_routes.py        tests that drive the app through HTTP requests
```

## Design notes and limits

- Money is stored as whole cents (integers) to avoid floating-point rounding errors.
- Dates use Irish time (Europe/Dublin). Shifts and availability are single-day: split overnight
  times into two entries. Location matching is case-insensitive exact names.
- Distances are entered by hand; there is no route-distance API or GPS tracking. Recording a
  payment doesn't process any money.
- Docket photos are read in the browser and never uploaded. Only the extracted text is sent to the
  server to suggest form fields. First use downloads Tesseract.js from a CDN (needs internet).
  Always check the extracted fields.
- No email invitations or password reset: an Admin adds people and tells them to register.
- CSV exports contain customer contact details, so share them carefully.
