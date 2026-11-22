from dataclasses import dataclass
from pathlib import Path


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
        path.write_text(
            f"To: {message.to}\nSubject: {message.subject}\n\n{message.body}\n",
            encoding="utf-8",
        )


def proposal_message(month: str, to: str, breakdown: dict, due: str) -> Message:
    lines = [
        f"Fairline proposal {month}",
        f"Bill total: {breakdown['bill_total']}",
        f"Shared pool: {breakdown['shared_pool']}",
        f"Share: {breakdown['share']}",
        f"Difference: {breakdown['difference']}",
        f"Deadline: {due}",
        "",
        "Phone | Equipment | Services | One-time | Share | Total",
    ]
    for person in breakdown["people"]:
        lines.append(
            " | ".join(
                [
                    person["phone"],
                    person["equipment"],
                    person["services"],
                    person["one_time"],
                    person["share"],
                    person["total"],
                ]
            )
        )
    lines.append("")
    lines.append("NA")
    if breakdown["na"]:
        for item in breakdown["na"]:
            phone = item["phone"] or "no phone"
            lines.append(f"{phone} | {item['description']} | {item['amount']}")
    else:
        lines.append("(none)")
    lines.append("")
    lines.append(f"Approve token: {breakdown['approve_token']}")
    lines.append(f"Deny token: {breakdown['deny_token']}")
    lines.append(f"Local approve: python -m fairline.local decide approve {month}")
    lines.append(f"Local deny: python -m fairline.local decide deny {month}")
    return Message(
        kind="proposal",
        to=to,
        subject=f"Fairline proposal {month}",
        body="\n".join(lines),
        month=month,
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


def warning_message(month: str, to: str, reason: str, difference: str | None = None) -> Message:
    lines = [f"Fairline stopped {month}", f"Reason: {reason}"]
    if reason == "over_tolerance" and difference is not None:
        lines.append(f"Difference: {difference}")
    if reason == "already_handled":
        lines.append("This month was already handled and will not be proposed again.")
    else:
        lines.append("This month stops and will not be proposed again.")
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
