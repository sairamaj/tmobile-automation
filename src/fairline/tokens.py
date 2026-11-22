import hmac
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256


class InvalidToken(Exception):
    pass


@dataclass(frozen=True)
class TokenClaims:
    month: str
    action: str
    expires_at: datetime


def sign(month: str, action: str, expires_at: datetime, secret: str) -> str:
    if action not in {"approve", "deny"}:
        raise InvalidToken("unknown action")
    if not secret:
        raise InvalidToken("missing secret")
    expires = int(expires_at.timestamp())
    payload = f"{month}|{action}|{expires}"
    digest = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), sha256).hexdigest()
    return f"{payload}|{digest}"


def verify(token: str, secret: str, now: datetime) -> TokenClaims:
    if not secret:
        raise InvalidToken("missing secret")
    parts = token.split("|")
    if len(parts) != 4:
        raise InvalidToken("malformed")
    month, action, expires, digest = parts
    if action not in {"approve", "deny"}:
        raise InvalidToken("unknown action")
    payload = f"{month}|{action}|{expires}"
    expected = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), sha256).hexdigest()
    if not hmac.compare_digest(digest, expected):
        raise InvalidToken("bad signature")
    try:
        expires_at = datetime.fromtimestamp(int(expires), tz=timezone.utc)
    except ValueError as error:
        raise InvalidToken("bad expiry") from error
    if now.timestamp() > expires_at.timestamp():
        raise InvalidToken("expired")
    return TokenClaims(month=month, action=action, expires_at=expires_at)
