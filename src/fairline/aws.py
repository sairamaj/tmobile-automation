import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from fairline.settings import Settings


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


def ensure_table(settings: Settings) -> None:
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


def ensure_bucket(settings: Settings) -> None:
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
