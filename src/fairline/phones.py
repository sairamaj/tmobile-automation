import csv
from dataclasses import dataclass
from pathlib import Path

from boto3.dynamodb.conditions import Key


def local_csv_path() -> Path:
    return Path(__file__).resolve().parents[2] / "phones.csv"


def load_csv(path: Path | None = None) -> list[tuple[str, str, str, bool]]:
    source = path or local_csv_path()
    with source.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        fields = {name.strip() for name in (reader.fieldnames or []) if name}
        missing = [name for name in ("Name", "Phone", "Email", "Primary") if name not in fields]
        if missing:
            raise ValueError(f"{source} is missing columns: {', '.join(missing)}")
        rows = []
        for item in reader:
            name = (item.get("Name") or "").strip()
            phone = (item.get("Phone") or "").strip()
            email = (item.get("Email") or "").strip()
            if not name and not phone and not email:
                continue
            flag = (item.get("Primary") or "").strip().lower()
            if flag not in {"true", "false"}:
                raise ValueError(f"{source} Primary must be true or false for {name or phone}")
            rows.append((name, phone, email, flag == "true"))
    return rows


def digits(phone: str) -> str:
    found = "".join(char for char in phone if char.isdigit())
    if len(found) < 10:
        return found
    return found[-10:]


@dataclass(frozen=True)
class Person:
    name: str
    phone: str
    email: str
    primary: bool

    @property
    def key(self) -> str:
        return digits(self.phone)


def validate(people: list[Person]) -> str | None:
    if not people:
        return "people_map"
    if sum(1 for person in people if person.primary) != 1:
        return "people_map"
    if any(len(person.key) != 10 for person in people):
        return "people_map"
    return None


def primary_of(people: list[Person]) -> Person | None:
    for person in people:
        if person.primary:
            return person
    return None


def load(table) -> list[Person]:
    response = table.query(KeyConditionExpression=Key("Name").eq("PhoneNames"))
    people = []
    for item in response.get("Items", []):
        people.append(
            Person(
                name=item["Type"],
                phone=item.get("Phone", ""),
                email=item.get("Email", ""),
                primary=bool(item.get("Primary", False)),
            )
        )
    return people


def replace_all(table, rows: list[tuple[str, str, str, bool]]) -> None:
    existing = table.query(KeyConditionExpression=Key("Name").eq("PhoneNames"))
    for item in existing.get("Items", []):
        table.delete_item(Key={"Name": "PhoneNames", "Type": item["Type"]})
    for name, phone, email, is_primary in rows:
        table.put_item(
            Item={
                "Name": "PhoneNames",
                "Type": name,
                "Phone": phone,
                "Email": email,
                "Primary": is_primary,
            }
        )
