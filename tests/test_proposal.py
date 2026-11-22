from datetime import datetime, timezone

from fairline.divide import UnreadableBill
from fairline.mail import Outbox
from fairline.proposal import handle_event
from fairline.store import get_status, list_summaries
from tests.expected_bills import as_division, load_expected

NOW = datetime(2025, 10, 24, 18, tzinfo=timezone.utc)


def _event(bucket, key):
    return {"Records": [{"s3": {"bucket": {"name": bucket}, "object": {"key": key}}}]}


def _upload(stack, key, body):
    from fairline.aws import s3_client

    s3_client(stack).put_object(Bucket=stack.bucket, Key=key, Body=body)


def test_passing_bill_proposes_and_does_not_write_summary(stack, clear_samples, tmp_path):
    october = as_division(load_expected()["Oct2025"])
    calls = {"count": 0}

    def fake(pdf, people, settings):
        calls["count"] += 1
        return october

    key = "inbox/SummaryBillOct2025.pdf"
    _upload(stack, key, b"%PDF-1.4 october")
    mailer = Outbox(tmp_path)
    result = handle_event(_event(stack.bucket, key), stack, fake, mailer, NOW)[0]
    assert result["status"] == "pending"
    assert calls["count"] == 1
    assert list_summaries(clear_samples and __import__("fairline.aws", fromlist=["dynamodb_table"]).dynamodb_table(stack), "Oct2025") == []
    proposal = next(tmp_path.glob("proposal-*"))
    text = proposal.read_text(encoding="utf-8")
    assert "47.43" in text
    assert "Approve token:" in text

    again = handle_event(_event(stack.bucket, key), stack, fake, mailer, NOW)[0]
    assert again["reason"] is None
    assert calls["count"] == 1

    other = "inbox/again/SummaryBillOct2025.pdf"
    _upload(stack, other, b"%PDF-1.4 october")
    second = handle_event(_event(stack.bucket, other), stack, fake, mailer, NOW)[0]
    assert second["reason"] == "already_handled"
    warnings = list(tmp_path.glob("warning-*"))
    assert warnings
    assert calls["count"] == 1


def test_over_tolerance_and_unreadable_stop_the_month(stack, clear_samples, tmp_path):
    from fairline.aws import dynamodb_table

    bad = as_division(load_expected()["Oct2025"])
    bad.people[0].total = bad.people[0].total - __import__("fairline.money", fromlist=["money"]).money("2.00")

    def fake(pdf, people, settings):
        if b"BAD" in pdf:
            return bad
        raise UnreadableBill("nope")

    mailer = Outbox(tmp_path)
    table = dynamodb_table(stack)
    _upload(stack, "inbox/SummaryBillOct2025.pdf", b"%PDF-1.4 BAD")
    result = handle_event(_event(stack.bucket, "inbox/SummaryBillOct2025.pdf"), stack, fake, mailer, NOW)[0]
    assert result["reason"] == "over_tolerance"
    assert get_status(table, "Oct2025")["Status"] == "failed"
    assert list_summaries(table, "Oct2025") == []
    warning = next(tmp_path.glob("warning-*")).read_text(encoding="utf-8")
    assert "Difference:" in warning

    clear_samples
    from fairline.store import clear_month

    clear_month(table, "Nov2025")
    _upload(stack, "inbox/SummaryBillNov2025.pdf", b"%PDF-1.4 plain")
    unread = handle_event(_event(stack.bucket, "inbox/SummaryBillNov2025.pdf"), stack, fake, mailer, NOW)[0]
    assert unread["reason"] == "unreadable"
    assert get_status(table, "Nov2025")["Status"] == "failed"
