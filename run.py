"""Start the development server:  python run.py
(or: flask --app run run --debug)

Debug mode is OFF unless you ask for it with FLASK_DEBUG=1, e.g.
    FLASK_DEBUG=1 python run.py
The Werkzeug debugger lets anyone who can reach the page run Python code on
the server, so it must never be switched on where other people can reach it.
On PythonAnywhere this block doesn't run at all: the WSGI file imports `app`.
"""

import os

from dispatch import create_app

app = create_app()

if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
