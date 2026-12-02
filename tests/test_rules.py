from datetime import date, time, timedelta
from types import SimpleNamespace

import pytest

from dispatch import rules
from dispatch.rules import RuleError


def shift(day, start, end, location="Rathmines", id=None):
    return SimpleNamespace(id=id, date=day, start_time=time(*start), end_time=time(*end), location=location)


def slot(day, start, end, locations="Rathmines, Dublin City"):
    return SimpleNamespace(date=day, start_time=time(*start), end_time=time(*end), locations=locations)


D = date(2030, 5, 6)


class TestValidation:
    def test_money_to_cents(self):
        assert rules.parse_money_to_cents("3.5") == 350
        assert rules.parse_money_to_cents("0.655") == 66  # rounds half up
        with pytest.raises(RuleError):
            rules.parse_money_to_cents("-1")
        with pytest.raises(RuleError):
            rules.parse_money_to_cents("abc")
        with pytest.raises(RuleError):
            rules.parse_money_to_cents("NaN")

    def test_eircode(self):
        assert rules.normalise_eircode("d02 x285") == "D02X285"
        assert rules.normalise_eircode("D6W 1234") == "D6W1234"
        assert rules.normalise_eircode("") == ""
        with pytest.raises(RuleError):
            rules.normalise_eircode("B02X285")  # B is not a valid routing key letter

    def test_time_range(self):
        assert rules.parse_time_range("09:00", "17:30") == (time(9), time(17, 30))
        with pytest.raises(RuleError):
            rules.parse_time_range("22:00", "02:00")  # overnight must be split
        with pytest.raises(RuleError):
            rules.parse_time("25:00")

    def test_email_and_phone(self):
        assert rules.validate_email(" Ann@Example.COM ") == "ann@example.com"
        with pytest.raises(RuleError):
            rules.validate_email("not-an-email")
        assert rules.validate_phone("+353 87 123 4567") == "+353 87 123 4567"
        with pytest.raises(RuleError):
            rules.validate_phone("call me")

    def test_password(self):
        with pytest.raises(RuleError):
            rules.validate_password("short", "short")
        with pytest.raises(RuleError):
            rules.validate_password("long-enough", "different!")


def test_fee_calculation():
    assert rules.calculate_fee_cents(4.2, 350, 65) == 623  # 3.50 + 4.2 * 0.65 = 6.23
    assert rules.calculate_fee_cents(0, 350, 65) == 350


class TestDriverCanWork:
    def test_ok_when_availability_covers_shift(self):
        rules.check_driver_can_work(shift(D, (10,), (15,)), [], [slot(D, (9,), (23,))])

    def test_location_match_is_case_insensitive(self):
        rules.check_driver_can_work(shift(D, (10,), (15,), "dublin city"), [], [slot(D, (9,), (23,))])

    def test_rejects_partial_availability(self):
        with pytest.raises(RuleError, match="availability"):
            rules.check_driver_can_work(shift(D, (10,), (15,)), [], [slot(D, (11,), (23,))])

    def test_rejects_wrong_location(self):
        with pytest.raises(RuleError, match="availability"):
            rules.check_driver_can_work(shift(D, (10,), (15,), "Cork"), [], [slot(D, (9,), (23,))])

    def test_rejects_overlapping_shift(self):
        existing = shift(D, (14,), (18,))
        with pytest.raises(RuleError, match="overlapping"):
            rules.check_driver_can_work(shift(D, (10,), (15,)), [existing], [slot(D, (9,), (23,))])

    def test_back_to_back_shifts_are_fine(self):
        existing = shift(D, (15,), (18,))
        rules.check_driver_can_work(shift(D, (10,), (15,)), [existing], [slot(D, (9,), (23,))])


def test_check_not_past():
    rules.check_not_past(rules.today())
    with pytest.raises(RuleError):
        rules.check_not_past(rules.today() - timedelta(days=1))


def test_extract_docket():
    text = """PIZZA PLACE
Order #1234
Customer: Emma Wilson
12 Camden Street
Dublin 2
D02 X285
Tel: 087 123 4567
Total €24.50"""
    assert rules.extract_docket(text) == {
        "customer_name": "Emma Wilson",
        "address": "12 Camden Street, Dublin 2",
        "eircode": "D02X285",
        "phone": "087 123 4567",
    }


def test_extract_docket_without_labels():
    result = rules.extract_docket("James O'Connor\n48 Rathmines Road\nDublin 6")
    assert result["customer_name"] == "James O'Connor"
    assert result["address"] == "48 Rathmines Road, Dublin 6"


def test_extract_docket_empty():
    assert rules.extract_docket("") == {"customer_name": "", "address": "", "eircode": "", "phone": ""}


def test_csv_safe():
    assert rules.csv_safe("=HYPERLINK(1)") == "'=HYPERLINK(1)"
    assert rules.csv_safe("+353 87 123 4567") == "+353 87 123 4567"
    assert rules.csv_safe("-cmd") == "'-cmd"
    assert rules.csv_safe("Normal text") == "Normal text"
