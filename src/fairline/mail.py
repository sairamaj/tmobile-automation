from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

import boto3

from fairline.money import format_money, money
from fairline.settings import Settings


@dataclass
class Message:
    kind: str
    to: str
    subject: str
    body: str
    month: str


class Outbox:
    def __init__(self, directory: str) -> None:
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    def send(self, message: Message) -> None:
        safe_to = message.to.replace("@", "_at_").replace("/", "_")
        path = self.directory / f"{message.kind}-{message.month}-{safe_to}.txt"
        text = f"To: {message.to}\nSubject: {message.subject}\n\n{message.body}\n"
        if (
            message.kind != "proposal"
            and path.exists()
            and path.read_text(encoding="utf-8") != text
        ):
            stamp = sha256(message.body.encode("utf-8")).hexdigest()[:8]
            path = self.directory / f"{message.kind}-{message.month}-{safe_to}-{stamp}.txt"
        path.write_text(text, encoding="utf-8")


class SesMailer:
    def __init__(self, source: str, region: str) -> None:
        self.source = source
        self.client = boto3.client("ses", region_name=region)

    def send(self, message: Message) -> None:
        self.client.send_email(
            Source=self.source,
            Destination={"ToAddresses": [message.to]},
            Message={
                "Subject": {"Data": message.subject, "Charset": "UTF-8"},
                "Body": {"Text": {"Data": message.body, "Charset": "UTF-8"}},
            },
        )


def default_mailer(settings: Settings):
    if settings.mail_outbox:
        return Outbox(settings.mail_outbox)
    if not settings.ses_source:
        raise RuntimeError("Set MAIL_OUTBOX or SES_SOURCE")
    return SesMailer(settings.ses_source, settings.region)


def proposal_message(
    month: str,
    to: str,
    breakdown: dict,
    due: str,
    approve_url: str = "",
    deny_url: str = "",
) -> Message:
    lines = [f"Fairline proposal {month}", *_account_lines(breakdown, deadline=due), ""]
    lines.append(f"Approve token: {breakdown['approve_token']}")
    lines.append(f"Deny token: {breakdown['deny_token']}")
    if approve_url:
        lines.append(f"Approve: {approve_url}")
    if deny_url:
        lines.append(f"Deny: {deny_url}")
    lines.append(f"Local approve: python -m fairline.local decide approve {month}")
    lines.append(f"Local deny: python -m fairline.local decide deny {month}")
    return Message(
        kind="proposal",
        to=to,
        subject=f"Fairline proposal {month}",
        body="\n".join(lines),
        month=month,
    )


def _account_lines(breakdown: dict, deadline: str | None = None) -> list[str]:
    lines = [
        f"T-Mobile total: {breakdown['bill_total']} | Grand total: {_distribution_total(breakdown)}",
        f"Shared pool: {breakdown['shared_pool']}",
        f"Share: {breakdown['share']}",
        f"Difference: {breakdown['difference']}",
    ]
    if deadline is not None:
        lines.append(f"Deadline: {deadline}")
    lines.extend(["", "Name | Phone | Equipment | Services | One-time | Share | Total"])
    for person in breakdown["people"]:
        _append_split(lines, person.get("name", ""), person["phone"], person)
    missing = [item for item in breakdown.get("na") or [] if not _blank_unmatched(item)]
    for item in missing:
        _append_split(lines, "", _missing_phone(item), item)
    if missing:
        lines.append(
            "Add each number marked not in phone list so that person can be emailed. "
            "This split already gives that number the same share."
        )
    lines.append("")
    lines.append(
        f"Grand total: {_distribution_total(breakdown)} | T-Mobile total: {breakdown['bill_total']}"
    )
    return lines


def _append_split(lines: list[str], name: str, phone: str, item: dict) -> None:
    lines.append(_split_row(name, phone, item))
    for charge in item.get("lines") or []:
        description = str(charge.get("description") or "").strip()
        if not description:
            continue
        lines.append(f"  {description}: {format_money(charge.get('amount', '0.00'))}")


def _distribution_total(breakdown: dict) -> str:
    total = money(0)
    for person in breakdown.get("people", []):
        total += money(person["total"])
    for item in breakdown.get("na") or []:
        if _blank_unmatched(item):
            continue
        total += money(item["total"] if "total" in item else item.get("amount", "0.00"))
    return format_money(total)


def _blank_unmatched(item: dict) -> bool:
    if (item.get("phone") or "").strip():
        return False
    fields = ("equipment", "services", "one_time", "share", "total", "amount")
    if any(money(item.get(field) or 0) for field in fields):
        return False
    return not any(money(line.get("amount") or 0) for line in item.get("lines") or [])


def _missing_phone(item: dict) -> str:
    phone = item.get("phone") or "no phone"
    label = f"{phone} (not in phone list)"
    if item.get("description") and "equipment" not in item:
        return f"{label}: {item['description']}"
    return label


def _split_row(name: str, phone: str, item: dict, share: str | None = None) -> str:
    return " | ".join(
        [
            name,
            phone,
            format_money(item.get("equipment", "0.00")),
            format_money(item.get("services", "0.00")),
            format_money(item.get("one_time", "0.00")),
            share if share is not None else format_money(item.get("share", "0.00")),
            format_money(item["total"] if "total" in item else item.get("amount", "0.00")),
        ]
    )


def participant_message(month: str, person: dict) -> Message:
    lines = [
        f"Fairline split {month}",
        person["name"],
        f"Equipment: {person['equipment']}",
        f"Services: {person['services']}",
        f"One-time: {person['one_time']}",
    ]
    for item in person.get("lines", []):
        lines.append(f"- {item['description']}: {item['amount']}")
    lines.append(f"Share: {person['share']}")
    lines.append(f"Total: {person['total']}")
    return Message(
        kind="participant",
        to=person["email"],
        subject=f"Your Fairline split for {month}",
        body="\n".join(lines),
        month=month,
    )


def warning_message(
    month: str,
    to: str,
    reason: str,
    difference: str | None = None,
    breakdown: dict | None = None,
) -> Message:
    lines = [f"Fairline stopped {month}", f"Reason: {reason}"]
    if reason == "over_tolerance" and difference is not None:
        lines.append(f"Difference: {difference}")
    if reason == "already_handled":
        lines.append("This month was already handled and will not be proposed again.")
    else:
        lines.append("This month stops and will not be proposed again.")
    if breakdown:
        lines.append("")
        lines.extend(_account_lines(breakdown))
    return Message(
        kind="warning",
        to=to,
        subject=f"Fairline warning {month}",
        body="\n".join(lines),
        month=month,
    )


def notice_message(month: str, to: str, failed: list[str]) -> Message:
    body = "\n".join(
        [
            f"Fairline saved {month}.",
            "These participant messages did not send:",
            *failed,
        ]
    )
    return Message(
        kind="notice",
        to=to,
        subject=f"Fairline notice {month}",
        body=body,
        month=month,
    )
