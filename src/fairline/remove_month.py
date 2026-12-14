"""Delete one uploaded bill month from the AWS table and the Fairline bucket."""

import argparse
import os

import boto3
from botocore.exceptions import ClientError

from fairline.aws import dynamodb_table, s3_client
from fairline.month import is_bill_month, month_from_filename
from fairline.settings import Settings
from fairline.store import clear_month


def guard_aws() -> None:
    if os.environ.get("DYNAMODB_ENDPOINT") or os.environ.get("S3_ENDPOINT"):
        raise SystemExit(
            "Unset DYNAMODB_ENDPOINT and S3_ENDPOINT. This script deletes one month from the AWS table."
        )
    if os.environ.get("AWS_ACCESS_KEY_ID") == "local":
        raise SystemExit("Unset AWS_ACCESS_KEY_ID. This shell still has the local test key.")


def bucket_from_stack(region: str, stack_name: str) -> str | None:
    client = boto3.client("cloudformation", region_name=region)
    try:
        response = client.describe_stacks(StackName=stack_name)
    except ClientError as error:
        if error.response["Error"]["Code"] != "ValidationError":
            raise
        return None
    for output in response["Stacks"][0].get("Outputs", []):
        if output.get("OutputKey") == "BucketName" and output.get("OutputValue"):
            return output["OutputValue"]
    return None


def remove_bill_objects(client, bucket: str, month: str) -> list[str]:
    keys = []
    for prefix in (f"pending/{month}/", f"approved/{month}/"):
        keys.extend(_object_keys(client, bucket, prefix))
    for key in _object_keys(client, bucket, "inbox/"):
        if month_from_filename(key) == month:
            keys.append(key)
    for key in keys:
        client.delete_object(Bucket=bucket, Key=key)
    return keys


def remove(table, month: str, s3=None, bucket: str | None = None) -> tuple[list[str], list[str]]:
    if not is_bill_month(month):
        raise SystemExit("Month must look like Oct2025.")
    deleted = clear_month(table, month)
    objects = []
    if s3 is not None and bucket:
        objects = remove_bill_objects(s3, bucket, month)
    return deleted, objects


def show(region: str, table_name: str, month: str, stack_name: str, bucket: str | None) -> None:
    guard_aws()
    if not is_bill_month(month):
        raise SystemExit("Month must look like Oct2025.")
    settings = Settings(
        region=region,
        dynamodb_endpoint=None,
        s3_endpoint=None,
        bucket=bucket or "",
        mail_outbox=None,
        openai_model="",
        token_secret="",
        table_name=table_name,
    )
    table = dynamodb_table(settings)
    resolved = bucket or bucket_from_stack(region, stack_name)
    deleted, objects = remove(
        table,
        month,
        s3_client(settings) if resolved else None,
        resolved,
    )
    for type_name in deleted:
        print(f"Removed {type_name}")
    for key in objects:
        print(f"Removed s3://{resolved}/{key}")
    if not deleted and not objects:
        print(f"Nothing stored for {month} on {table_name} in {region}.")
    else:
        print(
            f"Removed {len(deleted)} DynamoDB items and {len(objects)} S3 objects for {month}."
        )
    if not resolved:
        print(f"No Fairline bucket found. S3 objects for {month} were left in place.")


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(prog="fairline.remove_month")
    parser.add_argument("month", help="Month to remove, for example Oct2025")
    parser.add_argument("--region", default=os.environ.get("AWS_DEFAULT_REGION", "us-west-2"))
    parser.add_argument("--table", default="TMobile")
    parser.add_argument("--stack", default="fairline")
    parser.add_argument("--bucket", default=None)
    args = parser.parse_args(argv)
    show(args.region, args.table, args.month, args.stack, args.bucket)


def _object_keys(client, bucket: str, prefix: str) -> list[str]:
    keys = []
    token = None
    while True:
        kwargs = {"Bucket": bucket, "Prefix": prefix}
        if token:
            kwargs["ContinuationToken"] = token
        response = client.list_objects_v2(**kwargs)
        for item in response.get("Contents", []):
            key = item["Key"]
            if not key.endswith("/"):
                keys.append(key)
        if not response.get("IsTruncated"):
            return keys
        token = response.get("NextContinuationToken")


if __name__ == "__main__":
    main()
