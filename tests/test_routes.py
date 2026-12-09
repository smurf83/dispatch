from datetime import timedelta

from dispatch import rules
from dispatch.extensions import db
from dispatch.models import CoverRequest, Delivery, Shift, User

TOMORROW = (rules.today() + timedelta(days=1)).isoformat()


def get_user(app, email):
    with app.app_context():
        return db.session.scalar(db.select(User).filter_by(email=email))


# --- Accounts ----------------------------------------------------------------


def test_pages_require_login(client):
    for url in ("/", "/schedule/", "/deliveries/", "/earnings/", "/team/"):
        response = client.get(url)
        assert response.status_code == 302 and "/login" in response.location


def test_first_user_becomes_admin(act, app):
    response = act.register("admin@example.com", name="Ann Admin")
    assert b"Welcome, Ann Admin" in response.data
    assert get_user(app, "admin@example.com").role == "admin"


def test_stranger_cannot_register(act):
    act.register("admin@example.com", name="Ann")
    act.logout()
    response = act.register("stranger@example.com", name="Stranger")
    assert b"isn&#39;t on the team" in response.data


def test_added_member_can_register_and_log_in(admin_and_driver, app):
    act = admin_and_driver
    dan = get_user(app, "dan@example.com")
    assert dan.role == "driver" and dan.has_password and dan.name == "Dan Driver"
    act.logout()
    assert b"Incorrect email or password" in act.login("dan@example.com", "wrong-password").data
    assert b"Hi, Dan" in act.login("dan@example.com").data


def test_cannot_register_twice(admin_and_driver):
    act = admin_and_driver
    act.logout()
    assert b"already has an account" in act.register("dan@example.com").data


def test_superuser_email_from_config(act, app):
    act.register("admin@example.com", name="Ann")
    act.logout()
    act.register("boss@example.com", name="The Boss")
    assert get_user(app, "boss@example.com").role == "superuser"


def test_login_ignores_external_next(admin_and_driver):
    act = admin_and_driver
    act.logout()
    response = act.client.post(
        "/login?next=https://evil.example", data={"email": "dan@example.com", "password": "correct-horse"}
    )
    assert response.location == "/"


# --- Team ----------------------------------------------------------------------


def test_driver_cannot_open_team_page(admin_and_driver):
    assert admin_and_driver.client.get("/team/").status_code == 403
    assert admin_and_driver.post("/team/add", name="X", email="x@example.com").status_code == 403


def test_last_admin_cannot_be_demoted(act, app):
    act.register("admin@example.com", name="Ann")
    admin_id = act.user_id("admin@example.com")
    response = act.post(f"/team/{admin_id}/role", role="driver")
    assert b"at least one Admin" in response.data
    assert get_user(app, "admin@example.com").role == "admin"


def test_duplicate_member_rejected(act):
    act.register("admin@example.com", name="Ann")
    act.add_member("Dan", "dan@example.com")
    assert b"already on the team" in act.add_member("Dan again", "DAN@example.com").data


# --- Schedule ----------------------------------------------------------------------


def add_availability(act, start="09:00", end="23:00", locations="Rathmines"):
    return act.post("/schedule/availability", date=TOMORROW, start=start, end=end, locations=locations)


def test_assignment_requires_availability(admin_and_driver, app):
    act = admin_and_driver
    act.logout()
    act.login("admin@example.com")
    dan_id = act.user_id("dan@example.com")
    response = act.post(
        "/schedule/shifts", date=TOMORROW, start="10:00", end="15:00", location="Rathmines", driver_id=dan_id
    )
    assert b"availability must cover" in response.data
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(Shift.id))) == 0


def test_cover_request_flow(admin_and_driver, app):
    act = admin_and_driver
    add_availability(act)  # Dan is available tomorrow
    act.logout()
    act.login("admin@example.com")
    act.post("/schedule/shifts", date=TOMORROW, start="10:00", end="15:00", location="rathmines")
    with app.app_context():
        shift_id = db.session.scalar(db.select(Shift.id))

    act.logout()
    act.login("dan@example.com")
    assert b"Request sent" in act.post(f"/schedule/shifts/{shift_id}/cover").data
    assert b"already requested" in act.post(f"/schedule/shifts/{shift_id}/cover").data

    act.logout()
    act.login("admin@example.com")
    with app.app_context():
        request_id = db.session.scalar(db.select(CoverRequest.id))
    assert b"Approved" in act.post(f"/schedule/requests/{request_id}/review", decision="approve").data
    with app.app_context():
        shift = db.session.get(Shift, shift_id)
        assert shift.driver.email == "dan@example.com"
        assert db.session.scalar(db.select(db.func.count(CoverRequest.id))) == 0


def test_overlapping_shift_rejected_and_decline(admin_and_driver, app):
    act = admin_and_driver
    add_availability(act)
    act.logout()
    act.login("admin@example.com")
    dan_id = act.user_id("dan@example.com")
    act.post("/schedule/shifts", date=TOMORROW, start="10:00", end="15:00", location="Rathmines", driver_id=dan_id)
    response = act.post(
        "/schedule/shifts", date=TOMORROW, start="14:00", end="18:00", location="Rathmines", driver_id=dan_id
    )
    assert b"overlapping" in response.data

    act.logout()
    act.login("dan@example.com")
    with app.app_context():
        shift_id = db.session.scalar(db.select(Shift.id))
    act.post(f"/schedule/shifts/{shift_id}/decline")
    with app.app_context():
        assert db.session.get(Shift, shift_id).driver_id is None


def test_driver_cannot_remove_others_availability(admin_and_driver, app):
    act = admin_and_driver
    act.logout()
    act.login("admin@example.com")
    add_availability(act)
    with app.app_context():
        from dispatch.models import Availability

        slot_id = db.session.scalar(db.select(Availability.id))
    act.logout()
    act.login("dan@example.com")
    assert act.post(f"/schedule/availability/{slot_id}/delete").status_code == 404


# --- Deliveries and earnings ------------------------------------------------------


def add_delivery(act, name="Emma Wilson", km="4.2", **extra):
    return act.post(
        "/deliveries/new",
        customer_name=name,
        address="12 Camden Street, Dublin 2",
        eircode="d02 x285",
        phone="087 123 4567",
        distance_km=km,
        **extra,
    )


def test_delivery_fee_is_frozen(act, app):
    act.register("admin@example.com", name="Ann")
    add_delivery(act)
    act.post("/earnings/settings", base_fee="10", per_km="1")
    add_delivery(act, name="Second", km="2")
    with app.app_context():
        fees = {d.customer_name: d.fee_cents for d in db.session.scalars(db.select(Delivery))}
    assert fees == {"Emma Wilson": 623, "Second": 1200}


def test_delivery_validation(act):
    act.register("admin@example.com", name="Ann")
    assert (
        b"Check the Eircode"
        in act.post("/deliveries/new", customer_name="X", address="Y", eircode="nope", distance_km="1").data
    )


def test_drivers_only_see_their_own_deliveries(admin_and_driver, app):
    act = admin_and_driver
    add_delivery(act, name="Dans Customer")
    act.logout()
    act.login("admin@example.com")
    add_delivery(act, name="Admins Customer")
    assert b"Dans Customer" in act.client.get("/deliveries/").data

    act.logout()
    act.login("dan@example.com")
    page = act.client.get("/deliveries/").data
    assert b"Dans Customer" in page and b"Admins Customer" not in page
    with app.app_context():
        admins_delivery = db.session.scalar(db.select(Delivery.id).filter_by(customer_name="Admins Customer"))
    assert act.post(f"/deliveries/{admins_delivery}/paid", paid="1").status_code == 404


def test_status_paid_search_and_csv(act, app):
    act.register("admin@example.com", name="Ann")
    add_delivery(act, name="Emma Wilson")
    add_delivery(act, name="Noah Walsh")
    with app.app_context():
        emma = db.session.scalar(db.select(Delivery.id).filter_by(customer_name="Emma Wilson"))
    act.post(f"/deliveries/{emma}/status", status="delivered")
    act.post(f"/deliveries/{emma}/paid", paid="1")

    page = act.client.get("/deliveries/?q=emma").data
    assert b"Emma Wilson" in page and b"Noah Walsh" not in page

    csv_text = act.client.get("/deliveries/export.csv?paid=paid").data.decode()
    assert "Emma Wilson" in csv_text and "Noah Walsh" not in csv_text
    assert "Delivered" in csv_text and "6.23" in csv_text

    earnings = act.client.get("/earnings/?period=all").data
    assert "€12.46".encode() in earnings  # two deliveries at €6.23


def test_extract_endpoint(act):
    act.register("admin@example.com", name="Ann")
    response = act.client.post("/deliveries/extract", json={"text": "Customer: Emma\n12 Camden Street\nD02 X285"})
    assert response.get_json()["eircode"] == "D02X285"


# --- Example data -----------------------------------------------------------------


def test_load_and_clear_sample_data(act, app):
    act.register("admin@example.com", name="Ann")
    act.add_member("Real Driver", "real@example.com")
    act.post("/sample/load")
    for url in ("/", "/schedule/", "/deliveries/", "/earnings/", "/team/"):
        assert act.client.get(url).status_code == 200, url
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(User.id)).where(User.is_sample)) == 3
    assert b"already loaded" in act.post("/sample/load").data

    act.post("/sample/clear")
    with app.app_context():
        assert {u.email for u in db.session.scalars(db.select(User))} == {"admin@example.com", "real@example.com"}
        assert db.session.scalar(db.select(db.func.count(Delivery.id))) == 0


# --- Security settings -----------------------------------------------------------


def test_missing_secret_key_gets_random_key_not_a_fixed_default(tmp_path, monkeypatch):
    from dispatch import create_app
    from dispatch.config import Config

    monkeypatch.setattr(Config, "SECRET_KEY", None)
    keys = set()
    for i in range(2):
        app = create_app({"SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / f'k{i}.sqlite'}"})
        keys.add(app.config["SECRET_KEY"])
        with app.app_context():
            db.engine.dispose()
    assert len(keys) == 2  # a fresh random key each time, never a guessable constant
    assert all(len(key) == 64 for key in keys)
