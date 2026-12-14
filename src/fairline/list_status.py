"""Print the status of uploaded bills from the AWS TMobile table."""

import argparse
import os

from fairline.aws import dynamodb_table
from fairline.month import _MONTHS
from fairline.settings import Settings
from fairline.store import get_status, list_statuses


def guard_aws() -> None:
    if os.environ.get("DYNAMODB_ENDPOINT") or os.environ.get("S3_ENDPOINT"):
        raise SystemExit(
            "Unset DYNAMODB_ENDPOINT and S3_ENDPOINT. This script reads the AWS table."
        )
    if os.environ.get("AWS_ACCESS_KEY_ID") == "local":
        raise SystemExit("Unset AWS_ACCESS_KEY_ID. This shell still has the local test key.")


def month_token(item: dict) -> str:
    return str(item.get("Type", "")).removeprefix("Status_")


def status_sort_key(item: dict) -> tuple:
    token = month_token(item)
    for index, name in enumerate(_MONTHS):
        year = token[len(name) :]
        if token.startswith(name) and year.isdigit():
            return (int(year), index, token)
    return (9999, len(_MONTHS), token)


def format_status(items: list[dict]) -> str:
    headers = ("Month", "Status", "Total", "Share", "Diff", "Uploaded", "Notes")
    rows = [headers]
    for item in sorted(items, key=status_sort_key):
        rows.append(
            (
                month_token(item),
                _cell(item.get("Status")),
                _cell(item.get("BillTotal")),
                _cell(item.get("PerLine")),
                _cell(item.get("Difference")),
                _cell(item.get("SourceKey")),
                _notes(item),
            )
        )
    widths = [max(len(row[index]) for row in rows) for index in range(len(headers))]
    return "\n".join(_join(row, widths) for row in rows)


def show(region: str, table_name: str, month: str | None) -> None:
    guard_aws()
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
    if month:
        item = get_status(table, month)
        items = [item] if item else []
        missing = f"No status for {month} on {table_name} in {region}."
    else:
        items = list_statuses(table)
        missing = f"No bill status rows on {table_name} in {region}."
    if not items:
        if month:
            raise SystemExit(missing)
        print(missing)
        return
    print(format_status(items))
    label = "bill status row" if len(items) == 1 else "bill status rows"
    print(f"{len(items)} {label} on {table_name} in {region}.")


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(prog="fairline.list_status")
    parser.add_argument("month", nargs="?", help="One month, for example Oct2025")
    parser.add_argument("--region", default=os.environ.get("AWS_DEFAULT_REGION", "us-west-2"))
    parser.add_argument("--table", default="TMobile")
    args = parser.parse_args(argv)
    show(args.region, args.table, args.month)


def _notes(item: dict) -> str:
    parts = []
    status = item.get("Status")
    if status == "failed" and item.get("FailureReason"):
        parts.append(str(item["FailureReason"]))
    if status == "pending":
        if item.get("ProposalSentAt"):
            parts.append(f"sent {item['ProposalSentAt']}")
        if item.get("DecisionDueAt"):
            parts.append(f"due {item['DecisionDueAt']}")
        if item.get("PendingKey"):
            parts.append(str(item["PendingKey"]))
    if status in {"approved", "denied"} and item.get("DecidedAt"):
        parts.append(f"decided {item['DecidedAt']}")
    if item.get("ApprovedKey"):
        parts.append(str(item["ApprovedKey"]))
    return "  ".join(parts)


def _cell(value) -> str:
    if value is None:
        return ""
    return str(value)


def _join(row: tuple[str, ...], widths: list[int]) -> str:
    return "  ".join(cell.ljust(widths[index]) for index, cell in enumerate(row))


if __name__ == "__main__":
    main()
