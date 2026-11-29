import base64
import json
import os

from openai import OpenAI

from fairline.check import ChargeLine, Division, PersonSplit, na_line_from_payload
from fairline.phones import Person

RULES = """
You divide one T-Mobile summary bill.

Read amounts only from the THIS BILL SUMMARY table.
Do not add the later tax breakdown.
Do not add usage details that the bill says are for information only.
The shared pool is the Plans total in that table, including the Account row.
Taxes and fees inside Plans are already in that total.
The Account row is not a person.
Every phone printed in THIS BILL SUMMARY must appear once.
A listed phone goes in people. Any other phone goes in NA.
Do not drop a phone because it is missing from the list.
Do not put an unlisted phone in people.
Divide the shared pool by every listed person plus every NA phone.
Round half a cent away from zero to the nearest cent.
Give every listed person and every NA phone that same share, including a
person with no personal charges, a line the bill marks removed, and a new
phone that is not in the list.
A charge with no phone goes to NA and does not receive a share. Use "" for
that phone. Its share is 0.00.
Equipment, Services, and One-time charges stay on the phone in that row.
Those figures are already net of device promotions.
An international roaming charge printed as a one-time charge stays on that phone.
Each NA entry is one phone, with the same Equipment, Services, and One-time
figures as a listed phone. Copy the phone as printed on the bill.
A total is equipment + services + one-time + share.
bill_total is the bill TOTAL DUE.
Money fields are decimal strings with two digits, such as "21.89".
Use "0.00" for a category that is not on the bill.
Do not put device promotions in discounts. They are already inside Equipment.
Return every listed phone exactly once, copied from the list.
""".strip()

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["bill_total", "shared_pool", "share", "categories", "people", "na"],
    "properties": {
        "bill_total": {"type": "string"},
        "shared_pool": {"type": "string"},
        "share": {"type": "string"},
        "categories": {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "base",
                "taxes",
                "surcharges",
                "discounts",
                "protection",
                "international",
            ],
            "properties": {
                "base": {"type": "string"},
                "taxes": {"type": "string"},
                "surcharges": {"type": "string"},
                "discounts": {"type": "string"},
                "protection": {"type": "string"},
                "international": {"type": "string"},
            },
        },
        "people": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "phone",
                    "equipment",
                    "services",
                    "one_time",
                    "lines",
                    "share",
                    "total",
                ],
                "properties": {
                    "phone": {"type": "string"},
                    "equipment": {"type": "string"},
                    "services": {"type": "string"},
                    "one_time": {"type": "string"},
                    "share": {"type": "string"},
                    "total": {"type": "string"},
                    "lines": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["description", "amount"],
                            "properties": {
                                "description": {"type": "string"},
                                "amount": {"type": "string"},
                            },
                        },
                    },
                },
            },
        },
        "na": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["phone", "equipment", "services", "one_time", "share", "lines", "total"],
                "properties": {
                    "phone": {"type": "string"},
                    "equipment": {"type": "string"},
                    "services": {"type": "string"},
                    "one_time": {"type": "string"},
                    "share": {"type": "string"},
                    "total": {"type": "string"},
                    "lines": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["description", "amount"],
                            "properties": {
                                "description": {"type": "string"},
                                "amount": {"type": "string"},
                            },
                        },
                    },
                },
            },
        },
    },
}


class UnreadableBill(Exception):
    pass


def divide(pdf: bytes, people: list[Person], model: str | None = None) -> Division:
    key = os.environ.get("OPENAI_API_KEY", "")
    if not key:
        raise UnreadableBill("OPENAI_API_KEY is not set")
    chosen = model or os.environ.get("OPENAI_MODEL", "gpt-4.1")
    roster = [{"name": person.name, "phone": person.phone} for person in people]
    prompt = RULES + "\n\nPeople:\n" + json.dumps(roster)
    encoded = base64.b64encode(pdf).decode("ascii")
    client = OpenAI()
    try:
        response = client.responses.create(
            model=chosen,
            input=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "input_file",
                            "filename": "bill.pdf",
                            "file_data": f"data:application/pdf;base64,{encoded}",
                        },
                        {"type": "input_text", "text": prompt},
                    ],
                }
            ],
            text={
                "format": {
                    "type": "json_schema",
                    "name": "bill_split",
                    "strict": True,
                    "schema": SCHEMA,
                }
            },
        )
        raw = response.output_text
    except Exception as error:
        raise UnreadableBill(_public_error(error, key)) from error
    try:
        return division_from_payload(json.loads(raw))
    except (json.JSONDecodeError, KeyError, TypeError) as error:
        raise UnreadableBill("OpenAI returned a division that could not be read") from error


def division_from_payload(payload: dict) -> Division:
    people = [
        PersonSplit(
            phone=item["phone"],
            equipment=item["equipment"],
            services=item["services"],
            one_time=item["one_time"],
            share=item["share"],
            total=item["total"],
            lines=[
                ChargeLine(line["description"], line["amount"])
                for line in item.get("lines", [])
            ],
        )
        for item in payload["people"]
    ]
    na = [na_line_from_payload(item) for item in payload.get("na", [])]
    return Division(
        bill_total=payload["bill_total"],
        shared_pool=payload["shared_pool"],
        share=payload["share"],
        people=people,
        na=na,
        categories=payload.get("categories", {}),
    )


def _public_error(error: Exception, key: str) -> str:
    text = str(error)
    if key:
        text = text.replace(key, "[redacted]")
    return text
