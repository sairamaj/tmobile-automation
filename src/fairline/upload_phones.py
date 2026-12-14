"""Replace PhoneNames on the AWS TMobile table from phones.csv."""

import argparse
import os
from pathlib import Path

from fairline.aws import dynamodb_table
from fairline.phones import Person, load_csv, local_csv_path, replace_all, validate
from fairline.settings import Settings


def people_rows(path: Path) -> list[tuple[str, str, str, bool]]:
    rows = load_csv(path)
    people = [Person(*row) for row in rows]
    if validate(people):
        raise SystemExit(
            f"{path} needs at least one person, exactly one Primary, and a 10-digit phone on every row."
        )
    names = [person.name for person in people]
    if len(names) != len(set(names)):
        raise SystemExit(f"{path} names must be unique. Name is the DynamoDB sort key.")
    if any(not person.email for person in people):
        raise SystemExit(f"{path} needs an email on every row.")
    return rows


def guard_aws() -> None:
    if os.environ.get("DYNAMODB_ENDPOINT") or os.environ.get("S3_ENDPOINT"):
        raise SystemExit(
            "Unset DYNAMODB_ENDPOINT and S3_ENDPOINT. This script writes PhoneNames on the AWS table."
        )
    if os.environ.get("AWS_ACCESS_KEY_ID") == "local":
        raise SystemExit("Unset AWS_ACCESS_KEY_ID. This shell still has the local test key.")


def upload(path: Path, region: str, table_name: str) -> None:
    guard_aws()
    rows = people_rows(path)
    settings = Settings(
        region=region,
        dynamodb_endpoint=None,
        s3_endpoint=None,
        bucket="",
        mail_outbox=None,
        openai_model="",
        token_secret="",
        table_name=table_name,
    )
    table = dynamodb_table(settings)
    table.load()
    replace_all(table, rows)
    primary = next(name for name, _phone, _email, is_primary in rows if is_primary)
    print(f"Wrote {len(rows)} PhoneNames rows on {table_name} in {region}. Primary: {primary}")


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(prog="fairline.upload_phones")
    parser.add_argument("--csv", type=Path, default=None)
    parser.add_argument("--region", default=os.environ.get("AWS_DEFAULT_REGION", "us-west-2"))
    parser.add_argument("--table", default="TMobile")
    args = parser.parse_args(argv)
    upload(args.csv or local_csv_path(), args.region, args.table)


if __name__ == "__main__":
    main()
