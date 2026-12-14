from datetime import datetime, timezone
from urllib.parse import quote, unquote_plus

from fairline.aws import dynamodb_table, s3_client
from fairline.check import Division, check_division
from fairline.divide import divide
from fairline.mail import default_mailer, proposal_message, warning_message
from fairline.money import format_money
from fairline.month import deadline, month_from_filename
from fairline.phones import digits, load, primary_of, validate
from fairline.settings import Settings, ensure_settings
from fairline.store import create_processing, get_status, mark_failed, mark_pending
from fairline.summary import bill_text, include_unlisted_phones, summary_personal_charges
from fairline.tokens import sign


def handle_event(event, settings: Settings | None = None, divide_bill=None, mailer=None, now=None):
    settings = ensure_settings(settings)
    divide_bill = divide_bill or _divide
    mailer = mailer or default_mailer(settings)
    now = now or datetime.now(timezone.utc)
    results = []
    for record in event.get("Records", []):
        results.append(
            _handle_record(record, settings, divide_bill, mailer, now)
        )
    return results


def _handle_record(record, settings, divide_bill, mailer, now) -> dict:
    bucket = record["s3"]["bucket"]["name"]
    key = unquote_plus(record["s3"]["object"]["key"])
    table = dynamodb_table(settings)
    client = s3_client(settings)
    month = month_from_filename(key)
    people = _safe_people(table)
    primary = primary_of(people)
    if month is None:
        _delete(client, bucket, key)
        _warn(mailer, "unknown", primary, "unreadable", None)
        return {"month": None, "status": "failed", "reason": "unreadable"}

    created = create_processing(table, month, key)
    if not created:
        existing = get_status(table, month) or {}
        if existing.get("SourceKey") == key:
            return {"month": month, "status": existing.get("Status", "processing"), "reason": None}
        _delete(client, bucket, key)
        _warn(mailer, month, primary, "already_handled", None)
        return {"month": month, "status": existing.get("Status"), "reason": "already_handled"}

    problem = validate(people)
    if problem:
        mark_failed(table, month, problem)
        _delete(client, bucket, key)
        _warn(mailer, month, primary, problem, None)
        return {"month": month, "status": "failed", "reason": problem}

    try:
        pdf = client.get_object(Bucket=bucket, Key=key)["Body"].read()
        if not pdf.startswith(b"%PDF"):
            raise UnreadableBill("file is not a PDF")
        division = divide_bill(pdf, people, settings)
        text = ""
        try:
            text = bill_text(pdf)
            include_unlisted_phones(division, people, text)
        except Exception as error:
            print(f"{month} could not read bill phones {_public(error)}")
        on_bill = set(summary_personal_charges(text)) if text else None
        result = check_division(division, people, on_bill or None)
    except Exception as error:
        mark_failed(table, month, "unreadable")
        _delete(client, bucket, key)
        _warn(mailer, month, primary, "unreadable", None)
        print(f"{month} unreadable {_public(error)}")
        return {"month": month, "status": "failed", "reason": "unreadable"}

    if not result.ok:
        mark_failed(table, month, result.reason)
        _delete(client, bucket, key)
        shown = result.reason
        if result.detail:
            shown = f"{result.reason}: {result.detail}"
            print(f"{month} {shown}")
        difference = format_difference(result.difference) if result.reason == "over_tolerance" else None
        breakdown = _failure_breakdown(month, division, people, result)
        _warn(mailer, month, primary, shown, difference, breakdown)
        return {"month": month, "status": "failed", "reason": result.reason}

    pending_key = f"pending/{month}/bill.pdf"
    client.copy_object(Bucket=bucket, Key=pending_key, CopySource={"Bucket": bucket, "Key": key})
    if key != pending_key:
        _delete(client, bucket, key)
    due = deadline(now)
    mark_pending(table, month, division, people, result.difference, now, due, pending_key)
    status = get_status(table, month)
    breakdown = _breakdown_with_tokens(status, settings, due)
    if primary is None:
        print(f"{month} pending with no primary email")
        return {"month": month, "status": "pending", "reason": None}
    approve_url, deny_url = _decision_urls(settings, month, breakdown)
    mailer.send(
        proposal_message(
            month,
            primary.email,
            breakdown,
            due.isoformat(),
            approve_url,
            deny_url,
        )
    )
    print(f"{month} pending difference {breakdown['difference']}")
    return {"month": month, "status": "pending", "reason": None}


def _decision_urls(settings: Settings, month: str, breakdown: dict) -> tuple[str, str]:
    base = (settings.decision_base_url or "").rstrip("/")
    if not base:
        return "", ""
    approve = quote(breakdown["approve_token"], safe="")
    deny = quote(breakdown["deny_token"], safe="")
    month_q = quote(month, safe="")
    return (
        f"{base}?month={month_q}&action=approve&token={approve}",
        f"{base}?month={month_q}&action=deny&token={deny}",
    )


def _divide(pdf: bytes, people, settings: Settings) -> Division:
    return divide(pdf, people, settings.openai_model)


def _safe_people(table):
    try:
        return load(table)
    except Exception:
        return []


def _failure_breakdown(month, division, people, result) -> dict | None:
    try:
        return _warning_breakdown(division, people, result.difference)
    except Exception as error:
        print(f"{month} could not list line details {_public(error)}")
        return None


def _warning_breakdown(division, people, difference) -> dict:
    by_key = {person.key: person for person in people}
    rows = []
    for split in division.people:
        person = by_key.get(digits(split.phone))
        phone = (person.phone if person else (split.phone or "")).strip() or "(no phone)"
        rows.append(
            {
                "name": person.name if person else "",
                "phone": phone,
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
    na = []
    for line in division.na:
        item = {
            "phone": (line.phone or "").strip(),
            "equipment": format_money(line.equipment),
            "services": format_money(line.services),
            "one_time": format_money(line.one_time),
            "share": format_money(line.share),
            "total": format_money(line.total),
            "lines": [
                {
                    "description": charge.description,
                    "amount": format_money(charge.amount),
                }
                for charge in line.lines
            ],
        }
        if line.description:
            item["description"] = line.description
        na.append(item)
    return {
        "bill_total": format_money(division.bill_total),
        "shared_pool": format_money(division.shared_pool),
        "share": format_money(division.share),
        "difference": format_money(difference),
        "people": rows,
        "na": na,
    }


def _warn(mailer, month, primary, reason, difference, breakdown=None) -> None:
    if primary is None or not primary.email:
        print(f"{month} {reason} with no primary email")
        return
    mailer.send(warning_message(month, primary.email, reason, difference, breakdown))


def _delete(client, bucket, key) -> None:
    client.delete_object(Bucket=bucket, Key=key)


def _breakdown_with_tokens(status, settings, due) -> dict:
    import json

    breakdown = json.loads(status["Breakdown"])
    breakdown["approve_token"] = sign(status["Type"].removeprefix("Status_"), "approve", due, settings.token_secret)
    breakdown["deny_token"] = sign(status["Type"].removeprefix("Status_"), "deny", due, settings.token_secret)
    return breakdown


def format_difference(value) -> str:
    from fairline.money import format_money

    return format_money(value)


def _public(error: Exception) -> str:
    import os

    text = str(error)
    key = os.environ.get("OPENAI_API_KEY", "")
    if key:
        text = text.replace(key, "[redacted]")
    return text
