import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    region: str
    dynamodb_endpoint: str | None
    s3_endpoint: str | None
    bucket: str
    mail_outbox: str | None
    openai_model: str
    token_secret: str
    table_name: str = "TMobile"


def load_settings() -> Settings:
    return Settings(
        region=os.environ.get("AWS_DEFAULT_REGION", "us-west-2"),
        dynamodb_endpoint=os.environ.get("DYNAMODB_ENDPOINT") or None,
        s3_endpoint=os.environ.get("S3_ENDPOINT") or None,
        bucket=os.environ.get("S3_BUCKET", "fairline-local"),
        mail_outbox=os.environ.get("MAIL_OUTBOX") or None,
        openai_model=os.environ.get("OPENAI_MODEL", "gpt-4.1"),
        token_secret=os.environ.get("APPROVAL_TOKEN_SECRET", ""),
    )


def require_local(settings: Settings) -> None:
    if not settings.dynamodb_endpoint or not settings.s3_endpoint:
        raise SystemExit(
            "Set DYNAMODB_ENDPOINT and S3_ENDPOINT. "
            "Local commands do not use the real AWS table."
        )
