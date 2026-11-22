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


def test_messages_keep_other_people_off_a_participant_note():
    breakdown = {
        "bill_total": "398.98",
        "shared_pool": "240.74",
        "share": "21.89",
        "difference": "-0.05",
        "approve_token": "approve-token",
        "deny_token": "deny-token",
        "na": [],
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
    own = participant_message("Oct2025", breakdown["people"][0])
    assert "47.43" in own.body
    assert "(971) 336-6819" not in own.body
    warning = warning_message("Oct2025", "primary@example.com", "over_tolerance", "-1.06")
    assert "Approve token" not in warning.body
    assert "-1.06" in warning.body
