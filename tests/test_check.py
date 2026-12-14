from fairline.check import CheckResult, Division, NaLine, PersonSplit, check_division
from fairline.money import money
from fairline.phones import Person, digits, load_csv, validate
from tests.expected_bills import as_division, load_expected


def people():
    return [Person(name, phone, email, primary) for name, phone, email, primary in load_csv()]


def people_for(division: Division):
    keys = {digits(split.phone) for split in division.people}
    return [person for person in people() if person.key in keys]


def test_phone_list_accepts_every_saved_number():
    assert validate(people()) is None


def test_october_expected_split_passes():
    bills = load_expected()
    october = bills["Oct2025"]
    assert october.people[0].total == money("47.43")
    division = as_division(october)
    result = check_division(division, people_for(division))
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
    division = as_division(december)
    assert check_division(division, people_for(division)).ok


def test_five_cents_passes_and_one_dollar_one_cent_fails():
    base = as_division(load_expected()["Oct2025"])
    saved = people_for(base)
    assert check_division(base, saved).ok
    assert check_division(base, saved).difference == money("-0.05")
    over = _shift(base, money("-1.06"))
    result = check_division(over, saved)
    assert result == CheckResult(False, "over_tolerance", money("1.01"))


def test_missing_phone_shares_and_a_known_phone_does_not():
    base = as_division(load_expected()["Oct2025"])
    saved = people_for(base)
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
    assert check_division(base, saved).ok
    base.na[0].share = money(0)
    assert check_division(base, saved).reason == "unreadable"
    base.na[0].share = base.share
    base.na[0].phone = base.people[1].phone
    assert check_division(base, saved).reason == "unreadable"


def test_blank_phone_is_named_in_the_detail():
    division = Division(
        bill_total="10.00",
        shared_pool="0.00",
        share="0.00",
        people=[
            PersonSplit(
                phone=" ",
                equipment="10.00",
                services="0.00",
                one_time="0.00",
                share="0.00",
                total="10.00",
            )
        ],
    )
    result = check_division(division, [])
    assert result.reason == "unreadable"
    assert result.detail == "a line has no phone number"


def test_unequal_shares_are_unreadable():
    base = as_division(load_expected()["Oct2025"])
    saved = people_for(base)
    base.people[0].share = money("21.88")
    result = check_division(base, saved)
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
