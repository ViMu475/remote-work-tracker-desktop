from datetime import datetime
import calendar
import re
from fractions import Fraction

from config import Config
from services.timeexact import (
    SECONDS_PER_DAY, SECONDS_PER_HOUR, SECONDS_PER_MINUTE, clock_to_seconds, hours_exact, hours_to_seconds,
    minutes_to_seconds, round_half_away,
)

_HHMM = re.compile(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]')


def parse_hhmm(value) -> int:
    """Minutes since midnight of a strict 'HH:MM' (ASCII digits, 00:00-23:59); ValueError otherwise."""
    if not isinstance(value, str) or not _HHMM.fullmatch(value):
        raise ValueError(f'invalid time: {value!r}')
    return int(value[:2]) * 60 + int(value[3:])


def parse_clock(value) -> int:
    """Seconds since midnight of an entry time, strict 'HH:MM' or 'HH:MM:SS'; ValueError otherwise.
    (Statement sessions stay in whole minutes: see parse_hhmm.)"""
    seconds = clock_to_seconds(value) if isinstance(value, str) else None
    if seconds is None:
        raise ValueError(f'invalid time: {value!r}')
    return seconds

def get_quartal_for_month(monat_name: str, jahr: int) -> str:
    """Bestimmt das Quartal für einen gegebenen Monat und Jahr"""
    for quartal, monate in Config.QUARTALS_PLANUNG.items():
        quartal_jahr = int(quartal.split('/')[1])
        if jahr == quartal_jahr and monat_name in monate:
            return quartal
    # Fallback: berechne Quartal dynamisch
    monat_num = Config.MONATS_NUMMERN.get(monat_name, 1)
    q = ((monat_num - 1) // 3) + 1
    return f"Q{q}/{jahr}"

def get_current_month_from_system():
    """Bestimmt aktuellen Monat und Jahr aus Systemdatum"""
    now = datetime.now()
    month_names = list(Config.MONATS_NUMMERN.keys())
    current_month = month_names[now.month - 1]
    current_year = now.year
    return current_month, current_year

def check_time_overlap(datum: str, start_time: str, end_time: str, state: dict, exclude_id: str = None):
    """Prüft ob es Zeitüberlappungen am selben Tag gibt"""

    # in whole seconds: an end equal to the next start is allowed, one second more is an overlap
    try:
        new_start = parse_clock(start_time)
        new_end = parse_clock(end_time)
        if new_end < new_start:
            new_end += SECONDS_PER_DAY
    except:
        return "Ungültiges Zeitformat"

    day_entries = state.get('daily_records', {}).get(datum, [])
    if not isinstance(day_entries, list):
        day_entries = [day_entries] if isinstance(day_entries, dict) else []

    for entry in day_entries:
        if not isinstance(entry, dict):
            continue
        if exclude_id and entry.get('id') == exclude_id:
            continue

        try:
            existing_start = parse_clock(entry.get('startTime', ''))
            existing_end = parse_clock(entry.get('endTime', ''))
            if existing_end < existing_start:
                existing_end += SECONDS_PER_DAY

            if existing_start <= new_start < existing_end or existing_start < new_end <= existing_end or (
                    new_start <= existing_start and new_end >= existing_end) or (
                    existing_start <= new_start and existing_end >= new_end):
                lang = state.get('language', 'de')
                msg = f"Zeitüberlappung erkannt! {entry.get('startTime')}-{entry.get('endTime')} überschneidet sich." if lang == 'de' else f"Time overlap detected! {entry.get('startTime')}-{entry.get('endTime')} overlaps."
                return msg
        except:
            continue

    return None

def is_working_day_valid(datum_string: str, state: dict, allow_historical: bool = False):
    """
    Prüft, ob am Datum gearbeitet werden darf.

    Args:
        datum_string: Datum im Format YYYY-MM-DD
        state: Aktueller Zustand
        allow_historical: Wenn True, werden historische Daten (andere Jahre/Monate) erlaubt
    """
    try:
        date = datetime.strptime(datum_string, '%Y-%m-%d')
        if date.strftime('%Y-%m-%d') != datum_string:   # '2026-3-5', ' 2026-03-05', non-ASCII digits ...
            raise ValueError(datum_string)
    except (ValueError, TypeError):
        return "Ungültiges Datumsformat."

    tag = date.weekday()
    jahr = date.year
    monat = date.month

    month_names_de = list(Config.MONATS_NUMMERN.keys())
    datum_monat_name = month_names_de[monat - 1]

    # Skip year/month validation for historical imports (e.g., PDF import)
    if not allow_historical:
        current_quartal = state.get('current_quartal', 'Q1/2026')
        quartal_monate = Config.QUARTALS_PLANUNG.get(current_quartal, [])

        # Any month up to the current one is allowed, also in earlier years; future months are not.
        aktueller_monat_num = Config.MONATS_NUMMERN[state['aktueller_monat']]
        if (jahr, monat) > (state['aktuelles_jahr'], aktueller_monat_num):
            return (f"Einträge für zukünftige Monate ({datum_monat_name} {jahr}) sind nicht erlaubt. "
                    f"Aktueller Monat: {state['aktueller_monat']} {state['aktuelles_jahr']}")
    else:
        # For historical imports, only reject future dates
        now = datetime.now()
        if date > now:
            return f"Einträge für zukünftige Daten sind nicht erlaubt."

    if datum_string in Config.BAYERN_FEIERTAGE:
        return "Arbeitszeitprotokollierung an einem Feiertag ist nicht zulässig."

    if tag == 6:
        return "Arbeitszeitprotokollierung an Sonntagen ist nicht zulässig."

    if tag == 5:
        return "Arbeitszeitprotokollierung an Samstagen ist nur bei genehmigter Mehrarbeit erlaubt."

    return None

def calculate_net_hours(start_time: str, end_time: str, pause_minutes: float):
    """Berechnet Netto-Arbeitszeit (exakt in Sekunden; 'net'/'gross' sind Stunden ohne Rundung)"""

    start_sec = parse_clock(start_time)                               # 'HH:MM' or 'HH:MM:SS', ValueError otherwise
    end_sec = parse_clock(end_time)
    pause_exact = Fraction(pause_minutes) * SECONDS_PER_MINUTE         # break in seconds, exact

    if end_sec < start_sec:
        end_sec += SECONDS_PER_DAY

    gross_seconds = end_sec - start_sec
    pause_seconds = minutes_to_seconds(pause_minutes)
    net_seconds = gross_seconds - pause_seconds
    pause_hours = pause_seconds / SECONDS_PER_HOUR

    statutory_pause = 0
    statutory_pause_seconds = 0
    if gross_seconds >= 9 * SECONDS_PER_HOUR:
        statutory_pause = 0.75
        statutory_pause_seconds = 45 * SECONDS_PER_MINUTE
    elif gross_seconds >= 6 * SECONDS_PER_HOUR:
        statutory_pause = 0.5
        statutory_pause_seconds = 30 * SECONDS_PER_MINUTE

    pause_warning_de = None
    pause_warning_en = None
    if statutory_pause_seconds > pause_seconds:
        de = lambda hours: f'{hours:.2f}'.replace('.', ',')          # German decimal comma
        # a break with seconds (29:59) would show as 0,50h next to the minimum of 0,50h: shown as 0:29:59h then
        pause_seconds = minutes_to_seconds(pause_minutes)
        exact = (f'{pause_seconds // SECONDS_PER_HOUR}:{pause_seconds % SECONDS_PER_HOUR // 60:02d}:{pause_seconds % 60:02d}'
                 if pause_seconds % 60 else None)
        pause_warning_de = f"WARNUNG (ArbZG): Pause ({exact or de(pause_hours)}h) < gesetzl. Minimum ({de(statutory_pause)}h)!"
        pause_warning_en = f"WARNING (Working Hours Act): Break ({exact or f'{pause_hours:.2f}'}h) < legal minimum ({statutory_pause:.2f}h)!"

    return {
        'gross': hours_exact(gross_seconds),
        'net': hours_exact(net_seconds),
        'gross_seconds': gross_seconds,
        'net_seconds': net_seconds,
        'pause_warning_de': pause_warning_de,
        'pause_warning_en': pause_warning_en,
        'pause_warning': pause_warning_de
    }

def statement_break_minutes(work_minutes: int, gap_minutes: int = 0, longest_block_minutes: int = 0) -> int:
    """Minutes the time system deducts from the booked time of ONE day (derived from real statements).

    Required break: none up to 6 h; above 6 h 30 min, but never below 6 h net; above 9 h 45 min, but
    never below 9 h net. Gaps between the day's bookings already count as break, with one exception:
    a single booking longer than 6 h (`longest_block_minutes`) is worked without a break, so the day
    still loses at least 30 min (or the whole required break if that is less) however long the gap is.
    """
    if work_minutes <= 360:
        required = 0
    elif work_minutes <= 390:
        required = work_minutes - 360
    elif work_minutes <= 570:
        required = 30
    else:
        required = min(45, work_minutes - 540)
    floor = min(required, 30) if longest_block_minutes > 360 else 0
    return max(floor, required - max(0, gap_minutes))


def assign_statement_breaks(sessions):
    """Break minutes per session for the sessions of one day, in the order given.

    `sessions` is a list of (start 'HH:MM', end 'HH:MM'). The deduction of the day goes to the longest session
    (the first one on ties); a session never carries more than its own length, the rest moves on to the next
    longest one (same order as TrackerCalculations.assignStatementBreaks of the Android app).
    """
    to_min = parse_hhmm

    spans = []
    for start, end in sessions:
        s, e = to_min(start), to_min(end)
        spans.append((s, e + 1440 if e < s else e))
    if not spans:
        return []
    ordered = sorted(spans)
    work = sum(e - s for s, e in ordered)
    gaps = 0
    max_end = ordered[0][1]
    for s, e in ordered[1:]:
        if s > max_end:
            gaps += s - max_end
        if e > max_end:
            max_end = e
    longest_block = max(e - s for s, e in spans)
    deduction = statement_break_minutes(work, gaps, longest_block)
    lengths = [e - s for s, e in spans]
    result = [0.0] * len(spans)
    remaining = deduction
    for i in sorted(range(len(spans)), key=lambda i: (-lengths[i], i)):
        if remaining <= 0:
            break
        part = min(remaining, lengths[i])
        result[i] = float(part)
        remaining -= part
    return result


# Company-specific special days (no public holidays, but the time statement credits them):
# (month, day) -> share of the daily target hours that is still due. 24 Dec is off, 31 Dec is a half day.
SPECIAL_DAY_FACTOR = {(12, 24): 0.0, (12, 31): 0.5}


def soll_sekunden_monat(jahr: int, monat: int, soll_stunden_pro_tag: float) -> int:
    """Soll-Arbeitszeit eines Monats in Sekunden (exakt)."""
    per_day = hours_to_seconds(soll_stunden_pro_tag)
    seconds = 0
    letzter_tag = calendar.monthrange(jahr, monat)[1]

    for tag in range(1, letzter_tag + 1):
        datum_string = f"{jahr}-{monat:02d}-{tag:02d}"
        date = datetime.strptime(datum_string, '%Y-%m-%d')
        wochentag = date.weekday()

        if 0 <= wochentag <= 4 and datum_string not in Config.BAYERN_FEIERTAGE:
            seconds += round_half_away(per_day * Fraction(SPECIAL_DAY_FACTOR.get((monat, tag), 1.0)))

    return seconds


def berechne_soll_stunden_monat(jahr: int, monat: int, soll_stunden_pro_tag: float) -> float:
    """Berechnet Soll-Arbeitsstunden für einen Monat (Wochenenden, Feiertage und Sondertage berücksichtigt)"""
    return hours_exact(soll_sekunden_monat(jahr, monat, soll_stunden_pro_tag))
