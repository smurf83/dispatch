"""Start the development server:  python run.py
(or: flask --app run run --debug)"""

from dispatch import create_app

app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
