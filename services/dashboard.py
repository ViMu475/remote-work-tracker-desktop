"""Data for the overview page (dashboard): calendar of the viewed month, hours per week, remote quota and the
flextime trend up to today.

Everything here is derived from the state and changes nothing; StateService stores the result as
`state['dashboard']` next to `state['flex_monitor']`. The page draws the charts itself (inline SVG) from these
numbers, so they can be tested here without a browser.

    calendar     one item per day of the viewed month:
                 {date, day, weekday (0 = Monday), target, kind, level, today, future}
                 kind: remote | office | mixed (entries), flex_day | leave (marked as free), free (weekend or
                 holiday without entry), none (working day without entry, up to today), future (later working day)
                 level: red | yellow | None, the open (not checked) findings of the statement check
    weeks        hours per ISO week of the viewed month: {week, remote, office, total}
    quota        remote hours against the target of the month and the user's quota (not a fixed 40 %):
                 {used_pct, quota, remote, max_remote, room, status: ok|warn|err}
    hours        {actual, target_month, target_to_date} of the viewed month
    flex_trend   points {date, value} of the flextime balance: month ends before the statement, the balance as of
                 the statement's key date, after every day entered since then, and today
    open_days    number of days with open findings (all months), for the badge of "Offene Punkte"
"""
import calendar as _calendar
from datetime import date, timedelta

from config import Config
from services import flex_service, statement_check
from services.flex_analysis import target_hours

REMOTE_WARN_HOURS = 10.0        # less remote room than this: yellow (same rule as the progress bar of the page)
TREND_MONTHS = 4                # month-end points shown before the statement
EPS = 0.005


def _iso(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def _num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def view_month(state):
    """(year, month number) of the month the page shows."""
    name = state.get('view_month') or state.get('aktueller_monat')
    year = state.get('view_year') or state.get('aktuelles_jahr')
    month = Config.MONATS_NUMMERN.get(name)
    try:
        year = int(year)
    except (TypeError, ValueError):
        year = None
    if not month or not year:
        today = date.today()
        return today.year, today.month
    return year, month


def records_by_day(state):
    """{date: [entries]} of all days that have entries."""
    out = {}
    raw = state.get('daily_records')
    for key, value in (raw.items() if isinstance(raw, dict) else []):
        day = _iso(key)
        items = value if isinstance(value, list) else [value]
        items = [e for e in items if isinstance(e, dict)]
        if day and items:
            out[day] = items
    return out


def entry_location(entry):
    """remote | office | mixed; older entries carry no location, so it follows from their hours (as in the page)."""
    loc = entry.get('location')
    if loc in ('remote', 'office', 'mixed'):
        return loc
    remote, total = _num(entry.get('remoteStundenHeute')), _num(entry.get('totalStundenHeute'))
    if remote <= EPS:
        return 'office' if total > EPS else 'remote'
    return 'remote' if abs(remote - total) <= EPS else 'mixed'


def day_location(entries):
    kinds = {entry_location(e) for e in entries}
    return kinds.pop() if len(kinds) == 1 else 'mixed'


def _free_days(state):
    raw = state.get('flex_free_days')
    out = {}
    for key, kind in (raw.items() if isinstance(raw, dict) else []):
        day = _iso(key)
        if day and kind in ('flex_day', 'leave'):
            out[day] = kind
    return out


def _open_levels(state):
    """{date: 'red'|'yellow'} of the open findings (red wins)."""
    levels = {}
    for f in statement_check.open_findings(state):
        day = _iso(f.get('date'))
        if not day:
            continue
        if f.get('level') == 'red' or levels.get(day) != 'red':
            levels[day] = 'red' if f.get('level') == 'red' else 'yellow'
    return levels


def month_calendar(state, year, month, today=None):
    today = today or date.today()
    per_day = _num(state.get('soll_stunden_pro_tag')) or 8.0
    by_day, free, levels = records_by_day(state), _free_days(state), _open_levels(state)
    days = []
    for n in range(1, _calendar.monthrange(year, month)[1] + 1):
        day = date(year, month, n)
        target = target_hours(day, per_day)
        if day in by_day:
            kind = day_location(by_day[day])
        elif day in free:
            kind = free[day]
        elif target <= 0:
            kind = 'free'
        elif day > today:
            kind = 'future'
        else:
            kind = 'none'
        days.append({'date': day.isoformat(), 'day': n, 'weekday': day.weekday(), 'target': round(target, 2),
                     'kind': kind, 'level': levels.get(day), 'today': day == today, 'future': day > today})
    return days


def month_weeks(state, year, month):
    """Remote and office hours per ISO week of the month (weeks without entries are kept, with 0)."""
    by_day = records_by_day(state)
    weeks, order = {}, []
    for n in range(1, _calendar.monthrange(year, month)[1] + 1):
        day = date(year, month, n)
        week = day.isocalendar()[1]
        if week not in weeks:
            weeks[week] = {'week': week, 'remote': 0.0, 'office': 0.0, 'total': 0.0}
            order.append(week)
        for e in by_day.get(day, []):
            total, remote = _num(e.get('totalStundenHeute')), _num(e.get('remoteStundenHeute'))
            weeks[week]['remote'] += remote
            weeks[week]['office'] += max(0.0, total - remote)
            weeks[week]['total'] += total
    return [{k: (round(v, 2) if isinstance(v, float) else v) for k, v in weeks[w].items()} for w in order]


def quota(month_data, quote):
    """The remote quota of the viewed month against the user's own quota."""
    data = month_data if isinstance(month_data, dict) else {}
    target = _num(data.get('soll_stunden_gesamt'))
    remote = _num(data.get('ist_remote_stunden_laufend'))
    quote = _num(data.get('individuelle_quote', quote)) or _num(quote)
    max_remote = _num(data.get('max_remote_stunden')) or target * quote / 100.0
    room = max_remote - remote
    status = 'err' if room < -EPS else ('warn' if room < REMOTE_WARN_HOURS else 'ok')
    return {'used_pct': round(remote / target * 100.0, 2) if target > 0 else 0.0, 'quota': round(quote, 2),
            'remote': round(remote, 2), 'max_remote': round(max_remote, 2), 'room': round(room, 2), 'status': status}


def month_hours(state, year, month, today=None):
    today = today or date.today()
    per_day = _num(state.get('soll_stunden_pro_tag')) or 8.0
    last = date(year, month, _calendar.monthrange(year, month)[1])
    first = date(year, month, 1)
    target_month = sum(target_hours(first + timedelta(days=i), per_day) for i in range((last - first).days + 1))
    until = min(last, today)
    target_to_date = sum(target_hours(first + timedelta(days=i), per_day) for i in range((until - first).days + 1)) \
        if until >= first else 0.0
    actual = sum(_num(e.get('totalStundenHeute'))
                 for day, items in records_by_day(state).items() if (day.year, day.month) == (year, month)
                 for e in items)
    return {'actual': round(actual, 2), 'target_month': round(target_month, 2), 'target_to_date': round(target_to_date, 2)}


def _month_end(year, month):
    return date(year, month, _calendar.monthrange(year, month)[1])


def flex_trend(state, monitor=None):
    """Points of the flextime balance up to today (see the module text); [] without any balance."""
    series = [e for e in flex_service.series(state) if isinstance(e.get('gesamt'), (int, float))]
    monitor = monitor if isinstance(monitor, dict) and monitor.get('available') else None
    if not monitor:
        return [{'date': _month_end(e['jahr'], e['monat']).isoformat(), 'value': round(e['gesamt'], 2)}
                for e in series[-(TREND_MONTHS + 2):]]
    counted_until = _iso(monitor.get('counted_until'))
    stmt = monitor.get('statement') or {}
    points = [{'date': _month_end(e['jahr'], e['monat']).isoformat(), 'value': round(e['gesamt'], 2)}
              for e in series if counted_until and _month_end(e['jahr'], e['monat']) < counted_until
              and (e['jahr'], e['monat']) != (stmt.get('year'), stmt.get('month'))][-TREND_MONTHS:]
    current = _num(monitor.get('current'))
    after = sorted((c for c in monitor.get('changes') or [] if c.get('kind') == 'after'), key=lambda c: c['datum'])
    value = current - sum(_num(c.get('delta')) for c in after) - _num(monitor.get('flex_days_taken'))
    if counted_until:
        points.append({'date': counted_until.isoformat(), 'value': round(value, 2)})
    for c in after:
        value += _num(c.get('delta'))
        points.append({'date': c['datum'], 'value': round(value, 2)})
    today = monitor.get('today') or date.today().isoformat()
    if not points or points[-1]['date'] < today:
        points.append({'date': today, 'value': round(current, 2)})
    else:
        points[-1]['value'] = round(current, 2)
    return points


def open_days(state):
    return len({f.get('date') for f in statement_check.open_findings(state)})


def compute(state, today=None):
    """Everything the overview page draws, for the viewed month."""
    monitor = state.get('flex_monitor')
    if today is None and isinstance(monitor, dict) and monitor.get('today'):
        today = _iso(monitor['today'])
    today = today or date.today()
    year, month = view_month(state)
    return {
        'today': today.isoformat(),
        'year': year,
        'month': month,
        'calendar': month_calendar(state, year, month, today),
        'weeks': month_weeks(state, year, month),
        'quota': quota(state.get('current_month_data'), state.get('individuelle_quote_prozent')),
        'hours': month_hours(state, year, month, today),
        'flex_trend': flex_trend(state, monitor),
        'open_days': open_days(state),
    }
