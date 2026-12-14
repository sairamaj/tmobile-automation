import os
from pathlib import Path

import pytest

from fairline.check import check_division
from fairline.divide import divide
from fairline.money import money
from fairline.phones import Person, digits, load_csv
from fairline.summary import bill_text, include_unlisted_phones, summary_personal_charges
from tests.expected_bills import load_expected

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = {
    "Oct2025": ROOT / "samples" / "SummaryBillOct2025.pdf",
    "Nov2025": ROOT / "samples" / "SummaryBillNov2025.pdf",
    "Dec2025": ROOT / "samples" / "SummaryBillDec2025.pdf",
}


@pytest.mark.skipif(not os.getenv("OPENAI_API_KEY"), reason="Set OPENAI_API_KEY to divide the sample bills")
@pytest.mark.parametrize("month", ["Oct2025", "Nov2025", "Dec2025"])
def test_sample_matches_expected(month):
    people = [Person(name, phone, email, primary) for name, phone, email, primary in load_csv()]
    expected = load_expected()[month]
    pdf = SAMPLES[month].read_bytes()
    division = divide(pdf, people)
    text = bill_text(pdf)
    include_unlisted_phones(division, people, text)
    on_bill = set(summary_personal_charges(text))
    result = check_division(division, people, on_bill)
    assert result.ok, result
    assert abs(result.difference) == expected.difference
    by_phone = {digits(person.phone): person for person in division.people}
    for person in expected.people:
        got = by_phone[digits(person.phone)]
        assert got.total == money(person.total)
        assert got.equipment == money(person.equipment)
        assert got.services == money(person.services)
        assert got.one_time == money(person.one_time)
        assert got.share == money(person.share)
