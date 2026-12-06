"""Exact durations: every sum and balance is computed in whole seconds, hours only appear at the output.

Times are entered as 'HH:MM' or 'HH:MM:SS' and the statements give hours with 2 decimals, so every duration of the
app is a whole number of seconds (a minute is 60 s, 0.01 h is 36 s). Hours as floats are not exact (7:50 = 7.8333... h), and
rounding them to 2 decimals before adding up loses up to 18 s per value, which adds up over days and months.
So the services convert to seconds (int), add and subtract exactly, and round only the numbers they hand out
(`hours()`, half away from zero, decided on the exact value).

The saved state keeps its format: entries still carry their hours as floats (`totalStundenHeute`,
`remoteStundenHeute`). A float of seconds / 3600 converts back to exactly the same seconds, and for older entries
whose hours were stored rounded the exact time follows from the entry's start, end and break (see
`entry_net_seconds`).
"""
import math
import re
from fractions import Fraction
from decimal import Decimal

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


round_half_away = _round_half_away


def _decimal_exact(value):
    """Decimal-faithful exact Fraction for statement/display floats ('1.005' -> 1005/1000, not binary float noise)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (Fraction, int)):
        return Fraction(value)
    if isinstance(value, float) and math.isfinite(value):
        return Fraction(str(value))
    return None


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
    exact = _decimal_exact(value)
    return default if exact is None else _round_half_away(exact * 100) * CENTI_HOUR


def statement_round2(value):
    """Round a finite decimal hour value once to 2 decimals, half away from zero (matches Android round2Decimal)."""
    exact = _decimal_exact(value)
    return None if exact is None else _round_half_away(exact * 100) / 100.0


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


def _two_digits(text):
    """int of exactly two ASCII digits, None otherwise."""
    return int(text) if len(text) == 2 and text.isascii() and text.isdigit() else None


def clock_to_seconds(value):
    """Seconds since midnight of a strict 'HH:MM' or 'HH:MM:SS' (ASCII digits, 00-23 / 00-59 / 00-59);
    None when it is not one ('24:00', '8:00', '12:00:' and non-ASCII digits are not)."""
    if not isinstance(value, str) or len(value) not in (5, 8):
        return None
    parts = value.split(':')
    if len(parts) != len(value) // 3 + 1:
        return None
    numbers = [_two_digits(p) for p in parts]
    if None in numbers or numbers[0] > 23 or any(n > 59 for n in numbers[1:]):
        return None
    hh, mm, ss = (numbers + [0])[:3]
    return hh * SECONDS_PER_HOUR + mm * SECONDS_PER_MINUTE + ss


def clock_text(seconds):
    """The stored form of a time of day: 'HH:MM' without seconds (as before), 'HH:MM:SS' with them."""
    seconds = int(seconds) % SECONDS_PER_DAY
    hh, rest = divmod(seconds, SECONDS_PER_HOUR)
    mm, ss = divmod(rest, SECONDS_PER_MINUTE)
    return f'{hh:02d}:{mm:02d}' + (f':{ss:02d}' if ss else '')


def canonical_clock(value):
    """A valid time of day in its stored form ('08:05:00' -> '08:05', '08:06:17' unchanged); None if invalid."""
    seconds = clock_to_seconds(value)
    return None if seconds is None else clock_text(seconds)


def _finite_float(value):
    try:
        number = float(value)
    except OverflowError:
        raise ValueError('number too large')
    if not math.isfinite(number):
        raise ValueError('not finite')
    return number


_DECIMAL = re.compile(r'[0-9]*[.,]?[0-9]+')


def _number_text(text):
    """float of a decimal number typed by hand ('45', '45.5', '45,5', ASCII only); None for anything else."""
    text = text.strip()
    # the rule of the form (static/js/app.js) and of Android: digits with at most one '.' or ',' ('45', '45,5', '.5');
    # float() alone would also read '1e1', '1_0', '+5', 'inf' or other digits ('٤٥')
    if not _DECIMAL.fullmatch(text):
        return None
    text = text.replace(',', '.')
    try:
        number = float(text)
    except (ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _duration_parts(text, lead_digits):
    """The numbers of a duration 'A:BB' or 'A:BB:CC' (ASCII digits, BB/CC 00-59) as a list, None otherwise.
    `lead_digits`: the most digits of A for 2 and for 3 parts, e.g. {2: 3, 3: 2}."""
    text = text.strip()
    parts = text.split(':')
    if len(parts) not in lead_digits or not all(p.isascii() and p.isdigit() for p in parts):
        return None
    if not 1 <= len(parts[0]) <= lead_digits[len(parts)] or any(len(p) != 2 or int(p) > 59 for p in parts[1:]):
        return None
    return [int(p) for p in parts]


def parse_break_minutes(value):
    """Break in minutes from the form: a number of minutes ('45', '45,5', 45.5) or 'MM:SS' ('45:30') or 'H:MM:SS'
    ('1:00:30'). Returns minutes as float (seconds / 60, the stored `pauseMinutes`); ValueError otherwise."""
    if isinstance(value, bool) or value is None:
        raise ValueError(f'invalid break: {value!r}')
    if isinstance(value, (int, float)):
        return _finite_float(value)
    if not isinstance(value, str):
        raise ValueError(f'invalid break: {value!r}')
    if ':' in value:
        parts = _duration_parts(value, {2: 3, 3: 2})          # 'MMM:SS' (90:00), 'HH:MM:SS'
        if parts is None:
            raise ValueError(f'invalid break: {value!r}')
        if len(parts) == 2:
            seconds = parts[0] * SECONDS_PER_MINUTE + parts[1]
        else:
            seconds = parts[0] * SECONDS_PER_HOUR + parts[1] * SECONDS_PER_MINUTE + parts[2]
        return float(Fraction(seconds, SECONDS_PER_MINUTE))
    number = _number_text(value)
    if number is None:
        raise ValueError(f'invalid break: {value!r}')
    return number


def break_csv_text(value):
    """The break for the CSV export: whole minutes as before ('30'), with seconds as 'M:SS' ('30:20'); a value that
    is no whole number of seconds (typed earlier as '45,123') stays as stored. Same as Android's pauseFieldText."""
    try:
        minutes = float(value)
    except (TypeError, ValueError):
        return '' if value is None else str(value)
    if not math.isfinite(minutes):
        return str(value)
    exact = minutes * SECONDS_PER_MINUTE
    if abs(exact - round(exact)) > 1e-6:
        text = format(Decimal(repr(minutes)), 'f')
        return text[:-2] if text.endswith('.0') else text
    seconds = int(round(exact))
    sign, seconds = ('-', -seconds) if seconds < 0 else ('', seconds)
    if seconds % SECONDS_PER_MINUTE == 0:
        return f'{sign}{seconds // SECONDS_PER_MINUTE}'
    return f'{sign}{seconds // SECONDS_PER_MINUTE}:{seconds % SECONDS_PER_MINUTE:02d}'


def parse_hours_input(value):
    """Hours from the form: decimal hours ('4,25', '4.25', 4.25) or 'H:MM' / 'H:MM:SS' ('4:15:18').
    Returns hours as float, not rounded (seconds / 3600, so no second is lost); ValueError otherwise."""
    if isinstance(value, bool) or value is None:
        raise ValueError(f'invalid hours: {value!r}')
    if isinstance(value, (int, float)):
        return _finite_float(value)
    if not isinstance(value, str):
        raise ValueError(f'invalid hours: {value!r}')
    if ':' in value:
        parts = _duration_parts(value, {2: 2, 3: 2})          # 'HH:MM', 'HH:MM:SS'
        if parts is None:
            raise ValueError(f'invalid hours: {value!r}')
        seconds = parts[0] * SECONDS_PER_HOUR + parts[1] * SECONDS_PER_MINUTE + (parts[2] if len(parts) == 3 else 0)
        return hours_exact(seconds)
    number = _number_text(value)
    if number is None:
        raise ValueError(f'invalid hours: {value!r}')
    return number


def duration_text(seconds):
    """'h:mm:ss' of a duration in whole seconds (negative with '-')."""
    sign = '-' if seconds < 0 else ''
    seconds = abs(int(seconds))
    return f'{sign}{seconds // SECONDS_PER_HOUR}:{seconds % SECONDS_PER_HOUR // 60:02d}:{seconds % 60:02d}'


def span_seconds(start, end):
    """Seconds from `start` to `end` ('HH:MM' or 'HH:MM:SS'); an end before the start is on the next day. None if invalid."""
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
