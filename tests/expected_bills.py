import re
from dataclasses import dataclass, replace
from pathlib import Path

from fairline.check import Division, PersonSplit
from fairline.money import money

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = ROOT / "samples" / "expected.md"


@dataclass
class ExpectedPerson:
    phone: str
    equipment: object
    services: object
    one_time: object
    share: object
    total: object


@dataclass
class ExpectedBill:
    month: str
    bill_total: object
    plans: object
    share: object
    difference: object
    people: list[ExpectedPerson]


def load_expected(path: Path = EXPECTED) -> dict[str, ExpectedBill]:
    text = path.read_text(encoding="utf-8")
    sections = re.split(r"^## ", text, flags=re.M)[1:]
    bills: dict[str, ExpectedBill] = {}
    previous: ExpectedBill | None = None
    for section in sections:
        heading, _, body = section.partition("\n")
        month = _month_token(heading.strip())
        header = _header(body)
        rows = _rows(body)
        if rows:
            people = rows
        elif previous is not None:
            people = [_copy(person) for person in previous.people]
            _apply_exception(body, people)
        else:
            raise ValueError(f"{heading} has no rows")
        bill = ExpectedBill(month, header["bill"], header["plans"], header["share"], header["difference"], people)
        bills[month] = bill
        previous = bill
    return bills


def as_division(bill: ExpectedBill) -> Division:
    return Division(
        bill_total=bill.bill_total,
        shared_pool=bill.plans,
        share=bill.share,
        people=[
            PersonSplit(
                phone=person.phone,
                equipment=person.equipment,
                services=person.services,
                one_time=person.one_time,
                share=person.share,
                total=person.total,
            )
            for person in bill.people
        ],
    )


def _month_token(heading: str) -> str:
    name, year = heading.split()
    return f"{name[:3]}{year}"


def _header(body: str) -> dict:
    match = re.search(
        r"Bill total \$([0-9]+\.[0-9]+)\. Plans \$([0-9]+\.[0-9]+)\. Share \$([0-9]+\.[0-9]+)\..*Difference \$([0-9]+\.[0-9]+)",
        body,
    )
    if not match:
        raise ValueError("missing bill header")
    return {
        "bill": money(match.group(1)),
        "plans": money(match.group(2)),
        "share": money(match.group(3)),
        "difference": money(match.group(4)),
    }


def _rows(body: str) -> list[ExpectedPerson]:
    people = []
    for line in body.splitlines():
        match = re.match(
            r"\| \((\d{3})\) (\d{3})-(\d{4}) \| ([0-9.]+) \| ([0-9.]+) \| ([0-9.]+) \| ([0-9.]+) \| ([0-9.]+) \|",
            line.strip(),
        )
        if not match:
            continue
        phone = f"({match.group(1)}) {match.group(2)}-{match.group(3)}"
        people.append(
            ExpectedPerson(
                phone=phone,
                equipment=money(match.group(4)),
                services=money(match.group(5)),
                one_time=money(match.group(6)),
                share=money(match.group(7)),
                total=money(match.group(8)),
            )
        )
    return people


def _copy(person: ExpectedPerson) -> ExpectedPerson:
    return replace(person)


def _apply_exception(body: str, people: list[ExpectedPerson]) -> None:
    match = re.search(
        r"except \((\d{3})\) (\d{3})-(\d{4}) one-time is \$([0-9]+\.[0-9]+) and that person's total is \$([0-9]+\.[0-9]+)",
        body,
    )
    if not match:
        return
    phone = f"({match.group(1)}) {match.group(2)}-{match.group(3)}"
    for index, person in enumerate(people):
        if person.phone == phone:
            people[index] = replace(
                person,
                one_time=money(match.group(4)),
                total=money(match.group(5)),
            )
            return
    raise ValueError(f"{phone} is not on the previous bill")
