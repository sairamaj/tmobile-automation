import re
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

PACIFIC = ZoneInfo("America/Los_Angeles")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_DOWNLOADED = re.compile(
    rf"^({'|'.join(_MONTHS)}) (\d{{2}})BillSummary(\.pdf)?$",
    re.IGNORECASE,
)
_BILL_MONTH = re.compile(rf"^({'|'.join(_MONTHS)})\d{{4}}$")


def is_bill_month(token: str) -> bool:
    return _BILL_MONTH.fullmatch(token) is not None


def month_from_filename(name: str) -> str | None:
    filename = name.split("/")[-1].split("\\")[-1]
    downloaded = _DOWNLOADED.match(filename)
    if downloaded:
        month = downloaded.group(1).title()
        year = 2000 + int(downloaded.group(2))
        return f"{month}{year}"
    prefix = "SummaryBill"
    suffix = ".pdf"
    if not filename.startswith(prefix) or not filename.lower().endswith(suffix):
        return None
    token = filename[len(prefix) : -len(suffix)]
    if not token or any(char.isspace() for char in token):
        return None
    return token


def deadline(sent_at: datetime) -> datetime:
    local = sent_at.astimezone(PACIFIC)
    day = local.date()
    counted = 0
    while counted < 7:
        day += timedelta(days=1)
        if day.weekday() < 5:
            counted += 1
    return datetime.combine(day, time(23, 59, 59), tzinfo=PACIFIC)
