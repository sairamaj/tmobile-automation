import base64
import json
from dataclasses import dataclass
from datetime import datetime, timezone

from fairline.aws import dynamodb_table, s3_client
from fairline.mail import Message, default_mailer, notice_message, participant_message
from fairline.phones import load, primary_of
from fairline.settings import Settings, ensure_settings
from fairline.store import get_status, mark_approved, mark_denied, write_bill_items
from fairline.tokens import InvalidToken, verify


@dataclass
class DecisionResult:
    status_code: int
    message: str
    changed: bool


def apply_decision(month, action, token, settings: Settings | None = None, mailer=None, now=None):
    settings = ensure_settings(settings)
    mailer = mailer or default_mailer(settings)
    now = now or datetime.now(timezone.utc)
    try:
        claims = verify(token, settings.token_secret, now)
    except InvalidToken as error:
        return DecisionResult(400, str(error), False)
    if claims.month != month or claims.action != action:
        return DecisionResult(400, "token does not match this decision", False)

    table = dynamodb_table(settings)
    status = get_status(table, month)
    if status is None or status.get("Status") != "pending":
        current = status.get("Status") if status else "missing"
        return DecisionResult(409, f"month is {current}", False)
    due = datetime.fromisoformat(status["DecisionDueAt"])
    if now.timestamp() > due.timestamp():
        return DecisionResult(400, "expired", False)

    if action == "deny":
        if not mark_denied(table, month, now):
            return DecisionResult(409, "month is no longer pending", False)
        _delete(settings, status.get("PendingKey"))
        return DecisionResult(200, f"{month} denied", True)

    if not mark_approved(table, month, now, f"approved/{month}/bill.pdf"):
        return DecisionResult(409, "month is no longer pending", False)
    pending_key = status.get("PendingKey")
    approved_key = f"approved/{month}/bill.pdf"
    _copy(settings, pending_key, approved_key)
    _delete(settings, pending_key)
    breakdown = json.loads(status["Breakdown"])
    write_bill_items(table, month, breakdown)
    failed = _send_participants(mailer, month, breakdown["people"])
    if failed:
        people = _safe_people(table)
        primary = primary_of(people)
        if primary is not None:
            try:
                mailer.send(notice_message(month, primary.email, failed))
            except Exception:
                print(f"{month} notice failed")
    return DecisionResult(200, f"{month} approved", True)


def handle_http(event, settings: Settings | None = None, mailer=None, now=None):
    method = event["requestContext"]["http"]["method"]
    params = event.get("queryStringParameters") or {}
    if method == "GET":
        token = params.get("token", "")
        action = params.get("action", "")
        month = params.get("month", "")
        body = (
            "<!doctype html><html><body>"
            f"<p>Fairline {action} {month}</p>"
            "<form method=\"post\">"
            f"<input type=\"hidden\" name=\"token\" value=\"{token}\">"
            f"<input type=\"hidden\" name=\"action\" value=\"{action}\">"
            f"<input type=\"hidden\" name=\"month\" value=\"{month}\">"
            f"<button type=\"submit\">{action}</button>"
            "</form></body></html>"
        )
        return {"statusCode": 200, "headers": {"content-type": "text/html"}, "body": body}
    if method == "POST":
        fields = _form(_request_body(event))
        result = apply_decision(
            fields.get("month", ""),
            fields.get("action", ""),
            fields.get("token", ""),
            settings=settings,
            mailer=mailer,
            now=now,
        )
        return {
            "statusCode": result.status_code,
            "headers": {"content-type": "text/html"},
            "body": f"<p>{result.message}</p>",
        }
    return {"statusCode": 405, "body": "method not allowed"}


def _send_participants(mailer, month, people) -> list[str]:
    failed = []
    for person in people:
        message = participant_message(month, person)
        if not _try_twice(mailer, message):
            failed.append(person["email"])
    return failed


def _try_twice(mailer, message: Message) -> bool:
    try:
        mailer.send(message)
        return True
    except Exception:
        try:
            mailer.send(message)
            return True
        except Exception:
            return False


def _copy(settings: Settings, source: str | None, dest: str) -> None:
    if not source:
        return
    client = s3_client(settings)
    client.copy_object(
        Bucket=settings.bucket,
        Key=dest,
        CopySource={"Bucket": settings.bucket, "Key": source},
    )


def _delete(settings: Settings, key: str | None) -> None:
    if not key:
        return
    s3_client(settings).delete_object(Bucket=settings.bucket, Key=key)


def _safe_people(table):
    try:
        return load(table)
    except Exception:
        return []


def _request_body(event) -> str:
    # HTTP API base64-encodes application/x-www-form-urlencoded bodies.
    raw = event.get("body") or ""
    if not event.get("isBase64Encoded") or not raw:
        return raw
    try:
        return base64.b64decode(raw).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return ""


def _form(body: str) -> dict[str, str]:
    from urllib.parse import parse_qs

    parsed = parse_qs(body, keep_blank_values=True)
    return {key: values[0] for key, values in parsed.items() if values}
