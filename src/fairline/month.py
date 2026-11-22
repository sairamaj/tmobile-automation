from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

PACIFIC = ZoneInfo("America/Los_Angeles")


def month_from_filename(name: str) -> str | None:
    filename = name.split("/")[-1].split("\\")[-1]
    prefix = "SummaryBill"
    suffix = ".pdf"
    if not filename.startswith(prefix) or not filename.endswith(suffix):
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
