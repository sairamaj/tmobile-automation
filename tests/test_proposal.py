from datetime import datetime, timezone

from fairline.divide import UnreadableBill
from fairline.mail import Outbox
from fairline.proposal import handle_event
from fairline.store import get_status, list_summaries
from tests.conftest import install_people
from tests.expected_bills import as_division, load_expected

NOW = datetime(2025, 10, 24, 18, tzinfo=timezone.utc)


def _event(bucket, key):
    return {"Records": [{"s3": {"bucket": {"name": bucket}, "object": {"key": key}}}]}


def _upload(stack, key, body):
    from fairline.aws import s3_client

    s3_client(stack).put_object(Bucket=stack.bucket, Key=key, Body=body)


def test_passing_bill_proposes_and_does_not_write_summary(stack, clear_samples, tmp_path):
    october = as_division(load_expected()["Oct2025"])
    install_people(stack, october)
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
    install_people(stack, bad)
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
    assert "Name | Phone | Equipment | Services | One-time | Share | Total" in warning
    assert "(503) 333-8192" in warning
    assert "45.43" in warning
    assert "Approve" not in warning

    clear_samples
    from fairline.store import clear_month

    clear_month(table, "Nov2025")
    _upload(stack, "inbox/SummaryBillNov2025.pdf", b"%PDF-1.4 plain")
    unread = handle_event(_event(stack.bucket, "inbox/SummaryBillNov2025.pdf"), stack, fake, mailer, NOW)[0]
    assert unread["reason"] == "unreadable"
    assert get_status(table, "Nov2025")["Status"] == "failed"


def test_over_tolerance_warning_lists_each_line(stack, clear_samples, tmp_path):
    from fairline.check import ChargeLine, Division, PersonSplit
    from fairline.phones import load_csv
    from fairline.store import clear_month
    from fairline.aws import dynamodb_table

    chosen = [row for row in load_csv() if row[3] or row[0] == "Jayasree"]
    splits = []
    for name, phone, _email, _primary in chosen:
        roaming = name == "Jayasree"
        splits.append(
            PersonSplit(
                phone=phone,
                equipment="10.00",
                services="0.00",
                one_time="1.25" if roaming else "0.00",
                share="5.00",
                total="16.25" if roaming else "15.00",
                lines=[ChargeLine("International roaming", "1.25")] if roaming else [],
            )
        )
    division = Division(bill_total="100.00", shared_pool="10.00", share="5.00", people=splits)
    install_people(stack, division)
    clear_month(dynamodb_table(stack), "Jul2026")

    def fake(pdf, people, settings):
        return division

    mailer = Outbox(tmp_path)
    _upload(stack, "inbox/SummaryBillJul2026.pdf", b"%PDF-1.4 BAD")
    result = handle_event(
        _event(stack.bucket, "inbox/SummaryBillJul2026.pdf"), stack, fake, mailer, NOW
    )[0]
    assert result["reason"] == "over_tolerance"
    warning = next(tmp_path.glob("warning-*Jul2026*")).read_text(encoding="utf-8")
    assert "Reason: over_tolerance" in warning
    assert "Difference:" in warning
    assert "Jayasree | (503) 333-8192 | 10.00 | 0.00 | 1.25 | 5.00 | 16.25" in warning
    assert "  International roaming: 1.25" in warning
    assert "Sai | (971) 678-2090 | 10.00 | 0.00 | 0.00 | 5.00 | 15.00" in warning
    assert "Approve" not in warning
    assert "This month stops and will not be proposed again." in warning


def test_blank_phone_warning_lists_the_parsed_lines(stack, clear_samples, tmp_path):
    from fairline.aws import dynamodb_table
    from fairline.check import ChargeLine, Division, PersonSplit
    from fairline.phones import load_csv
    from fairline.store import clear_month

    chosen = [row for row in load_csv() if row[3] or row[0] == "Jayasree"]
    splits = [
        PersonSplit(
            phone="",
            equipment="159.41",
            services="0.00",
            one_time="0.00",
            share="0.00",
            total="159.41",
            lines=[ChargeLine("Account", "159.41")],
        )
    ]
    for name, phone, _email, _primary in chosen:
        splits.append(
            PersonSplit(
                phone=phone,
                equipment="0.00",
                services="0.00",
                one_time="0.00",
                share="0.00",
                total="0.00",
            )
        )
    division = Division(bill_total="159.41", shared_pool="0.00", share="0.00", people=splits)
    install_people(stack, division)
    clear_month(dynamodb_table(stack), "Jul2026")

    def fake(pdf, people, settings):
        return division

    mailer = Outbox(tmp_path)
    _upload(stack, "inbox/SummaryBillJul2026.pdf", b"%PDF-1.4 BAD")
    result = handle_event(
        _event(stack.bucket, "inbox/SummaryBillJul2026.pdf"), stack, fake, mailer, NOW
    )[0]
    assert result["reason"] == "unreadable"
    warning = next(tmp_path.glob("warning-*Jul2026*")).read_text(encoding="utf-8")
    assert "Reason: unreadable: a line has no phone number" in warning
    assert "| (no phone) | 159.41 | 0.00 | 0.00 | 0.00 | 159.41" in warning
    assert "  Account: 159.41" in warning
    assert "Jayasree | (503) 333-8192 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00" in warning
    assert "Approve" not in warning


class _LambdaContext:
    aws_request_id = "req-1"
    function_name = "fairline-ProposalFunction"


def test_proposal_handler_ignores_lambda_context(monkeypatch, tmp_path):
    from fairline.settings import Settings

    loaded = Settings(
        region="us-west-2",
        dynamodb_endpoint=None,
        s3_endpoint=None,
        bucket="fairline-test",
        mail_outbox=str(tmp_path),
        openai_model="gpt-4.1",
        token_secret="secret",
    )
    monkeypatch.setattr("fairline.settings.load_settings", lambda: loaded)
    monkeypatch.setattr("fairline.settings.resolve_runtime_secrets", lambda settings: settings)
    assert handle_event({"Records": []}, _LambdaContext()) == []


def test_proposal_handler_keeps_explicit_settings(monkeypatch, tmp_path):
    from fairline.settings import Settings

    def fail_load():
        raise AssertionError("explicit settings should be kept")

    monkeypatch.setattr("fairline.settings.load_settings", fail_load)
    settings = Settings(
        region="us-west-2",
        dynamodb_endpoint=None,
        s3_endpoint=None,
        bucket="fairline-test",
        mail_outbox=str(tmp_path),
        openai_model="gpt-4.1",
        token_secret="secret",
    )
    assert handle_event({"Records": []}, settings) == []
