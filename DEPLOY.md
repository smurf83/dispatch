# Deploying Dispatch to PythonAnywhere

This puts the app online at `https://YOURUSERNAME.pythonanywhere.com` on PythonAnywhere's free plan.
It takes about 15 minutes. Replace `YOURUSERNAME` everywhere below with your PythonAnywhere username.

## 1. Create an account

Sign up for a free "Beginner" account at https://www.pythonanywhere.com.

## 2. Get the code

Open **Consoles → Bash** and run:

```sh
git clone https://github.com/smurf83/dispatch.git
cd dispatch
git checkout claude/trusting-franklin-o599xp   # skip this line once the code is merged to main
```

## 3. Create a virtualenv and install the packages

Still in the Bash console:

```sh
python3.13 -m venv ~/.virtualenvs/dispatch
source ~/.virtualenvs/dispatch/bin/activate
pip install -r requirements.txt
```

Then generate a secret key and copy the output somewhere safe (you'll paste it in step 5):

```sh
python -c "import secrets; print(secrets.token_hex(32))"
```

## 4. Create the web app

1. Open the **Web** tab and click **Add a new web app**.
2. Click **Next**, choose **Manual configuration** (not "Flask"), then **Python 3.13**.
3. On the web app's page, fill in:
   - **Source code:** `/home/YOURUSERNAME/dispatch`
   - **Working directory:** `/home/YOURUSERNAME/dispatch`
   - **Virtualenv:** `/home/YOURUSERNAME/.virtualenvs/dispatch`
   - **Static files:** add URL `/static/` with directory `/home/YOURUSERNAME/dispatch/dispatch/static`
4. Turn on **Force HTTPS**.

## 5. Edit the WSGI file

On the Web tab, click the link to the **WSGI configuration file**
(`/var/www/YOURUSERNAME_pythonanywhere_com_wsgi.py`). Delete everything in it and paste:

```python
import os
import sys

project = "/home/YOURUSERNAME/dispatch"
if project not in sys.path:
    sys.path.insert(0, project)

os.environ["SECRET_KEY"] = "PASTE-THE-KEY-FROM-STEP-3"
os.environ["SECURE_COOKIES"] = "1"
# Optional: emails that always get Super User access, comma-separated
# os.environ["SUPERUSER_EMAILS"] = "you@example.com"

from run import app as application  # noqa: E402
```

This file lives only on PythonAnywhere and is not in Git, so the secret key stays private.
Click **Save**.

## 6. Start it

Go back to the **Web** tab, click the green **Reload** button, then open
`https://YOURUSERNAME.pythonanywhere.com`. Create the first account: it becomes the Admin.

The SQLite database is created automatically at `/home/YOURUSERNAME/dispatch/instance/dispatch.sqlite`.

## Updating after code changes

```sh
cd ~/dispatch
git pull
source ~/.virtualenvs/dispatch/bin/activate
pip install -r requirements.txt   # only needed if requirements.txt changed
```

Then click **Reload** on the Web tab. Your database is not touched by `git pull`.

## Good to know

- **Keep it running:** free web apps switch off after 3 months unless you log in and click
  **"Run until 3 months from today"** on the Web tab. PythonAnywhere emails you before this happens.
- **Something broken?** The Web tab links to the **error log**. The last lines usually say what's wrong.
- **Backups:** download `instance/dispatch.sqlite` from the **Files** tab now and then.
  It holds all your data.
- **Fresh start:** delete `instance/dispatch.sqlite` and click **Reload** to get an empty database.
