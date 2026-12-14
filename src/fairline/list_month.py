"""Print one month's summary and line details from the AWS TMobile table."""

import argparse
import os

from fairline.aws import dynamodb_table
from fairline.month import is_bill_month
from fairline.settings import Settings
from fairline.store import list_details, list_summaries


def guard_aws() -> None:
    if os.environ.get("DYNAMODB_ENDPOINT") or os.environ.get("S3_ENDPOINT"):
        raise SystemExit(
            "Unset DYNAMODB_ENDPOINT and S3_ENDPOINT. This script reads the AWS table."
        )
    if os.environ.get("AWS_ACCESS_KEY_ID") == "local":
        raise SystemExit("Unset AWS_ACCESS_KEY_ID. This shell still has the local test key.")


def format_month(month: str, summary: dict | None, details: list[dict]) -> str:
    lines = [_summary_line(month, summary)]
    headers = ("Phone", "Plan", "Equipment", "Services", "OneTime", "Total")
    rows = [headers]
    for item in sorted(details, key=lambda row: str(row.get("Number", ""))):
        rows.append(
            (
                _cell(item.get("Number")),
                _cell(item.get("PlanAmount")),
                _cell(item.get("Equipment")),
                _cell(item.get("Services")),
                _cell(item.get("OneTimeCharge")),
                _cell(item.get("Total")),
            )
        )
    if len(rows) == 1:
        lines.append("No line details.")
        return "\n".join(lines)
    widths = [max(len(row[index]) for row in rows) for index in range(len(headers))]
    lines.extend(_join(row, widths) for row in rows)
    return "\n".join(lines)


def show(region: str, table_name: str, month: str) -> None:
    guard_aws()
    if not is_bill_month(month):
        raise SystemExit("Month must look like Oct2025.")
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
    summaries = list_summaries(table, month)
    details = list_details(table, month)
    if not summaries and not details:
        raise SystemExit(f"No bill items for {month} on {table_name} in {region}.")
    print(format_month(month, summaries[0] if summaries else None, details))
    label = "line detail" if len(details) == 1 else "line details"
    print(f"{len(details)} {label} for {month} on {table_name} in {region}.")


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(prog="fairline.list_month")
    parser.add_argument("month", help="One month, for example Oct2025")
    parser.add_argument("--region", default=os.environ.get("AWS_DEFAULT_REGION", "us-west-2"))
    parser.add_argument("--table", default="TMobile")
    args = parser.parse_args(argv)
    show(args.region, args.table, args.month)


def _summary_line(month: str, summary: dict | None) -> str:
    if summary is None:
        return f"{month}  no summary item"
    return f"{month}  total {_cell(summary.get('Total'))}  share {_cell(summary.get('PerLine'))}"


def _cell(value) -> str:
    if value is None:
        return ""
    return str(value)


def _join(row: tuple[str, ...], widths: list[int]) -> str:
    return "  ".join(cell.ljust(widths[index]) for index, cell in enumerate(row))


if __name__ == "__main__":
    main()
