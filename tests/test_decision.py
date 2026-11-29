from datetime import datetime, timezone

from fairline.decision import apply_decision, handle_http
from fairline.mail import Message, Outbox
from fairline.proposal import handle_event
from fairline.store import get_status, list_details, list_summaries
from fairline.tokens import sign
from tests.expected_bills import as_division, load_expected

NOW = datetime(2025, 10, 24, 18, tzinfo=timezone.utc)


class Flaky:
    def __init__(self, inner, fail_address, times):
        self.inner = inner
        self.remaining = {fail_address: times}
        self.sent = []

    def send(self, message: Message) -> None:
        self.sent.append(message)
        left = self.remaining.get(message.to, 0)
        if left > 0:
            self.remaining[message.to] = left - 1
            raise OSError("send failed")
        self.inner.send(message)


def _propose(stack, mailer, month, division):
    from fairline.aws import s3_client

    key = f"inbox/SummaryBill{month}.pdf"
    s3_client(stack).put_object(Bucket=stack.bucket, Key=key, Body=b"%PDF-1.4 bill")

    def fake(pdf, people, settings):
        return division

    handle_event(
        {"Records": [{"s3": {"bucket": {"name": stack.bucket}, "object": {"key": key}}}]},
        stack,
        fake,
        mailer,
        NOW,
    )


def test_approve_writes_items_and_a_second_click_does_not_send(stack, clear_samples, tmp_path):
    october = as_division(load_expected()["Oct2025"])
    inner = Outbox(tmp_path)
    mailer = Flaky(inner, "line2@example.com", 1)
    _propose(stack, mailer, "Oct2025", october)
    status = get_status(__import__("fairline.aws", fromlist=["dynamodb_table"]).dynamodb_table(stack), "Oct2025")
    due = datetime.fromisoformat(status["DecisionDueAt"])
    token = sign("Oct2025", "approve", due, stack.token_secret)
    from fairline.aws import dynamodb_table

    table = dynamodb_table(stack)
    first = apply_decision("Oct2025", "approve", token, stack, mailer, NOW)
    assert first.changed
    assert len(list_details(table, "Oct2025")) == 11
    summary = list_summaries(table, "Oct2025")[0]
    assert summary["Total"] == "398.98"
    participants = [message for message in mailer.sent if message.kind == "participant"]
    assert {message.to for message in participants} == {row[2] for row in __import__("fairline.phones", fromlist=["SAMPLE_FIXTURE"]).SAMPLE_FIXTURE}
    own = next(message for message in participants if message.to == "primary@example.com")
    assert "(971) 336-6819" not in own.body
    sent_after = len(mailer.sent)
    second = apply_decision("Oct2025", "approve", token, stack, mailer, NOW)
    assert not second.changed
    assert len(mailer.sent) == sent_after


def test_deny_stores_nothing_and_failed_send_notifies_primary(stack, clear_samples, tmp_path):
    from fairline.aws import dynamodb_table, s3_client

    november = as_division(load_expected()["Nov2025"])
    inner = Outbox(tmp_path)
    mailer = Flaky(inner, "nobody", 0)
    _propose(stack, mailer, "Nov2025", november)
    table = dynamodb_table(stack)
    status = get_status(table, "Nov2025")
    due = datetime.fromisoformat(status["DecisionDueAt"])
    token = sign("Nov2025", "deny", due, stack.token_secret)
    page = handle_http(
        {
            "requestContext": {"http": {"method": "GET"}},
            "queryStringParameters": {"month": "Nov2025", "action": "deny", "token": token},
        }
    )
    assert page["statusCode"] == 200
    assert get_status(table, "Nov2025")["Status"] == "pending"
    result = apply_decision("Nov2025", "deny", token, stack, mailer, NOW)
    assert result.changed
    assert get_status(table, "Nov2025")["Status"] == "denied"
    assert list_summaries(table, "Nov2025") == []
    listed = s3_client(stack).list_objects_v2(Bucket=stack.bucket, Prefix="pending/Nov2025")
    assert listed.get("Contents", []) == []

    december = as_division(load_expected()["Dec2025"])
    failing = Flaky(inner, "line4@example.com", 2)
    _propose(stack, failing, "Dec2025", december)
    status = get_status(table, "Dec2025")
    due = datetime.fromisoformat(status["DecisionDueAt"])
    approve = sign("Dec2025", "approve", due, stack.token_secret)
    saved = apply_decision("Dec2025", "approve", approve, stack, failing, NOW)
    assert saved.changed
    notices = [message for message in failing.sent if message.kind == "notice"]
    assert notices and "line4@example.com" in notices[0].body
