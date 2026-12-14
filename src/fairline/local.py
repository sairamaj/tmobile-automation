import argparse
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from fairline.aws import dynamodb_table, ensure_bucket, ensure_table, s3_client
from fairline.decision import apply_decision
from fairline.phones import load_csv, local_csv_path, replace_all
from fairline.proposal import handle_event
from fairline.settings import load_settings, require_local
from fairline.store import get_status
from fairline.tokens import sign


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(prog="fairline.local")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    sub.add_parser("seed")
    put = sub.add_parser("put")
    put.add_argument("pdf")
    put.add_argument("--key")
    sub.add_parser("once")
    watch = sub.add_parser("watch")
    watch.add_argument("--interval", type=float, default=5)
    decide = sub.add_parser("decide")
    decide.add_argument("action", choices=["approve", "deny"])
    decide.add_argument("month")
    args = parser.parse_args(argv)

    settings = load_settings()
    require_local(settings)
    _use_local_credentials(settings)
    if args.command == "init":
        ensure_table(settings)
        ensure_bucket(settings)
        print(f"table {settings.table_name} ready")
        print(f"bucket {settings.bucket} ready")
        return
    if args.command == "seed":
        rows = load_csv()
        replace_all(dynamodb_table(settings), rows)
        primary = next(row for row in rows if row[3])
        print(f"seeded {len(rows)} people from {local_csv_path().name}, primary {primary[0]} {primary[2]}")
        return
    if args.command == "put":
        _put(settings, args.pdf, args.key)
        return
    if args.command == "once":
        _once(settings)
        return
    if args.command == "watch":
        while True:
            _once(settings)
            time.sleep(args.interval)
    if args.command == "decide":
        _decide(settings, args.action, args.month)


def _use_local_credentials(settings) -> None:
    endpoint = settings.s3_endpoint or ""
    if "localhost" in endpoint or "127.0.0.1" in endpoint:
        os.environ["AWS_ACCESS_KEY_ID"] = "local"
        os.environ["AWS_SECRET_ACCESS_KEY"] = "localsecret"
        os.environ.setdefault("AWS_DEFAULT_REGION", "us-west-2")


def _put(settings, pdf_path: str, key: str | None) -> None:
    path = Path(pdf_path)
    destination = key or f"inbox/{path.name}"
    s3_client(settings).upload_file(str(path), settings.bucket, destination)
    print(f"uploaded {destination}")


def _once(settings) -> None:
    replace_all(dynamodb_table(settings), load_csv())
    client = s3_client(settings)
    response = client.list_objects_v2(Bucket=settings.bucket, Prefix="inbox/")
    for item in response.get("Contents", []):
        key = item["Key"]
        if key.endswith("/"):
            continue
        event = {"Records": [{"s3": {"bucket": {"name": settings.bucket}, "object": {"key": key}}}]}
        for result in handle_event(event, settings=settings):
            reason = result["reason"] or result["status"]
            print(f"{result['month']} {reason}")


def _decide(settings, action: str, month: str) -> None:
    if not settings.token_secret:
        raise SystemExit("Set APPROVAL_TOKEN_SECRET")
    status = get_status(dynamodb_table(settings), month)
    if status is None or "DecisionDueAt" not in status:
        raise SystemExit(f"{month} has no pending proposal")
    due = datetime.fromisoformat(status["DecisionDueAt"])
    token = sign(month, action, due, settings.token_secret)
    result = apply_decision(month, action, token, settings=settings, now=datetime.now(timezone.utc))
    print(result.message)
    if result.status_code >= 400:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
