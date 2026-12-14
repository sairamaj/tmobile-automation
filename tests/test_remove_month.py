import pytest

from fairline.aws import s3_client
from fairline.remove_month import guard_aws, remove
from fairline.store import create_processing, get_status, write_bill_items


def test_remove_rejects_a_partial_month():
    with pytest.raises(SystemExit, match="Oct2025"):
        remove(None, "Oct")


def test_guard_aws_refuses_local_endpoints(monkeypatch):
    monkeypatch.setenv("S3_ENDPOINT", "http://127.0.0.1:9000")
    with pytest.raises(SystemExit, match="S3_ENDPOINT"):
        guard_aws()


def test_remove_clears_one_month(table, stack, clear_samples):
    create_processing(table, "Oct2025", "inbox/SummaryBillOct2025.pdf")
    create_processing(table, "Nov2025", "inbox/SummaryBillNov2025.pdf")
    write_bill_items(
        table,
        "Oct2025",
        {
            "bill_total": "1.00",
            "share": "1.00",
            "people": [
                {
                    "phone": "(503) 555-0100",
                    "share": "1.00",
                    "equipment": "0.00",
                    "services": "0.00",
                    "one_time": "0.00",
                    "total": "1.00",
                }
            ],
        },
    )
    longer = "Details_Oct20250_(503) 555-0199"
    table.put_item(Item={"Name": "Bills", "Type": longer, "Number": "x"})
    client = s3_client(stack)
    for key, body in (
        ("inbox/SummaryBillOct2025.pdf", b"oct"),
        ("inbox/Oct 25BillSummary.pdf", b"download"),
        ("pending/Oct2025/bill.pdf", b"pending"),
        ("approved/Oct2025/bill.pdf", b"approved"),
        ("inbox/SummaryBillNov2025.pdf", b"nov"),
        ("approved/Nov2025/bill.pdf", b"kept"),
    ):
        client.put_object(Bucket=stack.bucket, Key=key, Body=body)
    try:
        deleted, objects = remove(table, "Oct2025", client, stack.bucket)
        assert "Status_Oct2025" in deleted
        assert "Summary_Oct2025" in deleted
        assert "Details_Oct2025_(503) 555-0100" in deleted
        assert longer not in deleted
        assert get_status(table, "Oct2025") is None
        assert get_status(table, "Nov2025")["Status"] == "processing"
        assert table.get_item(Key={"Name": "Bills", "Type": longer}).get("Item")
    finally:
        table.delete_item(Key={"Name": "Bills", "Type": longer})
    assert set(objects) == {
        "inbox/SummaryBillOct2025.pdf",
        "inbox/Oct 25BillSummary.pdf",
        "pending/Oct2025/bill.pdf",
        "approved/Oct2025/bill.pdf",
    }
    kept = client.list_objects_v2(Bucket=stack.bucket, Prefix="approved/Nov2025/")
    assert [item["Key"] for item in kept.get("Contents", [])] == ["approved/Nov2025/bill.pdf"]
    inbox = client.list_objects_v2(Bucket=stack.bucket, Prefix="inbox/")
    assert [item["Key"] for item in inbox.get("Contents", [])] == ["inbox/SummaryBillNov2025.pdf"]
