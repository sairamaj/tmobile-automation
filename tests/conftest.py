import os
import socket

import pytest

from fairline.aws import ensure_bucket, ensure_table
from fairline.phones import load_csv, replace_all
from fairline.settings import load_settings
from fairline.store import clear_month


def _port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), 1):
            return True
    except OSError:
        return False


@pytest.fixture
def stack(tmp_path):
    if not _port_open(8001) or not _port_open(9000):
        pytest.skip("Start DynamoDB Local on port 8001 and the local S3 server on port 9000")
    os.environ["AWS_ACCESS_KEY_ID"] = "local"
    os.environ["AWS_SECRET_ACCESS_KEY"] = "localsecret"
    os.environ["AWS_DEFAULT_REGION"] = "us-west-2"
    os.environ["DYNAMODB_ENDPOINT"] = "http://127.0.0.1:8001"
    os.environ["S3_ENDPOINT"] = "http://127.0.0.1:9000"
    os.environ["S3_BUCKET"] = "fairline-local"
    os.environ["MAIL_OUTBOX"] = str(tmp_path)
    os.environ["APPROVAL_TOKEN_SECRET"] = "test-secret"
    settings = load_settings()
    ensure_table(settings)
    ensure_bucket(settings)
    replace_all(ensure_table_table(settings), load_csv())
    yield settings
    replace_all(ensure_table_table(settings), load_csv())


def install_people(stack, division) -> None:
    from fairline.phones import digits

    keys = {digits(person.phone) for person in division.people}
    rows = [row for row in load_csv() if digits(row[1]) in keys]
    replace_all(ensure_table_table(stack), rows)


def ensure_table_table(settings):
    from fairline.aws import dynamodb_table

    return dynamodb_table(settings)


@pytest.fixture
def table(stack):
    return ensure_table_table(stack)


@pytest.fixture
def clear_samples(table, stack):
    from fairline.aws import s3_client

    for month in ("Oct2025", "Nov2025", "Dec2025", "StoreTest", "DecTest"):
        clear_month(table, month)
    client = s3_client(stack)
    for prefix in ("inbox/", "pending/", "approved/"):
        response = client.list_objects_v2(Bucket=stack.bucket, Prefix=prefix)
        for item in response.get("Contents", []):
            client.delete_object(Bucket=stack.bucket, Key=item["Key"])
    return stack
