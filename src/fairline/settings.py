import os
from dataclasses import dataclass, replace

import boto3


@dataclass(frozen=True)
class Settings:
    region: str
    dynamodb_endpoint: str | None
    s3_endpoint: str | None
    bucket: str
    mail_outbox: str | None
    openai_model: str
    token_secret: str
    ses_source: str | None = None
    decision_base_url: str | None = None
    openai_secret_id: str | None = None
    approval_secret_id: str | None = None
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
        ses_source=os.environ.get("SES_SOURCE") or None,
        decision_base_url=os.environ.get("DECISION_BASE_URL") or None,
        openai_secret_id=os.environ.get("OPENAI_SECRET_ID") or None,
        approval_secret_id=os.environ.get("APPROVAL_TOKEN_SECRET_ID") or None,
    )


def ensure_settings(value) -> Settings:
    # Lambda calls handler(event, context). That context is not a Settings value.
    if isinstance(value, Settings):
        return value
    return resolve_runtime_secrets(load_settings())


def resolve_runtime_secrets(settings: Settings) -> Settings:
    token = settings.token_secret
    if not token and settings.approval_secret_id:
        token = _read_secret(settings.approval_secret_id, settings.region)
    if not os.environ.get("OPENAI_API_KEY") and settings.openai_secret_id:
        os.environ["OPENAI_API_KEY"] = _read_secret(settings.openai_secret_id, settings.region)
    return replace(settings, token_secret=token)


def _read_secret(secret_id: str, region: str) -> str:
    client = boto3.client("secretsmanager", region_name=region)
    return client.get_secret_value(SecretId=secret_id)["SecretString"]


def require_local(settings: Settings) -> None:
    if not settings.dynamodb_endpoint or not settings.s3_endpoint:
        raise SystemExit(
            "Set DYNAMODB_ENDPOINT and S3_ENDPOINT. "
            "Local commands do not use the real AWS table."
        )
