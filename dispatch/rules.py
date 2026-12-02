"""Business rules and input validation.

Everything here is plain Python with no Flask or database calls, so it can be
unit tested directly (see tests/test_rules.py). Each validator either returns
a cleaned value or raises RuleError with a message that can be shown to the user.
"""

import re
from datetime import date, datetime, time
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from zoneinfo import ZoneInfo

DUBLIN = ZoneInfo("Europe/Dublin")

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
PHONE_RE = re.compile(r"^[+\d\s()\-]{7,25}$")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
EIRCODE_RE = re.compile(r"^(?:[AC-FHKNPRTV-Y]\d{2}|D6W)[0-9AC-FHKNPRTV-Y]{4}$")
EIRCODE_SEARCH_RE = re.compile(r"\b(?:[AC-FHKNPRTV-Y]\d{2}|D6W)\s?[0-9AC-FHKNPRTV-Y]{4}\b")
IRISH_PHONE_SEARCH_RE = re.compile(r"(?:\+353|00353|0)[\d ()\-]{7,18}\d")

MIN_PASSWORD_LENGTH = 8


class RuleError(ValueError):
    """Raised when input or an action breaks a rule. The message is user-facing."""


def today():
    """Today's date in Ireland, whatever timezone the server runs in."""
    return datetime.now(DUBLIN).date()


# --- Input validation -------------------------------------------------------

def required_text(value, max_length=200, label="This field"):
    value = (value or "").strip()
    if not value:
        raise RuleError(f"{label} is required.")
    if len(value) > max_length:
        raise RuleError(f"{label} must be {max_length} characters or fewer.")
    return value


def optional_text(value, max_length=500):
    return (value or "").strip()[:max_length]


def validate_email(value):
    email = (value or "").strip().lower()
    if not EMAIL_RE.match(email) or len(email) > 160:
        raise RuleError("Enter a valid email address.")
    return email


def validate_phone(value):
    phone = (value or "").strip()
    if phone and not PHONE_RE.match(phone):
        raise RuleError("Enter a valid phone number.")
    return phone


def validate_password(password, confirm):
    if len(password or "") < MIN_PASSWORD_LENGTH:
        raise RuleError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    if password != confirm:
        raise RuleError("The two passwords don't match.")
    return password


def parse_date(value):
    try:
        return date.fromisoformat((value or "").strip())
    except ValueError:
        raise RuleError("Enter a valid date.") from None


def parse_time(value):
    value = (value or "").strip()
    if not TIME_RE.match(value):
        raise RuleError("Enter a valid time (HH:MM).")
    return time.fromisoformat(value)


def parse_time_range(start_value, end_value):
    start, end = parse_time(start_value), parse_time(end_value)
    if start >= end:
        raise RuleError("End time must be after start time. Split overnight times into two days.")
    return start, end


def _decimal(value, label, maximum):
    try:
        number = Decimal(str(value).strip() or "0")
    except InvalidOperation:
        raise RuleError(f"{label} must be a number.") from None
    if not number.is_finite() or number < 0 or number > maximum:
        raise RuleError(f"{label} must be between 0 and {maximum:,}.")
    return number.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def parse_money_to_cents(value, label="Amount"):
    """'3.5' -> 350"""
    return int(_decimal(value, label, 10000) * 100)


def parse_distance(value):
    return float(_decimal(value, "Distance", 1000))


def normalise_eircode(value):
    eircode = re.sub(r"\s", "", (value or "").upper())
    if eircode and not EIRCODE_RE.match(eircode):
        raise RuleError("Check the Eircode (for example D02 X285).")
    return eircode


def split_locations(value):
    locations = [loc.strip() for loc in (value or "").split(",") if loc.strip()]
    if not locations:
        raise RuleError("Enter at least one location.")
    return locations


# --- Fees -------------------------------------------------------------------

def calculate_fee_cents(distance_km, base_fee_cents, per_km_cents):
    """Base fee plus distance x per-km rate, rounded to the nearest cent."""
    fee = Decimal(base_fee_cents) + Decimal(str(distance_km)) * Decimal(per_km_cents)
    return int(fee.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


# --- Scheduling ---------------------------------------------------------------

def overlaps(a, b):
    """True if two shifts (anything with date/start_time/end_time) overlap."""
    return a.date == b.date and a.start_time < b.end_time and b.start_time < a.end_time


def check_not_past(shift_date, message="This shift has already passed."):
    if shift_date < today():
        raise RuleError(message)


def check_driver_can_work(shift, drivers_other_shifts, drivers_availability):
    """Raise RuleError unless the driver can take `shift`.

    drivers_other_shifts: the driver's other shifts on the same day.
    drivers_availability: the driver's availability on the same day.
    """
    if any(overlaps(other, shift) for other in drivers_other_shifts):
        raise RuleError("This driver already has an overlapping shift.")
    location = shift.location.casefold()
    covered = any(
        slot.start_time <= shift.start_time
        and slot.end_time >= shift.end_time
        and location in {loc.casefold() for loc in split_locations(slot.locations)}
        for slot in drivers_availability
    )
    if not covered:
        raise RuleError("The driver's availability must cover the full shift and its location.")


# --- Docket reading (OCR text -> delivery fields) ------------------------------

_NOT_ADDRESS_RE = re.compile(r"total|subtotal|vat|order|receipt|docket|tel:|phone:|€|paid|cash|card", re.I)
_ADDRESS_START_RE = re.compile(
    r"\d+\s+[A-Za-z]|street|road|avenue|estate|park|lane|drive|dublin|cork|galway", re.I
)
_NAME_LABEL_RE = re.compile(r"^(?:name|customer|deliver to)\s*:\s*", re.I)


def extract_docket(text):
    """Best-effort guess at customer name, address, Eircode and phone from
    docket text (typed in, pasted, or read from a photo). Users must check it."""
    text = text or ""
    eircode_match = EIRCODE_SEARCH_RE.search(text.upper())
    eircode = re.sub(r"\s", "", eircode_match.group(0)) if eircode_match else ""
    phone_match = IRISH_PHONE_SEARCH_RE.search(text)
    phone = phone_match.group(0).strip() if phone_match else ""

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    address_lines = [
        line for line in lines
        if not _NOT_ADDRESS_RE.search(line) and not (phone and phone in line)
    ]
    first = next((i for i, line in enumerate(address_lines) if _ADDRESS_START_RE.search(line)), -1)

    name = next((_NAME_LABEL_RE.sub("", line) for line in lines if _NAME_LABEL_RE.match(line)), "")
    if not name and first > 0:
        name = address_lines[first - 1]

    address = ""
    if first >= 0:
        joined = ", ".join(address_lines[first:first + 3])
        if eircode_match:
            joined = re.sub(re.escape(eircode_match.group(0)), "", joined, flags=re.I)
        address = ", ".join(part.strip() for part in joined.split(",") if part.strip())

    return {"customer_name": name, "address": address, "eircode": eircode, "phone": phone}


# --- CSV safety -----------------------------------------------------------------

def csv_safe(value):
    """Stop spreadsheet apps treating a cell as a formula (CSV injection),
    while leaving phone numbers like +353 87 ... alone."""
    text = "" if value is None else str(value)
    if text and (text[0] in "=@\t\r" or (text[0] in "+-" and not re.fullmatch(r"[+\-\d\s().]+", text))):
        return "'" + text
    return text
