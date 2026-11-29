from datetime import datetime
from zoneinfo import ZoneInfo

from fairline.month import deadline, month_from_filename

PACIFIC = ZoneInfo("America/Los_Angeles")


def test_month_token_from_sample_name():
    assert month_from_filename("inbox/SummaryBillOct2025.pdf") == "Oct2025"
    assert month_from_filename(r"inbox\SummaryBillDec2025.pdf") == "Dec2025"
    assert month_from_filename("Sep 24BillSummary.pdf") == "Sep2024"
    assert month_from_filename(r"inbox\Sep 24BillSummary.pdf") == "Sep2024"
    assert month_from_filename("sep 24billsummary") == "Sep2024"


def test_other_names_are_unreadable():
    assert month_from_filename("inbox/notes.txt") is None
    assert month_from_filename("inbox/SummaryBillOct 2025.pdf") is None


def test_deadline_is_the_seventh_weekday_at_end_of_day():
    sent = datetime(2025, 10, 22, 15, 0, tzinfo=PACIFIC)
    due = deadline(sent)
    assert due.weekday() < 5
    assert due.hour == 23 and due.minute == 59 and due.second == 59
    counted = 0
    day = sent.date()
    while day < due.date():
        day = day.fromordinal(day.toordinal() + 1)
        if day.weekday() < 5:
            counted += 1
    assert counted == 7
    assert due.date().isoformat() == "2025-10-31"
