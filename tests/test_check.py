from fairline.check import CheckResult, Division, NaLine, PersonSplit, check_division
from fairline.money import money
from fairline.phones import SAMPLE_FIXTURE, Person
from tests.expected_bills import as_division, load_expected


def people():
    return [Person(name, phone, email, primary) for name, phone, email, primary in SAMPLE_FIXTURE]


def test_october_expected_split_passes():
    bills = load_expected()
    october = bills["Oct2025"]
    assert october.people[0].total == money("47.43")
    result = check_division(as_division(october), people())
    assert result.ok
    assert result.difference == money("-0.05")


def test_november_exception_and_december_removed_line():
    bills = load_expected()
    november = bills["Nov2025"]
    changed = next(person for person in november.people if person.phone == "(503) 333-8192")
    assert changed.one_time == money("0.80")
    assert changed.total == money("47.69")
    december = bills["Dec2025"]
    removed = next(person for person in december.people if person.phone == "(971) 340-5485")
    assert removed.total == money("20.39")
    assert check_division(as_division(december), people()).ok


def test_five_cents_passes_and_one_dollar_one_cent_fails():
    base = as_division(load_expected()["Oct2025"])
    assert check_division(base, people()).ok
    assert check_division(base, people()).difference == money("-0.05")
    over = _shift(base, money("-1.06"))
    result = check_division(over, people())
    assert result == CheckResult(False, "over_tolerance", money("1.01"))


def test_missing_phone_shares_and_a_known_phone_does_not():
    base = as_division(load_expected()["Oct2025"])
    base.people[0].total -= base.share
    base.na.append(
        NaLine(
            phone="(503) 555-0199",
            equipment="0.00",
            services="0.00",
            one_time="0.00",
            share=base.share,
            total=base.share,
        )
    )
    assert check_division(base, people()).ok
    base.na[0].share = money(0)
    assert check_division(base, people()).reason == "unreadable"
    base.na[0].share = base.share
    base.na[0].phone = base.people[1].phone
    assert check_division(base, people()).reason == "unreadable"


def test_unequal_shares_are_unreadable():
    base = as_division(load_expected()["Oct2025"])
    base.people[0].share = money("21.88")
    result = check_division(base, people())
    assert not result.ok
    assert result.reason == "unreadable"


def _shift(division: Division, delta) -> Division:
    people = []
    for index, person in enumerate(division.people):
        extra = delta if index == 0 else money(0)
        people.append(
            PersonSplit(
                phone=person.phone,
                equipment=person.equipment,
                services=person.services,
                one_time=person.one_time,
                share=person.share,
                total=person.total + extra,
            )
        )
    return Division(
        bill_total=division.bill_total,
        shared_pool=division.shared_pool,
        share=division.share,
        people=people,
        na=list(division.na),
    )
