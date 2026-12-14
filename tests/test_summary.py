from pathlib import Path

from fairline.check import NaLine, check_division
from fairline.money import money
from fairline.phones import Person, digits, load_csv
from fairline.summary import (
    bill_text,
    include_unlisted_phones,
    summary_account,
    summary_personal_charges,
)
from tests.expected_bills import as_division, load_expected

ROOT = Path(__file__).resolve().parents[1]
OCTOBER_2026 = ROOT / "samples" / "2026" / "Oc 26BillSummary.pdf"


def _people():
    return [Person(name, phone, email, primary) for name, phone, email, primary in load_csv()]


def _saved_on(division):
    keys = {digits(split.phone) for split in division.people}
    return [person for person in _people() if person.key in keys]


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

    latest = bill_text(OCTOBER_2026.read_bytes())
    added = summary_personal_charges(latest)[digits("(503) 533-8673")]
    assert added.phone == "(503) 533-8673"
    assert added.equipment == money("0.00")
    assert added.services == money("0.00")
    assert added.one_time == money("0.00")


def test_account_row_is_not_charged_again():
    text = bill_text((ROOT / "samples" / "SummaryBillDec2025.pdf").read_bytes())
    assert summary_account(text) == money("80.87")
    division = as_division(load_expected()["Dec2025"])
    division.na.append(
        NaLine(phone="", equipment="0.00", services="0.00", one_time="0.00", total="80.87")
    )
    kept = NaLine(phone="", equipment="0.00", services="0.00", one_time="2.50", total="2.50")
    division.na.append(kept)
    include_unlisted_phones(division, _people(), text)
    assert [line.total for line in division.na] == [money("2.50")]

    balanced = as_division(load_expected()["Dec2025"])
    balanced.na.append(
        NaLine(phone="", equipment="0.00", services="0.00", one_time="0.00", total="80.87")
    )
    include_unlisted_phones(balanced, _people(), text)
    assert balanced.na == []
    result = check_division(balanced, _people(), set(summary_personal_charges(text)))
    assert result.ok, result
    assert result.difference == money("0.00")


def test_unlisted_phone_receives_the_same_share_and_a_saved_number_is_a_person():
    october = as_division(load_expected()["Oct2025"])
    saved = _saved_on(october)
    october.na.append(NaLine(phone="", equipment="0.00", services="0.00", one_time="0.00", total="0.00"))
    include_unlisted_phones(
        october,
        saved,
        bill_text((ROOT / "samples" / "SummaryBillOct2025.pdf").read_bytes()),
    )
    assert october.share == money("21.89")
    assert october.na == []

    latest = as_division(load_expected()["Oct2025"])
    latest.bill_total = money("384.73")
    latest.shared_pool = money("255.15")
    include_unlisted_phones(latest, saved, bill_text(OCTOBER_2026.read_bytes()))
    assert october.share == money("21.89")
    assert latest.share == money("23.20")
    missing = next(line for line in latest.na if digits(line.phone) == digits("(503) 533-8673"))
    assert missing.share == money("23.20")
    assert missing.total == money("23.20")
    shares = {split.share for split in latest.people}
    assert shares == {money("23.20"), money("0.00")}
    left_off = next(split for split in latest.people if digits(split.phone) == digits("(971) 340-5485"))
    assert left_off.share == money("0.00")
    assert left_off.total == money("0.00")

    saved_number = as_division(load_expected()["Oct2025"])
    include_unlisted_phones(
        saved_number,
        _people(),
        bill_text((ROOT / "samples" / "SummaryBillOct2025.pdf").read_bytes()),
    )
    keys = {digits(split.phone) for split in saved_number.people}
    assert digits("(971) 341-4459") in keys
    assert all(digits(line.phone) != digits("(971) 341-4459") for line in saved_number.na)
    absent = next(split for split in saved_number.people if digits(split.phone) == digits("(971) 341-4459"))
    assert absent.share == money("0.00")
    assert absent.total == money("0.00")
    still_billed = next(split for split in saved_number.people if digits(split.phone) == digits("(503) 333-8192"))
    assert still_billed.share == money("21.89")


def test_a_dropped_or_misplaced_saved_number_is_put_back():
    people = [Person(name, phone, email, primary) for name, phone, email, primary in load_csv()]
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
        bill_text(OCTOBER_2026.read_bytes()),
    )
    keys = {digits(split.phone) for split in division.people}
    assert digits("(503) 533-8673") in keys
    assert digits("(971) 340-5485") in keys
    assert digits(misplaced.phone) in keys
    assert division.na == []
    assert division.share == money("23.20")
    for phone in ("(971) 340-5485", "(971) 341-4459"):
        left_off = next(split for split in division.people if digits(split.phone) == digits(phone))
        assert left_off.share == money("0.00")
        assert left_off.total == money("0.00")
    division.bill_total = sum((split.total for split in division.people), money(0))
    assert check_division(division, people).ok


def test_phones_missing_from_the_bill_do_not_share():
    text = """
THIS BILL SUMMARY
Line Type Plans Equipment Services Total
Totals $246.77 $142.81 $0.00 $389.58
Account $80.87 - - $80.87
(503) 333-8192 Voice $6.45 $25.00 - $31.45
(971) 336-6813 Voice $6.45 $14.58 - $21.03
(503) 901-4088 Voice $17.00 - - $17.00
(971) 336-6819 Voice $17.00 $29.17 - $46.17
(503) 332-1774 Voice $17.00 $20.83 - $37.83
(971) 901-8671 Voice $17.00 $13.75 - $30.75
(971) 706-1998 Voice $17.00 - - $17.00
(503) 442-2175 Voice $17.00 - - $17.00
(971) 336-6816 Voice $17.00 $26.25 - $43.25
(971) 678-2090 Voice $17.00 $13.23 - $30.23
(503) 533-8673 Voice $17.00 - - $17.00
DETAILED CHARGES
"""
    division = as_division(load_expected()["Oct2025"])
    division.shared_pool = money("246.77")
    division.bill_total = money("389.58")
    include_unlisted_phones(division, _people(), text)
    assert division.share == money("22.43")
    by_phone = {digits(split.phone): split for split in division.people}
    billed = summary_personal_charges(text)
    assert set(billed) == {key for key, split in by_phone.items() if split.share == money("22.43")}
    for key in (digits("(971) 341-4459"), digits("(971) 340-5485")):
        assert key not in billed
        assert by_phone[key].equipment == money("0.00")
        assert by_phone[key].share == money("0.00")
        assert by_phone[key].total == money("0.00")
    jai = by_phone[digits("(503) 333-8192")]
    assert jai.equipment == money("25.00")
    assert jai.share == money("22.43")
    assert jai.total == money("47.43")
    sai = by_phone[digits("(971) 678-2090")]
    assert sai.equipment == money("13.23")
    assert sai.total == money("35.66")
    assert check_division(division, _people(), set(billed)).ok
    by_phone[digits("(971) 341-4459")].share = money("22.43")
    by_phone[digits("(971) 341-4459")].total = money("22.43")
    refused = check_division(division, _people(), set(billed))
    assert not refused.ok
    assert refused.reason == "unreadable"
