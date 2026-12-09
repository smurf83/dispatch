# Security Report: Dispatch

**Scope:** the Flask application in this repository (`dispatch/`, `run.py`), its Jinja templates, and its
Python dependencies. **Date:** 9 December 2026. **Branch:** `claude/trusting-franklin-o599xp`.

## 1. Summary

| | Before | After |
|---|---|---|
| Real issues found | **2** | **0** |
| Bandit findings (application code, all severities) | 1 | 0 |
| Semgrep findings (registry `p/python` + `p/flask`, 151 rules) | 0 | 0 |
| Semgrep findings (3 custom rules written for this app) | 1 | 0 |
| pip-audit known vulnerabilities (14 runtime / 19 dev packages) | 0 | 0 |
| Suppressions in application code | 0 | 0 |
| Tests passing | 37 | 38 (one regression test added) |

Two real issues were found and fixed:

1. **A fixed fallback `SECRET_KEY`** (Bandit B105). If the app were ever deployed without `SECRET_KEY`, anyone
   could forge login cookies with the publicly known fallback value.
2. **`app.run(debug=True)` in `run.py`.** No scanner reported it. Bandit's B201 and Semgrep's Flask rule both
   missed it, for reasons explained in section 3.2. I found it by reading the code, then wrote a custom Semgrep
   rule that catches it so it can't come back.

Neither was exploitable on the live PythonAnywhere site, because that deployment sets its own `SECRET_KEY` and
never executes the `debug=True` line. Both were one configuration mistake away from serious, so both were fixed
rather than suppressed.

## 2. Method

| Tool | Version | Command | What it checks |
|---|---|---|---|
| Bandit | 1.9.4 | `bandit -r . -x ./.venv,./tests` | Known-risky Python patterns (secrets, injection, debug, weak crypto) |
| Semgrep | 1.188.0 | `semgrep scan --config p/python --config p/flask --config security/semgrep-rules/ --metrics=off` | Community rule packs plus our own rules, run locally (no code uploaded) |
| pip-audit | 2.10.1 | `pip-audit -r requirements.txt` and `-r requirements-dev.txt` | Direct **and transitive** dependencies against the PyPI/OSV advisory database |
| Ruff | 0.17.6 | `ruff check .` (rule set `S` = Bandit checks) | Already in CI; overlaps with Bandit |
| Manual review | | Read `run.py`, `config.py`, auth and access-control code | What scanners can't see |

**Baseline first.** The "before" results were saved and committed before any fix
(commit `b59a69a`): `security/bandit-before.json`, `security/semgrep-before.json`,
`security/semgrep-custom-before.json`, `security/pip-audit-before.json`, `security/pip-audit-dev-before.json`.
The matching `*-after.json` files were produced after the fixes. Semgrep's registry rules were run in GitHub
Actions, because the development container could not reach semgrep.dev. The custom rules and the other tools
were run locally and in CI.

All three scanners now run on every push and pull request (`.github/workflows/ci.yml`, job "Security scans").
Bandit fails the build on medium severity or above, Semgrep on any finding, and pip-audit on any known
vulnerability.

## 3. Triage of every finding

| # | Tool / ID | Location | What it means | Real? | Action |
|---|---|---|---|---|---|
| 1 | Bandit **B105** (low / medium confidence) | `dispatch/config.py:5` | Possible hardcoded password: `SECRET_KEY` fell back to `"dev-only-change-me"` | **Yes, conditionally** | **Fixed** (3.1) |
| 2 | *None:* missed by Bandit B201 and Semgrep `p/flask`. Found by manual review; now custom rule `app-run-with-debug-true` | `run.py:9` | `app.run(debug=True)` enables the Werkzeug debugger | **Yes, conditionally** | **Fixed** (3.2) |
| 3 | Bandit **B101** ×58 | `tests/` | Use of `assert` | **No** | `tests/` excluded (section 4) |
| 4 | Bandit **B105** ×3 | `tests/` | "Hardcoded passwords" | **No** | Test fixture passwords (`correct-horse`) for throwaway test databases; `tests/` excluded (section 4) |
| 5 | Semgrep `p/python` + `p/flask` | 20 Python files | No findings | n/a | None |
| 6 | pip-audit | 14 runtime, 19 dev packages | No known vulnerabilities | n/a | None (section 5) |

### 3.1 Fixed fallback secret key (Bandit B105)

**Why it's real.** Flask signs the session cookie with `SECRET_KEY`, and Flask-Login stores the logged-in user's
id in that cookie. Anyone who knows the key can make a valid cookie for any user id, which means logging in as
any Admin. The fallback value was in the source code on a public GitHub repository, so it was effectively public.
The only protection was that every deployment remembered to set `SECRET_KEY`. Bandit rated it low severity, and
in isolation it is. In context, the consequence is full account takeover.

**Why it wasn't exploited.** The PythonAnywhere WSGI file sets its own random `SECRET_KEY`, so the fallback was
never used on the live site.

**Fix.** The fallback string was removed. If `SECRET_KEY` is missing, `create_app()` generates a random 256-bit
key with `secrets.token_hex(32)` and logs a warning. The worst case is now that users must log in again after a
restart. Regression test: `test_missing_secret_key_gets_random_key_not_a_fixed_default`.

**Rejected alternative:** a `# nosec B105` comment. It would have produced a clean scan without removing the risk.

### 3.2 `app.run(debug=True)`: the finding no scanner reported

**Why it's real.** The Werkzeug debugger shows an interactive Python console in the browser when an error
happens. On a reachable host, that is remote code execution: a visitor can run any code on the server.

**Exposure.** Low in practice. The line only runs when someone starts the app with `python run.py`, which binds
to `127.0.0.1` (this machine only). On PythonAnywhere, the WSGI file imports `app` and the `if __name__ ==
"__main__"` block never executes. But anyone who copied the file to a server, or added `host="0.0.0.0"`, would
have had RCE.

**Why the scanners missed it.** Bandit's B201 only checks files that import `flask`, and Semgrep's
Flask debug rule only fires when it can see the app created with `Flask(...)` in the same file. Dispatch builds its
app in `create_app()` (the application-factory pattern), so `run.py` imports neither. The line was written on
2 December and passed Ruff, 37 tests, CI and two security scanners. **A clean scan is not proof of secure
code.**

**Fix.** Debug mode is now off unless explicitly requested: `app.run(debug=os.environ.get("FLASK_DEBUG") == "1")`.
To stop it coming back, I wrote the custom Semgrep rule `app-run-with-debug-true`
(`security/semgrep-rules/dispatch.yml`). It matches `.run(..., debug=True, ...)` and `.debug = True` on any
object. Run against the baseline commit it reports `run.py:9` (`semgrep-custom-before.json`); after the fix it
reports nothing.

## 4. Exclusions and suppressions, justified

There are **no suppressions** (`# nosec`, `# noqa: S…`) in application code. There is one exclusion:

**`tests/` is excluded from Bandit** (`-x ./.venv,./tests`), and Ruff's `S101/S105/S106` rules are switched off
for `tests/**` in `pyproject.toml`. Justification:
- **B101 (`assert`):** Bandit warns because Python strips `assert` when run with `-O`, so asserts must not
  enforce security in application code. In pytest, `assert` *is* the test, and tests never run with `-O`.
  The application code has zero asserts (Bandit reports none outside `tests/`).
- **B105 in tests:** the "passwords" are fixed values used to register users in temporary test databases that
  are deleted after each test. They protect nothing.
- **Evidence the exclusion hides nothing else:** scanning with `tests/` included gives exactly 58 × B101 and
  3 × B105, all of them the cases above.

`.venv` is excluded because it contains third-party packages, which pip-audit checks instead (section 5).

## 5. Dependencies (supply chain)

- All runtime dependencies are **pinned to exact versions** in `requirements.txt`, so the deployed versions
  are known. pip-audit resolved the full tree: **14 packages** at runtime (6 direct + 8 transitive) and **19**
  including dev tools. **0 known vulnerabilities** in either.
- CI re-runs pip-audit on every push, so a newly published advisory against a pinned version will fail the build.
- **No compensating controls were needed**, because nothing was unfixable. The plan if one appears: upgrade to a
  fixed version, run pytest, and re-scan. If no fix exists, document the advisory, check whether Dispatch uses the
  affected function, and add a control. For example, for a vulnerable request parser, Dispatch already caps
  request bodies at 1 MB (`MAX_CONTENT_LENGTH`).

**Gap pip-audit cannot see: Tesseract.js.** The docket scanner loads `tesseract.js@5.1.1` from the jsDelivr CDN
in the user's browser, and Tesseract then downloads its worker, WebAssembly and language data. pip-audit only
checks Python packages, so this JavaScript dependency is not audited.
- *Current controls:* the version is pinned in the URL; it runs only on the New Delivery page; it handles only
  the image the user picked; and images are never uploaded.
- *Residual risk:* a compromised CDN could serve malicious JavaScript to logged-in users.
- *Recommendation:* add a Subresource Integrity (`integrity="sha384-…"`) hash to the script, or self-host the
  files in `dispatch/static/`.

## 6. Secrets in Git history

All 13 commits were searched for API keys, tokens, private keys and password assignments
(`git log --all -p` with patterns for AWS, GitHub, Slack, Google and OpenAI-style keys, PEM private keys and
`password = "…"`). **No real secret has ever been committed.** The removed `dev-only-change-me` string was a
placeholder that never protected a real deployment, so there was nothing to rotate. The production
`SECRET_KEY` exists only in the PythonAnywhere WSGI file, outside Git.

## 7. Controls already in place (what the scanners confirmed by finding nothing)

| Risk | Control | Where |
|---|---|---|
| SQL injection | All queries use SQLAlchemy expressions with bound parameters; no SQL strings are built | `*/routes.py` |
| Cross-site scripting | Jinja auto-escaping on; no `|safe` or `Markup()` (enforced by two custom Semgrep rules) | `templates/` |
| Cross-site request forgery | Flask-WTF `CSRFProtect` on every POST, including the JSON extract endpoint | `extensions.py`, `base.html` |
| Password storage | Werkzeug salted hashing (`generate_password_hash`); minimum 8 characters | `models.py`, `rules.py` |
| Broken access control | `admin_required` on admin routes; drivers' queries filtered to their own records; other users' records return 404. Covered by tests | `helpers.py`, `test_routes.py` |
| Open redirect | `next=` only accepted if it's a path on this site. Tested | `helpers.is_safe_path` |
| CSV / formula injection | Exported cells starting with `= + - @` are neutralised | `rules.csv_safe` |
| Session theft over HTTP | `HttpOnly`, `SameSite=Lax`, `Secure` cookies on HTTPS (`SECURE_COOKIES=1`), Force HTTPS on host | `config.py`, `DEPLOY.md` |
| Oversized requests | 1 MB request cap; docket text capped at 20,000 characters | `config.py`, `deliveries/routes.py` |

## 8. Known limitations (not fixed, accepted for this MVP)

- **No login rate limiting:** passwords can be guessed repeatedly. Mitigation would be Flask-Limiter on
  `/login`.
- **No password reset or email verification:** a forgotten password can't be reset in the app (an Admin would
  have to clear the user's password in the database so they can register again). There is also no way to
  remove a team member yet.
- **Tesseract.js from a CDN without an integrity hash** (section 5).
- **Scanner coverage:** the registry rules scanned the 20 Python files only. The 11 templates are covered by the
  custom `|safe` rule (31 files in total) and manual review; `static/js/scan.js` by manual review only.

## 9. Proof nothing broke

- `pytest`: 37 passed before; **38 passed** after each fix (one regression test added).
- `ruff check .` and `ruff format --check .`: clean.
- GitHub Actions on the fix commit: Ruff, Tests (Python 3.11 and 3.13) and Security scans all green ([run 48406304922](https://github.com/smurf83/dispatch/actions/runs/48406304922)).
  Semgrep there ran 154 rules (151 registry + 3 custom) on 31 files: 0 findings (`security/semgrep-after.json`).

## 10. Reproduce

```sh
pip install -r requirements-dev.txt semgrep
bandit -r . -x ./.venv,./tests
semgrep scan --config p/python --config p/flask --config security/semgrep-rules/ --metrics=off
pip-audit -r requirements.txt
pytest
```
