import pytest

from fairline.list_month import format_month, guard_aws, show


def test_format_month_prints_summary_and_sorted_lines():
    text = format_month(
        "Jul2026",
        {"Total": "389.67", "PerLine": "22.43"},
        [
            {
                "Number": "(971) 901-8671",
                "PlanAmount": "22.43",
                "Equipment": "13.75",
                "Services": "0.00",
                "OneTimeCharge": "0.00",
                "Total": "36.18",
            },
            {
                "Number": "(503) 332-1774",
                "PlanAmount": "22.43",
                "Equipment": "20.83",
                "Services": "0.00",
                "OneTimeCharge": "0.00",
                "Total": "43.26",
            },
        ],
    )
    lines = text.splitlines()
    assert lines[0] == "Jul2026  total 389.67  share 22.43"
    assert lines[2].startswith("(503) 332-1774")
    assert lines[3].startswith("(971) 901-8671")
    assert "43.26" in lines[2]
    assert "36.18" in lines[3]


def test_format_month_notes_a_missing_summary():
    text = format_month("Oct2025", None, [])
    assert text.splitlines()[0] == "Oct2025  no summary item"
    assert "No line details." in text


def test_show_rejects_a_partial_month(monkeypatch):
    monkeypatch.delenv("DYNAMODB_ENDPOINT", raising=False)
    monkeypatch.delenv("S3_ENDPOINT", raising=False)
    monkeypatch.delenv("AWS_ACCESS_KEY_ID", raising=False)
    with pytest.raises(SystemExit, match="Oct2025"):
        show("us-west-2", "TMobile", "Oct")


def test_guard_aws_refuses_local_endpoints(monkeypatch):
    monkeypatch.setenv("DYNAMODB_ENDPOINT", "http://127.0.0.1:8001")
    with pytest.raises(SystemExit, match="DYNAMODB_ENDPOINT"):
        guard_aws()
