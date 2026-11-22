from dataclasses import dataclass, field

from fairline.money import TOLERANCE, money
from fairline.phones import Person, digits


@dataclass
class ChargeLine:
    description: str
    amount: object

    def __post_init__(self) -> None:
        self.amount = money(self.amount)


@dataclass
class PersonSplit:
    phone: str
    equipment: object
    services: object
    one_time: object
    share: object
    total: object
    lines: list[ChargeLine] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.equipment = money(self.equipment)
        self.services = money(self.services)
        self.one_time = money(self.one_time)
        self.share = money(self.share)
        self.total = money(self.total)
        self.lines = list(self.lines)


@dataclass
class NaLine:
    description: str
    amount: object
    phone: str = ""

    def __post_init__(self) -> None:
        self.amount = money(self.amount)


@dataclass
class Division:
    bill_total: object
    shared_pool: object
    share: object
    people: list[PersonSplit]
    na: list[NaLine] = field(default_factory=list)
    categories: dict[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.bill_total = money(self.bill_total)
        self.shared_pool = money(self.shared_pool)
        self.share = money(self.share)
        self.people = list(self.people)
        self.na = list(self.na)
        self.categories = {key: money(value) for key, value in self.categories.items()}


@dataclass
class CheckResult:
    ok: bool
    reason: str | None
    difference: object

    def __post_init__(self) -> None:
        self.difference = money(self.difference)


def na_total(division: Division):
    total = money(0)
    for line in division.na:
        total += line.amount
    return money(total)


def check_division(division: Division, people: list[Person]) -> CheckResult:
    expected = {person.key for person in people}
    seen: dict[str, PersonSplit] = {}
    for split in division.people:
        key = digits(split.phone)
        if len(key) != 10 or key not in expected or key in seen:
            return CheckResult(False, "unreadable", _difference(division))
        seen[key] = split
    if set(seen) != expected:
        return CheckResult(False, "unreadable", _difference(division))
    shares = {split.share for split in seen.values()}
    if len(shares) != 1:
        return CheckResult(False, "unreadable", _difference(division))
    difference = _difference(division)
    if abs(difference) > TOLERANCE:
        return CheckResult(False, "over_tolerance", difference)
    return CheckResult(True, None, difference)


def _difference(division: Division):
    people_total = money(0)
    for split in division.people:
        people_total += split.total
    return money(division.bill_total - (people_total + na_total(division)))
