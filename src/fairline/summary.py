import re
from dataclasses import dataclass
from decimal import Decimal
from io import BytesIO

from fairline.check import Division, NaLine, PersonSplit
from fairline.money import money
from fairline.phones import Person, digits

_PHONE = re.compile(r"\((\d{3})\)\s*(\d{3})-(\d{4})")
_AMOUNT = re.compile(r"\$[0-9,]+\.[0-9]{2}|-")


@dataclass(frozen=True)
class SummaryCharge:
    phone: str
    equipment: Decimal
    services: Decimal
    one_time: Decimal


def bill_text(pdf: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(pdf))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def summary_personal_charges(text: str) -> dict[str, SummaryCharge]:
    if "THIS BILL SUMMARY" not in text:
        return {}
    section = text.split("THIS BILL SUMMARY", 1)[1].split("DETAILED CHARGES", 1)[0]
    head = "\n".join(section.splitlines()[:8])
    width = 5 if "One-time" in head else 4
    found: dict[str, SummaryCharge] = {}
    for line in section.splitlines():
        match = _PHONE.search(line)
        if match is None or "Voice" not in line[match.end():]:
            continue
        tail = line[line.rfind("Voice") + len("Voice"):]
        parts = _AMOUNT.findall(tail)
        if len(parts) != width:
            continue
        equipment = _amount(parts[1])
        services = _amount(parts[2])
        one_time = _amount(parts[3]) if width == 5 else money(0)
        phone = f"({match.group(1)}) {match.group(2)}-{match.group(3)}"
        found[digits(phone)] = SummaryCharge(phone, equipment, services, one_time)
    return found


def include_unlisted_phones(division: Division, people: list[Person], text: str) -> None:
    known = {person.key: person for person in people}
    charges = summary_personal_charges(text)
    listed: dict[str, PersonSplit] = {}
    na: list[NaLine] = []
    for split in division.people:
        key = digits(split.phone)
        if key in known:
            listed.setdefault(key, split)
            continue
        na.append(_na_from_split(split))
    na.extend(division.na)
    for line in na:
        row = charges.get(digits(line.phone))
        if row is None:
            continue
        line.equipment = row.equipment
        line.services = row.services
        line.one_time = row.one_time
        line.phone = row.phone
    kept_na: list[NaLine] = []
    for line in na:
        key = digits(line.phone)
        if key in known:
            listed.setdefault(key, _split_from_na(known[key].phone, line))
            continue
        kept_na.append(line)
    for person in people:
        if person.key in listed:
            continue
        row = charges.get(person.key)
        listed[person.key] = PersonSplit(
            phone=person.phone,
            equipment=row.equipment if row else 0,
            services=row.services if row else 0,
            one_time=row.one_time if row else 0,
            share=0,
            total=0,
        )
    present = set(listed)
    final_na: list[NaLine] = []
    seen_na: set[str] = set()
    for line in kept_na:
        key = digits(line.phone)
        if not key:
            if _na_has_charge(line):
                final_na.append(line)
            continue
        if len(key) != 10 or key in seen_na or key in present:
            continue
        seen_na.add(key)
        final_na.append(line)
        present.add(key)
    for key, row in charges.items():
        if key in present:
            continue
        final_na.append(
            NaLine(
                phone=row.phone,
                equipment=row.equipment,
                services=row.services,
                one_time=row.one_time,
            )
        )
        present.add(key)
    phone_na = [line for line in final_na if len(digits(line.phone)) == 10]
    count = len(listed) + len(phone_na)
    if count == 0:
        return
    share = money(division.shared_pool / Decimal(count))
    division.share = share
    division.people = list(listed.values())
    division.na = final_na
    for split in division.people:
        split.share = share
        split.total = money(split.equipment + split.services + split.one_time + share)
    sharing = {id(line) for line in phone_na}
    for line in division.na:
        if id(line) in sharing:
            line.share = share
            line.total = money(line.equipment + line.services + line.one_time + share)
        else:
            line.share = money(0)


def _na_has_charge(line: NaLine) -> bool:
    if line.equipment or line.services or line.one_time or line.total:
        return True
    return any(item.amount for item in line.lines)


def _na_from_split(split: PersonSplit) -> NaLine:
    return NaLine(
        phone=split.phone,
        equipment=split.equipment,
        services=split.services,
        one_time=split.one_time,
        share=split.share,
        total=split.total,
        lines=list(split.lines),
    )


def _split_from_na(phone: str, line: NaLine) -> PersonSplit:
    return PersonSplit(
        phone=phone,
        equipment=line.equipment,
        services=line.services,
        one_time=line.one_time,
        share=line.share,
        total=line.total,
        lines=list(line.lines),
    )


def _amount(token: str):
    if token == "-":
        return money(0)
    return money(token)
