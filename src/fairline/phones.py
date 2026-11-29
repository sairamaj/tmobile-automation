from dataclasses import dataclass

from boto3.dynamodb.conditions import Key

SAMPLE_FIXTURE = [
    ("Jai", "(503) 333-8192", "primary@example.com", True),
    ("Sou", "(971) 336-6813", "line2@example.com", False),
    ("Praj", "(503) 901-4088", "line3@example.com", False),
    ("Nee", "(971) 336-6819", "line4@example.com", False),
    ("Nal", "(503) 332-1774", "line5@example.com", False),
    ("Pra", "(971) 901-8671", "line6@example.com", False),
    ("Line 7", "(971) 340-5485", "line7@example.com", False),
    ("Him", "(971) 706-1998", "line8@example.com", False),
    ("Sru", "(503) 442-2175", "line9@example.com", False),
    ("Sri", "(971) 336-6816", "line10@example.com", False),
    ("Sai", "(971) 678-2090", "line11@example.com", False),
]

LOCAL_FIXTURE = [
    *SAMPLE_FIXTURE,
    ("Line 12", "(503) 533-8673", "line12@example.com", False),
]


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
    if not people or len(people) > 12:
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
