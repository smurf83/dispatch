"""Database tables (SQLite, through SQLAlchemy).

Money is stored as whole cents (integers) so that sums never pick up
floating-point rounding errors. Templates format cents with the `euro` filter.
"""

from datetime import datetime, timezone

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db

ADMIN_ROLES = ("superuser", "admin")
ROLE_LABELS = {"superuser": "Super User", "admin": "Admin", "driver": "Driver"}
DELIVERY_STATUSES = {
    "pending": "Pending",
    "enroute": "On the way",
    "delivered": "Delivered",
    "failed": "Failed",
}


def utcnow():
    return datetime.now(timezone.utc)


class User(UserMixin, db.Model):
    """A team member. Admins add people by email; each person then registers
    with that email to set a password."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    email = db.Column(db.String(160), unique=True, nullable=False, index=True)
    phone = db.Column(db.String(25), nullable=False, default="")
    role = db.Column(db.String(10), nullable=False, default="driver")
    password_hash = db.Column(db.String(255))
    is_sample = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    @property
    def is_admin(self):
        return self.role in ADMIN_ROLES

    @property
    def role_label(self):
        return ROLE_LABELS.get(self.role, self.role.title())

    @property
    def has_password(self):
        return bool(self.password_hash)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return bool(self.password_hash) and check_password_hash(self.password_hash, password)


class Availability(db.Model):
    """A block of time on one day when a driver can work, and where."""

    __tablename__ = "availability"

    id = db.Column(db.Integer, primary_key=True)
    driver_id = db.Column(db.ForeignKey("users.id"), nullable=False, index=True)
    date = db.Column(db.Date, nullable=False, index=True)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    locations = db.Column(db.String(200), nullable=False)  # comma-separated, e.g. "Rathmines, Dublin City"
    is_sample = db.Column(db.Boolean, nullable=False, default=False)

    driver = db.relationship("User")

    @property
    def location_list(self):
        return [loc.strip() for loc in self.locations.split(",") if loc.strip()]


class Shift(db.Model):
    """A shift a manager creates. With no driver it is "open" and drivers
    can ask to cover it."""

    __tablename__ = "shifts"

    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.Date, nullable=False, index=True)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    location = db.Column(db.String(80), nullable=False)
    driver_id = db.Column(db.ForeignKey("users.id"), index=True)
    is_sample = db.Column(db.Boolean, nullable=False, default=False)

    driver = db.relationship("User")
    requests = db.relationship("CoverRequest", back_populates="shift", cascade="all, delete-orphan")

    @property
    def is_open(self):
        return self.driver_id is None


class CoverRequest(db.Model):
    """A driver asking to take an open shift. An admin approves or rejects it."""

    __tablename__ = "cover_requests"
    __table_args__ = (db.UniqueConstraint("shift_id", "driver_id"),)

    id = db.Column(db.Integer, primary_key=True)
    shift_id = db.Column(db.ForeignKey("shifts.id"), nullable=False, index=True)
    driver_id = db.Column(db.ForeignKey("users.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    shift = db.relationship("Shift", back_populates="requests")
    driver = db.relationship("User")


class Delivery(db.Model):
    """One delivery. The fee is calculated when the delivery is created and
    then kept, so later changes to the fee settings don't alter it."""

    __tablename__ = "deliveries"

    id = db.Column(db.Integer, primary_key=True)
    driver_id = db.Column(db.ForeignKey("users.id"), nullable=False, index=True)
    date = db.Column(db.Date, nullable=False, index=True)
    customer_name = db.Column(db.String(80), nullable=False)
    address = db.Column(db.String(400), nullable=False)
    eircode = db.Column(db.String(8), nullable=False, default="")
    phone = db.Column(db.String(25), nullable=False, default="")
    distance_km = db.Column(db.Float, nullable=False, default=0)
    fee_cents = db.Column(db.Integer, nullable=False, default=0)
    status = db.Column(db.String(10), nullable=False, default="pending")
    paid = db.Column(db.Boolean, nullable=False, default=False)
    notes = db.Column(db.String(500), nullable=False, default="")
    is_sample = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    driver = db.relationship("User")

    @property
    def status_label(self):
        return DELIVERY_STATUSES.get(self.status, self.status)

    @property
    def maps_query(self):
        return ", ".join(part for part in (self.address, self.eircode) if part)


class Settings(db.Model):
    """Workspace-wide settings. There is only ever one row (id = 1)."""

    __tablename__ = "settings"

    id = db.Column(db.Integer, primary_key=True)
    base_fee_cents = db.Column(db.Integer, nullable=False, default=350)  # €3.50 per delivery
    per_km_cents = db.Column(db.Integer, nullable=False, default=65)  # €0.65 per km
    sample_loaded = db.Column(db.Boolean, nullable=False, default=False)

    @classmethod
    def get(cls):
        settings = db.session.get(cls, 1)
        if settings is None:
            settings = cls(id=1)
            db.session.add(settings)
            db.session.flush()
        return settings
