from pathlib import Path

from fairline.check import NaLine, check_division
from fairline.money import money
from fairline.phones import LOCAL_FIXTURE, SAMPLE_FIXTURE, Person, digits
from fairline.summary import bill_text, include_unlisted_phones, summary_personal_charges
from tests.expected_bills import as_division, load_expected

ROOT = Path(__file__).resolve().parents[1]


def _people():
    return [Person(name, phone, email, primary) for name, phone, email, primary in SAMPLE_FIXTURE]


def test_summary_reads_personal_charges_from_the_sample_bills():
    october = bill_text((ROOT / "samples" / "SummaryBillOct2025.pdf").read_bytes())
    charges = summary_personal_charges(october)
    roaming = charges[digits("(503) 333-8192")]
    assert roaming.equipment == money("25.00")
    assert roaming.one_time == money("0.54")
    assert charges[digits("(971) 678-2090")].services == money("15.00")

    december = bill_text((ROOT / "samples" / "SummaryBillDec2025.pdf").read_bytes())
    removed = summary_personal_charges(december)[digits("(971) 340-5485")]
    assert removed.equipment == money("0.00")

    latest = bill_text((ROOT / "samples" / "SummaryBillOct2026.pdf").read_bytes())
    added = summary_personal_charges(latest)[digits("(503) 533-8673")]
    assert added.phone == "(503) 533-8673"
    assert added.equipment == money("0.00")
    assert added.services == money("0.00")
    assert added.one_time == money("0.00")


def test_unlisted_phone_receives_the_same_share_and_a_full_list_does_not_change():
    people = _people()
    october = as_division(load_expected()["Oct2025"])
    october.na.append(NaLine(phone="", equipment="0.00", services="0.00", one_time="0.00", total="0.00"))
    include_unlisted_phones(
        october,
        people,
        bill_text((ROOT / "samples" / "SummaryBillOct2025.pdf").read_bytes()),
    )
    assert october.share == money("21.89")
    assert october.na == []

    latest = as_division(load_expected()["Oct2025"])
    latest.bill_total = money("384.73")
    latest.shared_pool = money("255.15")
    include_unlisted_phones(
        latest,
        people,
        bill_text((ROOT / "samples" / "SummaryBillOct2026.pdf").read_bytes()),
    )
    assert october.share == money("21.89")
    assert latest.share == money("21.26")
    missing = next(line for line in latest.na if digits(line.phone) == digits("(503) 533-8673"))
    assert missing.share == money("21.26")
    assert missing.total == money("21.26")
    assert {split.share for split in latest.people} == {money("21.26")}


def test_a_dropped_or_misplaced_saved_number_is_put_back():
    people = [Person(name, phone, email, primary) for name, phone, email, primary in LOCAL_FIXTURE]
    division = as_division(load_expected()["Oct2025"])
    division.shared_pool = money("255.15")
    misplaced = next(split for split in division.people if digits(split.phone) == digits("(503) 333-8192"))
    division.people = [
        split
        for split in division.people
        if digits(split.phone) not in {digits("(503) 333-8192"), digits("(971) 340-5485")}
    ]
    division.people[0].share = money("1.00")
    division.na.append(
        NaLine(
            phone=misplaced.phone,
            equipment=misplaced.equipment,
            services=misplaced.services,
            one_time=misplaced.one_time,
            share=0,
            total=misplaced.equipment,
        )
    )
    include_unlisted_phones(
        division,
        people,
        bill_text((ROOT / "samples" / "SummaryBillOct2026.pdf").read_bytes()),
    )
    keys = {digits(split.phone) for split in division.people}
    assert digits("(503) 533-8673") in keys
    assert digits("(971) 340-5485") in keys
    assert digits(misplaced.phone) in keys
    assert division.na == []
    assert division.share == money("21.26")
    division.bill_total = sum((split.total for split in division.people), money(0))
    assert check_division(division, people).ok
