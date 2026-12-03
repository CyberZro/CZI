from datetime import UTC, date, datetime, time, timedelta
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

CENTRAL = ZoneInfo("America/Chicago")
SCHEDULED_TIME = time(9, 30)


def now_utc() -> datetime:
    return datetime.now(UTC)


def stamp(value: datetime) -> str:
    if value.utcoffset() is None:
        raise ValueError("A timezone-aware timestamp is required")
    return value.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse(value: object, *, as_of: datetime | None = None) -> datetime | None:
    """A source date-only value is not a timestamp. Do not guess its zone."""
    if not isinstance(value, str) or not 10 < len(value) <= 100:
        return None
    try:
        try:
            found = datetime.fromisoformat(value)
        except ValueError:
            found = parsedate_to_datetime(value)
        if found.utcoffset() is None:
            return None
        found = found.astimezone(UTC)
        if found.year < 1900 or (as_of and found > as_of + timedelta(minutes=15)):
            return None
        return found
    except (TypeError, ValueError, OverflowError):
        return None


def epoch(value: object, *, as_of: datetime) -> datetime | None:
    if type(value) is not int:
        return None
    try:
        return parse(stamp(datetime.fromtimestamp(value, UTC)), as_of=as_of)
    except (OSError, OverflowError, ValueError):
        return None


def iso_day(value: object) -> date | None:
    if not isinstance(value, str) or len(value) != 10:
        return None
    try:
        day = date.fromisoformat(value)
        return day if day.isoformat() == value else None
    except ValueError:
        return None


def local_day(value: datetime) -> date:
    if value.utcoffset() is None:
        raise ValueError("A timezone-aware timestamp is required")
    return value.astimezone(CENTRAL).date()


def civil_start(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=CENTRAL).astimezone(UTC)


def due_day(now: datetime, *, timer_catchup: bool = False) -> date | None:
    day = local_day(now)
    if now >= datetime.combine(day, SCHEDULED_TIME, tzinfo=CENTRAL):
        return day
    return day - timedelta(days=1) if timer_catchup else None


def display(value: str | None) -> str:
    parsed = parse(value)
    return parsed.astimezone(CENTRAL).strftime("%Y-%m-%d %H:%M %Z") if parsed else "Unknown"
