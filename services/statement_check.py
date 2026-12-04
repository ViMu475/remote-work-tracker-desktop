"""Statement check: is everything in the time statement complete?

`check()` looks at what the parser read from one statement (`day_info`, `sessions`, `messages`, see
`PDFService._parse_sap_timestatement`) and returns findings per day:

    {"date": ISO, "level": "red"|"yellow", "code": CODE, "text_de": str, "text_en": str}

A working day is a day whose planned hours (column "Plnd") are above 0. Rules:

    R1 INCOMPLETE_BOOKING red     a booking with only a clock-in or only a clock-out
    R2 SYSTEM_MESSAGE     red     "Clock-out cannot be delimited" (any day), "Employee not at work" (working day
                                  without absence); the text is the message
    R3 NO_BOOKING         red     working day without booking, incomplete booking or absence
    R4 ONLY_MORNING       red     working day with bookings and no absence, all bookings end by 13:00
       ONLY_AFTERNOON     red     ... all bookings start at 12:00 or later
    R5 AUTO_DELIMITED     yellow  "Pair automatically delimited"
    R6 LONG_GAP           yellow  a break of more than 90 minutes between two bookings of a day
    R7 UNREAD_LINE        red     a booking line the parser could not read
    R8 HOURS_MISMATCH     yellow  the bookings add up to other hours than the Hrs column (> 0.1 h)

One finding per (date, code), sorted by date, red before yellow. The thresholds can be changed with
`settings` ({"morning_end": "13:00", "afternoon_start": "12:00", "max_gap_minutes": 90, "hours_tolerance": 0.1}).

The findings of a month are kept in `state['statement_checks']['YYYY-MM']`
({"key_date", "findings", "acknowledged": ["date|code", ...]}) and computed again on every import of that
month. A finding the user marked as checked stays checked while the same date|code is found again.
Red days only warn: the import is never blocked.
"""
import re
from datetime import date as _date, datetime

RED, YELLOW = 'red', 'yellow'
CODES = ('INCOMPLETE_BOOKING', 'SYSTEM_MESSAGE', 'NO_BOOKING', 'ONLY_MORNING', 'ONLY_AFTERNOON',
         'UNREAD_LINE', 'AUTO_DELIMITED', 'LONG_GAP', 'HOURS_MISMATCH')
LEVELS = {'INCOMPLETE_BOOKING': RED, 'SYSTEM_MESSAGE': RED, 'NO_BOOKING': RED, 'ONLY_MORNING': RED,
          'ONLY_AFTERNOON': RED, 'AUTO_DELIMITED': YELLOW, 'LONG_GAP': YELLOW, 'UNREAD_LINE': RED,
          'HOURS_MISMATCH': YELLOW}
# a corrected entry on that day settles these (editing or adding an entry acknowledges them)
AUTO_ACK_CODES = ('INCOMPLETE_BOOKING', 'NO_BOOKING', 'ONLY_MORNING', 'ONLY_AFTERNOON')

DEFAULTS = {'morning_end': '13:00', 'afternoon_start': '12:00', 'max_gap_minutes': 90, 'hours_tolerance': 0.1}

TEXTS = {
    'CLOCK_OUT_MISSING': ('Gehen fehlt', 'Clock-out missing'),
    'CLOCK_IN_MISSING': ('Kommen fehlt', 'Clock-in missing'),
    'NO_BOOKING': ('keine Arbeitszeit gebucht', 'no working time booked'),
    'ONLY_MORNING': ('nur Vormittag gebucht', 'only morning booked'),
    'ONLY_AFTERNOON': ('nur Nachmittag gebucht', 'only afternoon booked'),
    'AUTO_DELIMITED': ('vom System automatisch geschlossen – Zeiten prüfen',
                       'closed automatically by the system – check times'),
    'LONG_GAP': ('Unterbrechung von {hours} h – prüfen', 'break of {hours} h – check'),
    'UNREAD_LINE': ('Buchungszeile nicht lesbar', 'Booking line not readable'),
    'HOURS_MISMATCH': ('Stunden weichen vom Nachweis ab', 'Hours differ from the statement'),
}

# messages of the time system (English and German statements), matched case-insensitively
# The same patterns as the Android app (StatementCheck.kt), case-insensitive, any whitespace between the words.
CLOCK_OUT_NOT_DELIMITED = re.compile(
    r'clock-?out\s+cannot\s+be\s+delimited|gehen\s+(?:kann\s+)?nicht\s+abgegrenzt|gehen\s+nicht\s+abgrenzbar',
    re.IGNORECASE)
NOT_AT_WORK = re.compile(r'employee\s+not\s+at\s+work|mitarbeiter(?:in)?\s+nicht\s+anwesend', re.IGNORECASE)
AUTO_DELIMITED = re.compile(r'pair\s+automatically\s+delimited|paar\s+automatisch\s+abgegrenzt', re.IGNORECASE)

MAX_DAYS = 62
MAX_MESSAGES = 200
MAX_TEXT = 200


def _iso(value):
    if not isinstance(value, str) or len(value) != 10:
        return None
    try:
        return datetime.strptime(value, '%Y-%m-%d').date().isoformat()
    except ValueError:
        return None


def _minutes(hhmm):
    """Minutes since midnight of "HH:MM", or None."""
    if not isinstance(hhmm, str):
        return None
    m = re.fullmatch(r'(\d{1,2}):(\d{2})', hhmm.strip())
    if not m or int(m.group(1)) > 24 or int(m.group(2)) > 59:
        return None
    return int(m.group(1)) * 60 + int(m.group(2))


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or abs(value) > 1000:
        return None
    return float(value)


def _settings(settings):
    out = dict(DEFAULTS)
    if isinstance(settings, dict):
        for key in ('morning_end', 'afternoon_start'):
            if _minutes(settings.get(key)) is not None:
                out[key] = settings[key]
        for key in ('max_gap_minutes', 'hours_tolerance'):
            value = _number(settings.get(key))
            if value is not None and value >= 0:
                out[key] = value
    return out


def _de_number(value):
    return f'{value:.2f}'.replace('.', ',')


def clean_day_info(raw):
    """day_info from the parser or from the browser, validated: {ISO date: day}."""
    days = {}
    items = raw.values() if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
    for item in list(items)[:MAX_DAYS]:
        if not isinstance(item, dict):
            continue
        day = _iso(item.get('date'))
        if day is None:
            continue
        incomplete = []
        for b in item.get('incomplete') or []:
            if isinstance(b, dict) and b.get('missing') in ('start', 'end'):
                incomplete.append({'missing': b['missing'],
                                   'start': b.get('start') if _minutes(b.get('start')) is not None else None,
                                   'end': b.get('end') if _minutes(b.get('end')) is not None else None})
        absences = [a[:MAX_TEXT] for a in (item.get('absences') or []) if isinstance(a, str) and a.strip()]
        unread = item.get('unread_lines')
        days[day] = {'date': day, 'planned': _number(item.get('planned')), 'credited': _number(item.get('credited')),
                     'hours': _number(item.get('hours')), 'absences': absences[:10], 'incomplete': incomplete[:20],
                     'unread_lines': unread if isinstance(unread, int) and not isinstance(unread, bool) and unread > 0 else 0}
    return days


def clean_messages(raw):
    out = []
    for item in (raw if isinstance(raw, list) else [])[:MAX_MESSAGES]:
        if isinstance(item, dict) and _iso(item.get('date')) and isinstance(item.get('text'), str) and item['text'].strip():
            out.append({'date': _iso(item['date']), 'text': item['text'].strip()[:MAX_TEXT]})
    return out


def _sessions_by_day(sessions):
    days = {}
    for s in sessions if isinstance(sessions, list) else []:
        if not isinstance(s, dict):
            continue
        day, start, end = _iso(s.get('date')), _minutes(s.get('start_time')), _minutes(s.get('end_time'))
        if day is None or start is None or end is None:
            continue
        days.setdefault(day, []).append((start, end))
    return {d: sorted(v) for d, v in days.items()}


def _matches(text, pattern):
    return isinstance(text, str) and pattern.search(text) is not None


def check(day_info, sessions, messages, settings=None):
    """Findings for one statement (see the module docstring)."""
    cfg = _settings(settings)
    days = clean_day_info(day_info)
    by_day = _sessions_by_day(sessions)
    msgs = clean_messages(messages)
    morning_end, afternoon_start = _minutes(cfg['morning_end']), _minutes(cfg['afternoon_start'])
    found = {}

    def add(day, code, text_de, text_en):
        if (day, code) in found:                       # one finding per (date, code): texts are joined
            f = found[(day, code)]
            if text_de not in f['text_de'].split('; '):
                f['text_de'] += '; ' + text_de
                f['text_en'] += '; ' + text_en
            return
        found[(day, code)] = {'date': day, 'level': LEVELS[code], 'code': code, 'text_de': text_de, 'text_en': text_en}

    def is_workday(day):
        info = days.get(day)
        if info is not None:
            return (info['planned'] or 0) > 0
        # a day without a line in the statement (e.g. after the key date): Monday to Friday
        return _date.fromisoformat(day).weekday() < 5

    def has_absence(day):
        return bool(days.get(day, {}).get('absences'))

    for day, info in sorted(days.items()):
        sessions_today = by_day.get(day, [])
        # R1
        for b in info['incomplete']:
            key = 'CLOCK_OUT_MISSING' if b['missing'] == 'end' else 'CLOCK_IN_MISSING'
            add(day, 'INCOMPLETE_BOOKING', *TEXTS[key])
        # R7
        if info['unread_lines']:
            add(day, 'UNREAD_LINE', *TEXTS['UNREAD_LINE'])
        workday = (info['planned'] or 0) > 0
        absent = bool(info['absences'])
        # R3
        if workday and not sessions_today and not info['incomplete'] and not absent:
            add(day, 'NO_BOOKING', *TEXTS['NO_BOOKING'])
        # R4
        if workday and sessions_today and not absent:
            if all(end <= morning_end for _, end in sessions_today):
                add(day, 'ONLY_MORNING', *TEXTS['ONLY_MORNING'])
            elif all(start >= afternoon_start for start, _ in sessions_today):
                add(day, 'ONLY_AFTERNOON', *TEXTS['ONLY_AFTERNOON'])
        # R8
        if sessions_today and info['hours'] is not None and not info['incomplete'] and not info['unread_lines']:
            booked = sum(end - start for start, end in sessions_today) / 60.0
            if abs(booked - info['hours']) > cfg['hours_tolerance'] + 1e-9:
                add(day, 'HOURS_MISMATCH', *TEXTS['HOURS_MISMATCH'])

    # R6 (also for days without a line, e.g. sessions of a statement without day lines)
    for day, spans in sorted(by_day.items()):
        gaps = [b[0] - a[1] for a, b in zip(spans, spans[1:])]
        longest = max(gaps, default=0)
        if longest > cfg['max_gap_minutes']:
            hours = longest / 60.0
            add(day, 'LONG_GAP', TEXTS['LONG_GAP'][0].format(hours=_de_number(hours)),
                TEXTS['LONG_GAP'][1].format(hours=f'{hours:.2f}'))

    # R2, R5
    for m in msgs:
        day, text = m['date'], m['text']
        if _matches(text, CLOCK_OUT_NOT_DELIMITED):
            add(day, 'SYSTEM_MESSAGE', text, text)
        elif _matches(text, NOT_AT_WORK):
            if is_workday(day) and not has_absence(day):
                add(day, 'SYSTEM_MESSAGE', text, text)
        elif _matches(text, AUTO_DELIMITED):
            add(day, 'AUTO_DELIMITED', *TEXTS['AUTO_DELIMITED'])

    order = {c: i for i, c in enumerate(CODES)}
    return sorted(found.values(), key=lambda f: (f['date'], 0 if f['level'] == RED else 1, order[f['code']]))


def check_statement(analysis, settings=None):
    """Findings for a parsed statement (the result of `PDFService.analyze_pdf`); [] without day lines."""
    if not isinstance(analysis, dict) or not analysis.get('success'):
        return []
    if not analysis.get('day_info') and not analysis.get('messages'):
        return []
    return check(analysis.get('day_info'), analysis.get('sessions'), analysis.get('messages'), settings)


# ---- stored per month ---------------------------------------------------------------------------------

def finding_key(finding):
    return f"{finding['date']}|{finding['code']}"


def _clean_finding(f):
    if not isinstance(f, dict) or _iso(f.get('date')) is None or f.get('code') not in CODES:
        return None
    return {'date': _iso(f['date']), 'level': LEVELS[f['code']], 'code': f['code'],
            'text_de': str(f.get('text_de') or '')[:MAX_TEXT * 2], 'text_en': str(f.get('text_en') or '')[:MAX_TEXT * 2]}


def normalize_checks(raw):
    """state['statement_checks'] validated (older states and damaged backups: empty)."""
    out = {}
    if not isinstance(raw, dict):
        return out
    for key, month in raw.items():
        if not isinstance(key, str) or not re.fullmatch(r'\d{4}-\d{2}', key) or not isinstance(month, dict):
            continue
        findings = [f for f in (_clean_finding(x) for x in month.get('findings') or []) if f and f['date'][:7] == key]
        keys = {finding_key(f) for f in findings}
        acked = sorted({a for a in month.get('acknowledged') or [] if isinstance(a, str) and a in keys})
        out[key] = {'key_date': _iso(month.get('key_date')), 'findings': findings, 'acknowledged': acked}
    return out


def month_key(year, month):
    return f'{year}-{month:02d}'


def store(state, year, month, findings, key_date=None):
    """Keep the findings of a month (computed again on every import); acknowledgements stay while still found."""
    key = month_key(year, month)
    checks = normalize_checks(state.get('statement_checks'))
    findings = [f for f in (_clean_finding(x) for x in findings or []) if f and f['date'][:7] == key]
    keys = {finding_key(f) for f in findings}
    previous = checks.get(key, {}).get('acknowledged', [])
    checks[key] = {'key_date': _iso(key_date), 'findings': findings,
                   'acknowledged': sorted(a for a in previous if a in keys)}
    state['statement_checks'] = checks
    return checks[key]


def acknowledge(state, day, code, acknowledged=True):
    """Mark a finding as checked (or not). False when there is no such finding."""
    day = _iso(day)
    if day is None or code not in CODES:
        return False
    checks = normalize_checks(state.get('statement_checks'))
    month = checks.get(day[:7])
    key = f'{day}|{code}'
    if not month or key not in {finding_key(f) for f in month['findings']}:
        return False
    acked = set(month['acknowledged'])
    if acknowledged:
        acked.add(key)
    else:
        acked.discard(key)
    month['acknowledged'] = sorted(acked)
    state['statement_checks'] = checks
    return True


def auto_acknowledge(state, day):
    """An entry was added or edited on `day`: its red booking findings count as corrected."""
    day = _iso(day)
    if day is None or not isinstance(state.get('statement_checks'), dict):
        return []
    done = []
    for f in normalize_checks(state['statement_checks']).get(day[:7], {}).get('findings', []):
        if f['date'] == day and f['code'] in AUTO_ACK_CODES and acknowledge(state, day, f['code']):
            done.append(f['code'])
    return done


def open_findings(state, key=None):
    """Findings not acknowledged yet, of one month ('YYYY-MM') or of all months."""
    out = []
    for month_key_, month in sorted(normalize_checks(state.get('statement_checks')).items()):
        if key is not None and month_key_ != key:
            continue
        acked = set(month['acknowledged'])
        out += [f for f in month['findings'] if finding_key(f) not in acked]
    return out


def open_red_days(state):
    """Dates with a red finding that is not acknowledged yet."""
    return sorted({f['date'] for f in open_findings(state) if f['level'] == RED})
