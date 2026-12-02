"""Optional example data so a new workspace can be explored. Every sample
row has is_sample=True, so it can be removed again without touching real data."""

from datetime import time, timedelta

from sqlalchemy import or_

from . import rules
from .extensions import db
from .models import Availability, CoverRequest, Delivery, Settings, Shift, User

LOCATIONS = ["Dublin City", "Rathmines", "Dún Laoghaire"]


def load_sample(admin):
    settings = Settings.get()
    if settings.sample_loaded:
        raise rules.RuleError("The example data is already loaded.")

    today = rules.today()
    drivers = []
    for name, handle in [("Aoife Murphy", "aoife"), ("Liam O'Brien", "liam"), ("Sarah Kelly", "sarah")]:
        driver = User(name=name, email=f"{handle}@example.test", role="driver", is_sample=True)
        db.session.add(driver)
        drivers.append(driver)
    db.session.flush()  # gives the new drivers their ids

    everyone = [admin, *drivers]
    for person in everyone:
        for offset in range(5):
            db.session.add(
                Availability(
                    driver_id=person.id,
                    date=today + timedelta(days=offset),
                    start_time=time(9),
                    end_time=time(23),
                    locations=", ".join(LOCATIONS),
                    is_sample=True,
                )
            )

    for i in range(5):
        evening = i % 2 == 1
        db.session.add(
            Shift(
                date=today + timedelta(days=i % 3),
                start_time=time(17) if evening else time(10),
                end_time=time(22) if evening else time(15),
                location=LOCATIONS[i % 3],
                driver_id=None if i == 2 else everyone[i % 4].id,
                is_sample=True,
            )
        )

    examples = [
        ("Emma Wilson", "12 Camden Street, Dublin 2", "D02X285", "enroute", False, 4.2),
        ("James O'Connor", "48 Rathmines Road, Dublin 6", "D06F2P8", "pending", False, 6.5),
        ("Sophie Byrne", "8 Portobello Road, Dublin 8", "D08A9X3", "pending", True, 3.1),
        ("Noah Walsh", "22 Baggot Street, Dublin 2", "D02H638", "delivered", True, 2.4),
        ("Grace Ryan", "5 South William Street, Dublin 2", "D02DA31", "delivered", True, 1.8),
    ]
    for name, address, eircode, status, paid, km in examples:
        db.session.add(
            Delivery(
                driver_id=admin.id,
                date=today,
                customer_name=name,
                address=address,
                eircode=eircode,
                status=status,
                paid=paid,
                distance_km=km,
                notes="Example delivery",
                is_sample=True,
                fee_cents=rules.calculate_fee_cents(km, settings.base_fee_cents, settings.per_km_cents),
            )
        )

    settings.sample_loaded = True
    db.session.commit()


def clear_sample(admin):
    """Remove example rows. Real shifts that were given to example drivers
    become open again; real deliveries by example drivers move to `admin`."""
    sample_ids = db.session.scalars(db.select(User.id).where(User.is_sample)).all()

    db.session.execute(
        db.delete(CoverRequest).where(
            or_(
                CoverRequest.driver_id.in_(sample_ids),
                CoverRequest.shift_id.in_(db.select(Shift.id).where(Shift.is_sample)),
            )
        )
    )
    for model in (Availability, Shift, Delivery):
        db.session.execute(db.delete(model).where(model.is_sample))
    db.session.execute(db.update(Shift).where(Shift.driver_id.in_(sample_ids)).values(driver_id=None))
    db.session.execute(db.update(Delivery).where(Delivery.driver_id.in_(sample_ids)).values(driver_id=admin.id))
    db.session.execute(db.delete(Availability).where(Availability.driver_id.in_(sample_ids)))
    db.session.execute(db.delete(User).where(User.is_sample))

    Settings.get().sample_loaded = False
    db.session.commit()
