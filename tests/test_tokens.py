from datetime import datetime, timedelta, timezone

import pytest

from fairline.mail import participant_message, proposal_message, warning_message
from fairline.tokens import InvalidToken, sign, verify


def test_token_rejects_expiry_wrong_secret_and_wrong_action():
    expires = datetime(2026, 1, 2, tzinfo=timezone.utc)
    token = sign("Oct2025", "approve", expires, "test-secret")
    claims = verify(token, "test-secret", expires)
    assert claims.action == "approve"
    with pytest.raises(InvalidToken):
        verify(token, "other-secret", expires)
    with pytest.raises(InvalidToken):
        verify(token, "test-secret", expires + timedelta(seconds=1))
    denied = sign("Oct2025", "deny", expires, "test-secret")
    assert verify(denied, "test-secret", expires).action == "deny"


def test_proposal_includes_the_decision_links(tmp_path):
    from fairline.mail import default_mailer
    from fairline.settings import Settings

    breakdown = {
        "bill_total": "398.98",
        "shared_pool": "240.74",
        "share": "21.89",
        "difference": "-0.05",
        "approve_token": "approve|token",
        "deny_token": "deny|token",
        "na": [],
        "people": [],
    }
    message = proposal_message(
        "Oct2025",
        "primary@example.com",
        breakdown,
        "due",
        "https://example.com/decide?action=approve&token=approve%7Ctoken",
        "https://example.com/decide?action=deny&token=deny%7Ctoken",
    )
    assert "https://example.com/decide?action=approve" in message.body
    settings = Settings(
        region="us-west-2",
        dynamodb_endpoint=None,
        s3_endpoint=None,
        bucket="fairline-local",
        mail_outbox=str(tmp_path),
        openai_model="gpt-4.1",
        token_secret="test-secret",
        ses_source="bills@example.com",
    )
    assert default_mailer(settings).__class__.__name__ == "Outbox"


def test_messages_keep_other_people_off_a_participant_note():
    breakdown = {
        "bill_total": "398.98",
        "shared_pool": "240.74",
        "share": "21.89",
        "difference": "-0.05",
        "approve_token": "approve-token",
        "deny_token": "deny-token",
        "na": [
            {
                "phone": "(503) 555-0199",
                "equipment": "10.00",
                "services": "0.00",
                "one_time": "1.00",
                "share": "23.20",
                "total": "34.20",
                "lines": [],
            },
            {
                "phone": "",
                "equipment": "0.00",
                "services": "0.00",
                "one_time": "0.00",
                "share": "0.00",
                "total": "0.00",
                "lines": [],
            },
        ],
        "people": [
            {
                "name": "Primary",
                "phone": "(503) 333-8192",
                "email": "primary@example.com",
                "equipment": "25.00",
                "services": "0.00",
                "one_time": "0.54",
                "share": "21.89",
                "total": "47.43",
                "lines": [{"description": "International roaming", "amount": "0.54"}],
            },
            {
                "name": "Line 4",
                "phone": "(971) 336-6819",
                "email": "line4@example.com",
                "equipment": "29.17",
                "services": "0.00",
                "one_time": "0.00",
                "share": "21.89",
                "total": "51.06",
                "lines": [],
            },
        ],
    }
    proposal = proposal_message("Oct2025", "primary@example.com", breakdown, "due")
    assert "(971) 336-6819" in proposal.body
    assert "approve-token" in proposal.body
    assert "T-Mobile total: 398.98 | Grand total: 132.69" in proposal.body
    assert "Grand total: 132.69 | T-Mobile total: 398.98" in proposal.body
    assert "Name | Phone | Equipment | Services | One-time | Share | Total" in proposal.body
    assert "Primary | (503) 333-8192 | 25.00 | 0.00 | 0.54 | 21.89 | 47.43" in proposal.body
    assert "  International roaming: 0.54" in proposal.body
    assert "Line 4 | (971) 336-6819 | 29.17 | 0.00 | 0.00 | 21.89 | 51.06" in proposal.body
    assert "| (503) 555-0199 (not in phone list) | 10.00 | 0.00 | 1.00 | 23.20 | 34.20" in proposal.body
    assert "no phone (not in phone list)" not in proposal.body
    assert "already gives that number the same share" in proposal.body
    own = participant_message("Oct2025", breakdown["people"][0])
    assert "47.43" in own.body
    assert "(971) 336-6819" not in own.body
    warning = warning_message("Oct2025", "primary@example.com", "over_tolerance", "-1.06", breakdown)
    assert "Approve token" not in warning.body
    assert "Approve:" not in warning.body
    assert "-1.06" in warning.body
    assert "Name | Phone | Equipment | Services | One-time | Share | Total" in warning.body
    assert "Primary | (503) 333-8192 | 25.00 | 0.00 | 0.54 | 21.89 | 47.43" in warning.body
    assert "  International roaming: 0.54" in warning.body
    assert "This month stops and will not be proposed again." in warning.body
