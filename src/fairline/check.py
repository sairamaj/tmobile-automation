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
    phone: str = ""
    equipment: object = "0.00"
    services: object = "0.00"
    one_time: object = "0.00"
    share: object = "0.00"
    total: object = "0.00"
    lines: list[ChargeLine] = field(default_factory=list)
    description: str = ""

    def __post_init__(self) -> None:
        self.equipment = money(self.equipment)
        self.services = money(self.services)
        self.one_time = money(self.one_time)
        self.share = money(self.share)
        self.total = money(self.total)
        self.lines = list(self.lines)


def na_line_from_payload(item: dict) -> NaLine:
    charge_lines = [
        ChargeLine(line["description"], line["amount"]) for line in item.get("lines", [])
    ]
    if any(key in item for key in ("equipment", "services", "one_time", "total")):
        return NaLine(
            phone=item.get("phone", ""),
            equipment=item.get("equipment", "0.00"),
            services=item.get("services", "0.00"),
            one_time=item.get("one_time", "0.00"),
            share=item.get("share", "0.00"),
            total=item.get("total", "0.00"),
            lines=charge_lines,
            description=item.get("description", ""),
        )
    amount = item.get("amount", "0.00")
    description = item.get("description", "")
    if description and not charge_lines:
        charge_lines = [ChargeLine(description, amount)]
    return NaLine(
        phone=item.get("phone", ""),
        total=amount,
        lines=charge_lines,
        description=description,
    )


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
    detail: str = ""

    def __post_init__(self) -> None:
        self.difference = money(self.difference)


def na_total(division: Division):
    total = money(0)
    for line in division.na:
        total += line.total
    return money(total)


def check_division(
    division: Division,
    people: list[Person],
    bill_phones: set[str] | None = None,
) -> CheckResult:
    expected = {person.key for person in people}
    seen: dict[str, PersonSplit] = {}
    for split in division.people:
        key = digits(split.phone)
        shown = (split.phone or "").strip()
        if not shown:
            return _unreadable(division, "a line has no phone number")
        if len(key) != 10 or key not in expected or key in seen:
            return _unreadable(division, f"phone {shown} is not in the phone list once")
        seen[key] = split
    if set(seen) != expected:
        missing = sorted(expected - set(seen))
        return _unreadable(division, "missing " + ", ".join(missing))
    seen_na: set[str] = set()
    for line in division.na:
        key = digits(line.phone)
        if not key:
            if line.share != money(0):
                return _unreadable(division, "a charge with no phone was given a share")
            continue
        if len(key) != 10 or key in expected or key in seen_na:
            return _unreadable(division, f"phone {line.phone} could not be placed")
        if bill_phones is not None and key not in bill_phones:
            return _unreadable(division, f"phone {line.phone} is not on the bill")
        seen_na.add(key)
    shares: set = set()
    for split in seen.values():
        key = digits(split.phone)
        if bill_phones is not None and key not in bill_phones:
            if not _off_bill(split):
                return _unreadable(division, f"phone {split.phone} is not on the bill")
            continue
        if bill_phones is None and _off_bill(split):
            continue
        shares.add(split.share)
    shares.update(line.share for line in division.na if digits(line.phone))
    if len(shares) != 1:
        if shares or division.shared_pool != money(0):
            return _unreadable(division, "shares are not equal")
    difference = _difference(division)
    if abs(difference) > TOLERANCE:
        return CheckResult(False, "over_tolerance", difference)
    return CheckResult(True, None, difference)


def _off_bill(split: PersonSplit) -> bool:
    return (
        split.share == money(0)
        and split.equipment == money(0)
        and split.services == money(0)
        and split.one_time == money(0)
    )


def _unreadable(division: Division, detail: str) -> CheckResult:
    return CheckResult(False, "unreadable", _difference(division), detail)


def _difference(division: Division):
    people_total = money(0)
    for split in division.people:
        people_total += split.total
    return money(division.bill_total - (people_total + na_total(division)))
