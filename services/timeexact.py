"""Exact durations: every sum and balance is computed in whole seconds, hours only appear at the output.

Times are entered as 'HH:MM' and the statements give hours with 2 decimals, so every duration of the app is a whole
number of seconds (a minute is 60 s, 0.01 h is 36 s). Hours as floats are not exact (7:50 = 7.8333... h), and
rounding them to 2 decimals before adding up loses up to 18 s per value, which adds up over days and months.
So the services convert to seconds (int), add and subtract exactly, and round only the numbers they hand out
(`hours()`, half away from zero, decided on the exact value).

The saved state keeps its format: entries still carry their hours as floats (`totalStundenHeute`,
`remoteStundenHeute`). A float of seconds / 3600 converts back to exactly the same seconds, and for older entries
whose hours were stored rounded the exact time follows from the entry's start, end and break (see
`entry_net_seconds`).
"""
import math
from fractions import Fraction

SECONDS_PER_MINUTE = 60
SECONDS_PER_HOUR = 3600
SECONDS_PER_DAY = 24 * SECONDS_PER_HOUR
CENTI_HOUR = 36                 # 0.01 h, the resolution of the statements
TOLERANCE = CENTI_HOUR // 2     # 18 s: a value shown with 2 decimals is at most this far from the exact time


def _round_half_away(value):
    """Nearest integer of an exact number (Fraction/int); .5 is rounded away from zero."""
    value = Fraction(value)
    sign = -1 if value < 0 else 1
    return sign * math.floor(abs(value) + Fraction(1, 2))


def _exact(value, allow_str=False):
    """The value as an exact Fraction, or None for anything that is not a finite number (bool and None included)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, str) and allow_str:
        try:
            value = float(value)
        except (ValueError, OverflowError):
            return None
    if isinstance(value, Fraction):
        return value
    if isinstance(value, int):
        return Fraction(value)
    if isinstance(value, float) and math.isfinite(value):
        return Fraction(value)
    return None


def hours_to_seconds(value, default=0, allow_str=False):
    """Hours (int/float) as whole seconds; `default` for anything else (None, bool, NaN, text unless `allow_str`)."""
    exact = _exact(value, allow_str)
    return default if exact is None else _round_half_away(exact * SECONDS_PER_HOUR)


def minutes_to_seconds(value, default=0):
    exact = _exact(value)
    return default if exact is None else _round_half_away(exact * SECONDS_PER_MINUTE)


def statement_hours_to_seconds(value, default=0):
    """Hours of a statement (2 decimals, authoritative) as seconds: 41.50 h -> 149400 s, -0.01 h -> -36 s."""
    exact = _exact(value)
    return default if exact is None else _round_half_away(exact * 100) * CENTI_HOUR


def at_statement_resolution(seconds):
    """Seconds taken to 0.01 h (36 s) like the time statement credits a day: 28200 s (7:50) -> 28188 s (7.83 h).
    Half away from zero, decided on the exact value."""
    return _round_half_away(Fraction(seconds) / CENTI_HOUR) * CENTI_HOUR


def exceeds(value, limit):
    """True when `value` is above `limit` (both seconds) as the statement shows them, at 0.01 h: every limit
    decision (quota, flextime) is taken on the values at statement resolution, so the screen and the rating agree.
    12 s above a limit still shows the limit (not over), 18 s (0.005 h) rounds up (over)."""
    return at_statement_resolution(value) > at_statement_resolution(limit)


def falls_below(value, limit):
    """True when `value` is below `limit` (both seconds) at statement resolution (see `exceeds`)."""
    return at_statement_resolution(value) < at_statement_resolution(limit)


def hours_exact(seconds):
    """Hours as float, without rounding (for stored values: converts back to the same seconds)."""
    return float(Fraction(seconds) / SECONDS_PER_HOUR)


def hours(seconds, digits=2):
    """Hours rounded for the output (default 2 decimals), decided on the exact value, .5 away from zero."""
    scale = 10 ** digits
    return _round_half_away(Fraction(seconds) * scale / SECONDS_PER_HOUR) / scale


def ratio(part, whole):
    """part / whole as an exact Fraction (0 when whole is 0)."""
    return Fraction(part) / Fraction(whole) if whole else Fraction(0)


def rounded(value, digits=2):
    """An exact number (Fraction/int) rounded for the output, .5 away from zero."""
    scale = 10 ** digits
    return _round_half_away(Fraction(value) * scale) / scale


def clock_to_seconds(value):
    """Seconds since midnight of a strict 'HH:MM'; None when it is not one."""
    if not isinstance(value, str) or len(value) != 5 or value[2] != ':':
        return None
    hh, mm = value[:2], value[3:]
    if not (hh.isascii() and hh.isdigit() and mm.isascii() and mm.isdigit()):
        return None
    if int(hh) > 23 or int(mm) > 59:
        return None
    return int(hh) * SECONDS_PER_HOUR + int(mm) * SECONDS_PER_MINUTE


def span_seconds(start, end):
    """Seconds from `start` to `end` ('HH:MM'); an end before the start is on the next day. None if invalid."""
    s, e = clock_to_seconds(start), clock_to_seconds(end)
    if s is None or e is None:
        return None
    if e < s:
        e += SECONDS_PER_DAY
    return e - s


def _time_net_seconds(entry):
    """Net seconds of an entry from its start, end and break; None when they are missing or invalid."""
    span = span_seconds(entry.get('startTime'), entry.get('endTime'))
    pause = _exact(entry.get('pauseMinutes', 0))
    if span is None or pause is None or pause < 0:
        return None
    return span - _round_half_away(pause * SECONDS_PER_MINUTE)


def entry_net_seconds(entry, allow_str=False):
    """Net seconds of one daily-record entry.

    The stored hours are the authority; when they agree with start, end and break within 18 s (older entries were
    stored rounded to 2 decimals), the exact time of start, end and break is used.
    """
    if not isinstance(entry, dict):
        return 0
    stored = hours_to_seconds(entry.get('totalStundenHeute'), allow_str=allow_str)
    exact = _time_net_seconds(entry)
    if exact is not None and abs(exact - stored) <= TOLERANCE:
        return exact
    return stored


def entry_remote_seconds(entry, allow_str=False):
    """Remote seconds of one entry; remote hours equal to the net hours (within 18 s) are the exact net time."""
    if not isinstance(entry, dict):
        return 0
    remote = hours_to_seconds(entry.get('remoteStundenHeute'), allow_str=allow_str)
    stored_net = hours_to_seconds(entry.get('totalStundenHeute'), allow_str=allow_str)
    if remote and abs(remote - stored_net) <= TOLERANCE:
        return entry_net_seconds(entry, allow_str)
    return remote


def clock(seconds):
    """'HH:MM' of seconds since midnight (seconds are cut off)."""
    minutes = int(seconds) // SECONDS_PER_MINUTE
    return f'{minutes // 60:02d}:{minutes % 60:02d}'
