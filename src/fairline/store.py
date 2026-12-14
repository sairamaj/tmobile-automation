import json
from datetime import datetime

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from fairline.check import ChargeLine, Division, NaLine, PersonSplit, na_line_from_payload
from fairline.money import format_money, money
from fairline.phones import Person, digits


def _status_key(month: str) -> dict[str, str]:
    return {"Name": "Bills", "Type": f"Status_{month}"}


def create_processing(table, month: str, source_key: str) -> bool:
    try:
        table.put_item(
            Item={
                "Name": "Bills",
                "Type": f"Status_{month}",
                "Status": "processing",
                "SourceKey": source_key,
            },
            ConditionExpression="attribute_not_exists(#type)",
            ExpressionAttributeNames={"#type": "Type"},
        )
        return True
    except ClientError as error:
        if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def get_status(table, month: str) -> dict | None:
    response = table.get_item(Key=_status_key(month))
    return response.get("Item")


def mark_pending(
    table,
    month: str,
    division: Division,
    people: list[Person],
    difference,
    sent_at: datetime,
    due_at: datetime,
    pending_key: str,
) -> None:
    table.update_item(
        Key=_status_key(month),
        UpdateExpression=(
            "SET #status = :state, Breakdown = :breakdown, BillTotal = :total, "
            "PerLine = :share, Difference = :difference, ProposalSentAt = :sent, "
            "DecisionDueAt = :due, PendingKey = :pendingkey"
        ),
        ConditionExpression="#status = :processing",
        ExpressionAttributeNames={"#status": "Status"},
        ExpressionAttributeValues={
            ":state": "pending",
            ":processing": "processing",
            ":breakdown": dump_breakdown(division, people, difference),
            ":total": format_money(division.bill_total),
            ":share": format_money(division.share),
            ":difference": format_money(difference),
            ":sent": sent_at.isoformat(),
            ":due": due_at.isoformat(),
            ":pendingkey": pending_key,
        },
    )


def mark_failed(table, month: str, reason: str) -> None:
    table.update_item(
        Key=_status_key(month),
        UpdateExpression=(
            "SET #status = :failed, FailureReason = :reason "
            "REMOVE Breakdown, BillTotal, PerLine, Difference, PendingKey, "
            "ProposalSentAt, DecisionDueAt"
        ),
        ConditionExpression="#status = :processing",
        ExpressionAttributeNames={"#status": "Status"},
        ExpressionAttributeValues={
            ":failed": "failed",
            ":processing": "processing",
            ":reason": reason,
        },
    )


def mark_denied(table, month: str, decided_at: datetime) -> bool:
    try:
        table.update_item(
            Key=_status_key(month),
            UpdateExpression=(
                "SET #status = :denied, DecidedAt = :at "
                "REMOVE Breakdown, BillTotal, PerLine, Difference, PendingKey"
            ),
            ConditionExpression="#status = :pending",
            ExpressionAttributeNames={"#status": "Status"},
            ExpressionAttributeValues={
                ":denied": "denied",
                ":pending": "pending",
                ":at": decided_at.isoformat(),
            },
        )
        return True
    except ClientError as error:
        if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def mark_approved(table, month: str, decided_at: datetime, approved_key: str) -> bool:
    try:
        table.update_item(
            Key=_status_key(month),
            UpdateExpression=(
                "SET #status = :approved, DecidedAt = :at, ApprovedKey = :key"
            ),
            ConditionExpression="#status = :pending",
            ExpressionAttributeNames={"#status": "Status"},
            ExpressionAttributeValues={
                ":approved": "approved",
                ":pending": "pending",
                ":at": decided_at.isoformat(),
                ":key": approved_key,
            },
        )
        return True
    except ClientError as error:
        if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def write_bill_items(table, month: str, breakdown: dict) -> None:
    table.put_item(
        Item={
            "Name": "Bills",
            "Type": f"Summary_{month}",
            "Total": breakdown["bill_total"],
            "PerLine": breakdown["share"],
        }
    )
    for person in breakdown["people"]:
        phone = person["phone"]
        table.put_item(
            Item={
                "Name": "Bills",
                "Type": f"Details_{month}_{phone}",
                "Number": phone,
                "PlanAmount": person["share"],
                "Equipment": person["equipment"],
                "Services": person["services"],
                "OneTimeCharge": person["one_time"],
                "Total": person["total"],
            }
        )


_STATUS_FIELDS = (
    "Name",
    "Type",
    "Status",
    "SourceKey",
    "FailureReason",
    "DecidedAt",
    "ApprovedKey",
    "BillTotal",
    "PerLine",
    "Difference",
    "ProposalSentAt",
    "DecisionDueAt",
    "PendingKey",
)


def list_statuses(table) -> list[dict]:
    names = {f"#a{index}": field for index, field in enumerate(_STATUS_FIELDS)}
    items: list[dict] = []
    start_key = None
    while True:
        kwargs = {
            "KeyConditionExpression": Key("Name").eq("Bills")
            & Key("Type").begins_with("Status_"),
            "ProjectionExpression": ", ".join(names),
            "ExpressionAttributeNames": names,
        }
        if start_key:
            kwargs["ExclusiveStartKey"] = start_key
        response = table.query(**kwargs)
        items.extend(response.get("Items", []))
        start_key = response.get("LastEvaluatedKey")
        if not start_key:
            return items


def list_summaries(table, month: str) -> list[dict]:
    response = table.query(
        KeyConditionExpression=Key("Name").eq("Bills")
        & Key("Type").eq(f"Summary_{month}")
    )
    return response.get("Items", [])


def list_details(table, month: str) -> list[dict]:
    response = table.query(
        KeyConditionExpression=Key("Name").eq("Bills")
        & Key("Type").begins_with(f"Details_{month}_")
    )
    return response.get("Items", [])


def clear_month(table, month: str) -> list[str]:
    deleted = []
    start_key = None
    while True:
        kwargs = {
            "KeyConditionExpression": Key("Name").eq("Bills")
            & Key("Type").begins_with(f"Details_{month}_"),
        }
        if start_key:
            kwargs["ExclusiveStartKey"] = start_key
        response = table.query(**kwargs)
        for item in response.get("Items", []):
            table.delete_item(Key={"Name": "Bills", "Type": item["Type"]})
            deleted.append(item["Type"])
        start_key = response.get("LastEvaluatedKey")
        if not start_key:
            break
    for kind in ("Status_", "Summary_"):
        type_name = f"{kind}{month}"
        key = {"Name": "Bills", "Type": type_name}
        if table.get_item(Key=key).get("Item"):
            table.delete_item(Key=key)
            deleted.append(type_name)
    return deleted


def _dump_na(line: NaLine) -> dict:
    payload = {
        "phone": line.phone,
        "equipment": format_money(line.equipment),
        "services": format_money(line.services),
        "one_time": format_money(line.one_time),
        "share": format_money(line.share),
        "total": format_money(line.total),
        "lines": [
            {
                "description": item.description,
                "amount": format_money(item.amount),
            }
            for item in line.lines
        ],
    }
    if line.description:
        payload["description"] = line.description
    return payload


def dump_breakdown(division: Division, people: list[Person], difference) -> str:
    by_key = {person.key: person for person in people}
    payload = {
        "bill_total": format_money(division.bill_total),
        "shared_pool": format_money(division.shared_pool),
        "share": format_money(division.share),
        "difference": format_money(difference),
        "categories": {
            key: format_money(value) for key, value in division.categories.items()
        },
        "people": [],
        "na": [_dump_na(line) for line in division.na],
    }
    for split in division.people:
        person = by_key[digits(split.phone)]
        payload["people"].append(
            {
                "name": person.name,
                "phone": person.phone,
                "email": person.email,
                "equipment": format_money(split.equipment),
                "services": format_money(split.services),
                "one_time": format_money(split.one_time),
                "share": format_money(split.share),
                "total": format_money(split.total),
                "lines": [
                    {
                        "description": line.description,
                        "amount": format_money(line.amount),
                    }
                    for line in split.lines
                ],
            }
        )
    return json.dumps(payload)


def load_breakdown(raw: str) -> dict:
    payload = json.loads(raw)
    for person in payload["people"]:
        for field in ("equipment", "services", "one_time", "share", "total"):
            person[field] = format_money(money(person[field]))
    return payload


def division_from_breakdown(payload: dict) -> Division:
    people = []
    for person in payload["people"]:
        people.append(
            PersonSplit(
                phone=person["phone"],
                equipment=person["equipment"],
                services=person["services"],
                one_time=person["one_time"],
                share=person["share"],
                total=person["total"],
                lines=[
                    ChargeLine(line["description"], line["amount"])
                    for line in person.get("lines", [])
                ],
            )
        )
    na = [na_line_from_payload(line) for line in payload.get("na", [])]
    return Division(
        bill_total=payload["bill_total"],
        shared_pool=payload["shared_pool"],
        share=payload["share"],
        people=people,
        na=na,
        categories=payload.get("categories", {}),
    )
