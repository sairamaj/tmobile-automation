import pytest

from fairline.list_status import format_status, guard_aws, status_sort_key
from fairline.store import create_processing, list_statuses, mark_failed


def test_format_status_orders_months_and_keeps_outcomes():
    text = format_status(
        [
            {
                "Type": "Status_Jan2026",
                "Status": "denied",
                "DecidedAt": "2026-01-25T00:00:00+00:00",
                "SourceKey": "inbox/SummaryBillJan2026.pdf",
            },
            {
                "Type": "Status_Oct2025",
                "Status": "approved",
                "BillTotal": "398.98",
                "PerLine": "21.89",
                "Difference": "-0.05",
                "SourceKey": "inbox/SummaryBillOct2025.pdf",
                "DecidedAt": "2025-10-24T00:00:00+00:00",
                "ApprovedKey": "approved/Oct2025/bill.pdf",
                "Breakdown": "{\"people\":[]}",
            },
            {
                "Type": "Status_Nov2025",
                "Status": "failed",
                "FailureReason": "unreadable",
                "SourceKey": "inbox/SummaryBillNov2025.pdf",
            },
            {
                "Type": "Status_StoreTest",
                "Status": "processing",
                "SourceKey": "inbox/other.pdf",
            },
        ]
    )
    lines = text.splitlines()
    months = [line.split()[0] for line in lines[1:]]
    assert months == ["Oct2025", "Nov2025", "Jan2026", "StoreTest"]
    assert "approved" in lines[1]
    assert "398.98" in lines[1]
    assert "approved/Oct2025/bill.pdf" in lines[1]
    assert "unreadable" in lines[2]
    assert "Breakdown" not in text
    assert status_sort_key({"Type": "Status_Dec2025"}) < status_sort_key({"Type": "Status_Jan2026"})


def test_guard_aws_refuses_local_endpoints(monkeypatch):
    monkeypatch.setenv("DYNAMODB_ENDPOINT", "http://127.0.0.1:8001")
    with pytest.raises(SystemExit, match="DYNAMODB_ENDPOINT"):
        guard_aws()


def test_guard_aws_refuses_local_key(monkeypatch):
    monkeypatch.delenv("DYNAMODB_ENDPOINT", raising=False)
    monkeypatch.delenv("S3_ENDPOINT", raising=False)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "local")
    with pytest.raises(SystemExit, match="AWS_ACCESS_KEY_ID"):
        guard_aws()


def test_list_statuses_returns_status_rows(table, clear_samples):
    assert create_processing(table, "Oct2025", "inbox/SummaryBillOct2025.pdf")
    mark_failed(table, "Oct2025", "unreadable")
    found = {item["Type"]: item for item in list_statuses(table)}
    assert found["Status_Oct2025"]["Status"] == "failed"
    assert found["Status_Oct2025"]["FailureReason"] == "unreadable"
    assert "Breakdown" not in found["Status_Oct2025"]
