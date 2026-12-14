from pathlib import Path

import pytest

from fairline.upload_phones import guard_aws, people_rows


def _write(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")


def test_people_rows_accepts_one_primary(tmp_path):
    csv_path = tmp_path / "phones.csv"
    _write(
        csv_path,
        "Name,Phone,Email,Primary\n"
        "Ada,(503) 555-0100,ada@example.com,true\n"
        "Bea,(503) 555-0101,bea@example.com,false\n",
    )
    rows = people_rows(csv_path)
    assert len(rows) == 2
    assert sum(1 for row in rows if row[3]) == 1


def test_people_rows_rejects_two_primaries(tmp_path):
    csv_path = tmp_path / "phones.csv"
    _write(
        csv_path,
        "Name,Phone,Email,Primary\n"
        "Ada,(503) 555-0100,ada@example.com,true\n"
        "Bea,(503) 555-0101,bea@example.com,true\n",
    )
    with pytest.raises(SystemExit, match="exactly one Primary"):
        people_rows(csv_path)


def test_people_rows_rejects_duplicate_names(tmp_path):
    csv_path = tmp_path / "phones.csv"
    _write(
        csv_path,
        "Name,Phone,Email,Primary\n"
        "Ada,(503) 555-0100,ada@example.com,true\n"
        "Ada,(503) 555-0101,other@example.com,false\n",
    )
    with pytest.raises(SystemExit, match="unique"):
        people_rows(csv_path)


def test_repo_phones_csv_is_ready():
    from fairline.phones import local_csv_path

    rows = people_rows(local_csv_path())
    assert len(rows) == 11
    assert sum(1 for row in rows if row[3]) == 1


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
