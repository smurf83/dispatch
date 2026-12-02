import pytest

from dispatch import create_app
from dispatch.extensions import db
from dispatch.models import User

PASSWORD = "correct-horse"


@pytest.fixture
def app(tmp_path):
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test",
            "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'test.sqlite'}",
            "SUPERUSER_EMAILS": {"boss@example.com"},
        }
    )
    yield app
    with app.app_context():
        db.engine.dispose()


@pytest.fixture
def client(app):
    return app.test_client()


class Actions:
    """Shortcuts for driving the app through HTTP like a user would."""

    def __init__(self, client, app):
        self.client, self.app = client, app

    def register(self, email, name="", password=PASSWORD):
        return self.client.post(
            "/register",
            data={
                "name": name,
                "email": email,
                "password": password,
                "confirm": password,
            },
            follow_redirects=True,
        )

    def login(self, email, password=PASSWORD):
        return self.client.post("/login", data={"email": email, "password": password}, follow_redirects=True)

    def logout(self):
        return self.client.post("/logout", follow_redirects=True)

    def add_member(self, name, email, role="driver"):
        return self.client.post("/team/add", data={"name": name, "email": email, "role": role}, follow_redirects=True)

    def user_id(self, email):
        with self.app.app_context():
            return db.session.scalar(db.select(User.id).filter_by(email=email))

    def post(self, url, **data):
        return self.client.post(url, data=data, follow_redirects=True)


@pytest.fixture
def act(client, app):
    return Actions(client, app)


@pytest.fixture
def admin_and_driver(act):
    """An admin (logged out afterwards) and a registered driver (left logged in)."""
    act.register("admin@example.com", name="Ann Admin")
    act.add_member("Dan Driver", "dan@example.com")
    act.logout()
    act.register("dan@example.com")
    return act
