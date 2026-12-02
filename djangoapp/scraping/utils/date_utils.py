from dataclasses import dataclass
from datetime import date, datetime, time
import re
from typing import Optional
from zoneinfo import ZoneInfo
from dateutil import parser as dateutil_parser


IST_ZONE_NAME = 'Asia/Kolkata'
IST_TZ = ZoneInfo(IST_ZONE_NAME)

TIME_INDICATOR_REGEX = re.compile(
    r'(\d{1,2}:\d{2}|\d{1,2}\s*(?:am|pm)|[Tt]\d{2}:\d{2}|IST|UTC|GMT|[+-]\d{2}:?\d{2})',
    re.IGNORECASE,
)


@dataclass
class ParsedEventDateTime:
    event_date: Optional[date]
    event_time: Optional[time]
    time_known: bool
    timezone_name: str = IST_ZONE_NAME


def parse_event_datetime(
    raw_value: Optional[str],
    default_timezone: str = IST_ZONE_NAME,
) -> ParsedEventDateTime:
    """
    Parse ISO-8601 or natural-language date/time strings safely into Asia/Kolkata local date and time.
    Avoids guessing a fake clock time when input only specifies a calendar date.
    """
    if not raw_value or not isinstance(raw_value, str):
        return ParsedEventDateTime(None, None, False, default_timezone)

    cleaned = ' '.join(raw_value.strip().split())
    if not cleaned:
        return ParsedEventDateTime(None, None, False, default_timezone)

    # Normalize trailing "IST" token that dateutil doesn't map natively without tzinfos
    tzinfos = {
        'IST': IST_TZ,
        'UTC': ZoneInfo('UTC'),
        'GMT': ZoneInfo('UTC'),
    }

    has_explicit_time = bool(TIME_INDICATOR_REGEX.search(cleaned))

    try:
        parsed = dateutil_parser.parse(cleaned, fuzzy=True, tzinfos=tzinfos)
    except (ValueError, OverflowError, TypeError):
        return ParsedEventDateTime(None, None, False, default_timezone)

    if parsed.year < 2020 or parsed.year > 2035:
        return ParsedEventDateTime(None, None, False, default_timezone)

    target_tz = IST_TZ if default_timezone == IST_ZONE_NAME else ZoneInfo(default_timezone)

    if has_explicit_time:
        if parsed.tzinfo is not None:
            localized = parsed.astimezone(target_tz)
        else:
            localized = parsed.replace(tzinfo=target_tz)
        return ParsedEventDateTime(
            event_date=localized.date(),
            event_time=localized.time().replace(microsecond=0),
            time_known=True,
            timezone_name=IST_ZONE_NAME,
        )

    return ParsedEventDateTime(
        event_date=parsed.date(),
        event_time=None,
        time_known=False,
        timezone_name=IST_ZONE_NAME,
    )
