import time

import boto3
from botocore.config import Config
from botocore.exceptions import (
    ClientError,
    ConnectTimeoutError,
    ConnectionClosedError,
    EndpointConnectionError,
)

from fairline.settings import Settings

# Docker accepts TCP on the published port before S3Mock and DynamoDB Local
# are serving HTTP. Retry that startup window instead of failing init.
_STARTUP_ATTEMPTS = 60
_STARTUP_ERRORS = (ConnectionClosedError, EndpointConnectionError, ConnectTimeoutError)


def dynamodb_table(settings: Settings):
    resource = boto3.resource(
        "dynamodb",
        region_name=settings.region,
        endpoint_url=settings.dynamodb_endpoint,
    )
    return resource.Table(settings.table_name)


def s3_client(settings: Settings):
    return boto3.client(
        "s3",
        region_name=settings.region,
        endpoint_url=settings.s3_endpoint,
        config=Config(s3={"addressing_style": "path"}),
    )


def _until_ready(operation):
    for attempt in range(_STARTUP_ATTEMPTS):
        try:
            return operation()
        except _STARTUP_ERRORS:
            if attempt == _STARTUP_ATTEMPTS - 1:
                raise
            time.sleep(1)


def ensure_table(settings: Settings) -> None:
    def create() -> None:
        resource = boto3.resource(
            "dynamodb",
            region_name=settings.region,
            endpoint_url=settings.dynamodb_endpoint,
        )
        try:
            resource.create_table(
                TableName=settings.table_name,
                KeySchema=[
                    {"AttributeName": "Name", "KeyType": "HASH"},
                    {"AttributeName": "Type", "KeyType": "RANGE"},
                ],
                AttributeDefinitions=[
                    {"AttributeName": "Name", "AttributeType": "S"},
                    {"AttributeName": "Type", "AttributeType": "S"},
                ],
                ProvisionedThroughput={"ReadCapacityUnits": 5, "WriteCapacityUnits": 5},
            )
            resource.Table(settings.table_name).wait_until_exists()
        except ClientError as error:
            if error.response["Error"]["Code"] != "ResourceInUseException":
                raise

    _until_ready(create)


def ensure_bucket(settings: Settings) -> None:
    def create() -> None:
        client = s3_client(settings)
        try:
            client.create_bucket(
                Bucket=settings.bucket,
                CreateBucketConfiguration={"LocationConstraint": settings.region},
            )
        except ClientError as error:
            code = error.response["Error"]["Code"]
            if code not in {"BucketAlreadyOwnedByYou", "BucketAlreadyExists"}:
                raise

    _until_ready(create)
