from datetime import datetime, timezone

from fairline.money import format_money
from fairline.phones import SAMPLE_FIXTURE, Person
from fairline.store import (
    create_processing,
    get_status,
    list_details,
    list_summaries,
    mark_approved,
    mark_denied,
    mark_pending,
    write_bill_items,
)
from tests.expected_bills import as_division, load_expected


def test_summary_is_written_only_after_approval(table, clear_samples):
    month = "StoreTest"
    people = [Person(*row) for row in SAMPLE_FIXTURE]
    division = as_division(load_expected()["Oct2025"])
    now = datetime(2025, 10, 24, tzinfo=timezone.utc)
    assert create_processing(table, month, "inbox/SummaryBillStoreTest.pdf")
    assert create_processing(table, month, "inbox/other.pdf") is False
    mark_pending(table, month, division, people, format_money("-0.05"), now, now, "pending/StoreTest/bill.pdf")
    assert list_summaries(table, month) == []
    assert mark_approved(table, month, now, "approved/StoreTest/bill.pdf")
    assert mark_approved(table, month, now, "approved/StoreTest/bill.pdf") is False
    write_bill_items(table, month, get_status(table, month) and __import__("json").loads(get_status(table, month)["Breakdown"]))
    summary = list_summaries(table, month)[0]
    assert summary["Total"] == "398.98"
    assert summary["PerLine"] == "21.89"
    assert isinstance(summary["Total"], str)
    details = list_details(table, month)
    assert len(details) == 11
    denied = "DecTest"
    assert create_processing(table, denied, "inbox/SummaryBillDecTest.pdf")
    mark_pending(table, denied, division, people, "-0.05", now, now, "pending/DecTest/bill.pdf")
    assert mark_denied(table, denied, now)
    assert list_summaries(table, denied) == []
    assert "Breakdown" not in get_status(table, denied)
