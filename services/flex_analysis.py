"""Detailed analysis of one month and proposals to reduce (or build up) flextime.

The month analysis is computed from the daily records of the app: net hours per day against the target hours,
a running balance, weeks, working days without an entry (holiday, leave, flextime day ...) and the usual
signs of overtime (days above 10 hours, work before 06:00 or after 20:00, work on a non-working day).
It is shown next to the numbers of the statement (balance at the start / end of the month, change in the month),
because the statement also counts absences that are not in the daily records.

The proposals follow the limits in services/flex_service.py: at the end of a month the balance must not be above
40 hours (red; the supervisor has to be informed), from 35 hours on it is yellow, hours above
60 are cut off at the end of the month. They only suggest, nothing is changed.
"""
import calendar
import math
from fractions import Fraction
from datetime import date, timedelta

from config import Config
from services import flex_service
from services.calculation import SPECIAL_DAY_FACTOR
from services.timeexact import (
    SECONDS_PER_HOUR, at_statement_resolution, clock_text, clock_to_seconds, entry_net_seconds, entry_remote_seconds, exceeds, falls_below, hours, hours_to_seconds, ratio, rounded,
    statement_hours_to_seconds,
)

LONG_DAY_HOURS = 10.0
EARLIEST_START = 6 * 60          # work before 06:00 does not count
LATEST_END = 20 * 60             # work after 20:00 does not count
TARGET_BUFFER = 30.0             # comfortable level below the limit, the goal of the proposals
MIN_HORIZON_WORKDAYS = 5         # fewer working days left in the month: plan until the end of the next month
TREND_MONTHS = 3
MIN_TREND_PER_MONTH = 0.5
MAX_TREND_WARNING_MONTHS = 6
DAILY_SURPLUS_FROM = 0.3
PRIORITIES = {'high': 0, 'medium': 1, 'info': 2}


def _number(value, default=0.0):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value == value else default


def _minutes(clock):
    """Minutes since midnight of a time; with seconds ('08:06:17') an exact Fraction, else an int; None if invalid."""
    seconds = clock_to_seconds(clock)
    if seconds is not None:
        return seconds // 60 if seconds % 60 == 0 else Fraction(seconds, 60)
    try:
        hours, minutes = str(clock).split(':')
        return int(hours) * 60 + int(minutes)
    except (ValueError, TypeError):
        return None


def _clock(minutes):
    return f'{int(minutes) // 60:02d}:{int(minutes) % 60:02d}'


def _clock_exact(minutes):
    """A time of day of (possibly fractional) minutes, with seconds only when there are any ('08:06:17')."""
    if Fraction(minutes).denominator == 1:
        return _clock(minutes)                     # whole minutes: as before
    return clock_text(math.floor(Fraction(minutes) * 60))


def target_hours(day, per_day):
    """Target hours of a calendar day: 0 on weekends and holidays, the special days of December are shortened."""
    if day.weekday() >= 5 or day.isoformat() in Config.BAYERN_FEIERTAGE:
        return 0.0
    return per_day * SPECIAL_DAY_FACTOR.get((day.month, day.day), 1.0)


def target_seconds(day, per_day):
    """Target of a calendar day in whole seconds."""
    return hours_to_seconds(target_hours(day, per_day))


def workdays(start, end, per_day=8.0):
    """Working days (with target hours) from `start` to `end`, both included."""
    days, day = [], start
    while day <= end:
        if target_hours(day, per_day) > 0:
            days.append(day)
        day += timedelta(days=1)
    return days


def _day_entries(state, year, month):
    """{date: [entries]} of one month from the daily records."""
    prefix = f'{year}-{month:02d}-'
    out = {}
    records = state.get('daily_records')
    for key, entries in (records.items() if isinstance(records, dict) else ()):
        if not (isinstance(key, str) and key.startswith(prefix) and isinstance(entries, list)):
            continue
        try:
            day = date.fromisoformat(key)
        except ValueError:
            continue
        entries = [e for e in entries if isinstance(e, dict)]
        if entries:
            out[day] = entries
    return out


def analyze_month(state, year, month, today=None):
    """The detailed analysis of one month (see the module text). `today` defaults to the current date."""
    today = today or date.today()
    per_day = _number(state.get('soll_stunden_pro_tag'), 8.0) or 8.0
    last_day = date(year, month, calendar.monthrange(year, month)[1])
    first_day = date(year, month, 1)
    through = last_day if today >= last_day else (today if today >= first_day else None)   # target hours count until here
    entries = _day_entries(state, year, month)

    days = sorted(set(entries) | (set(workdays(first_day, through, per_day)) if through else set()))
    # The time system credits every day with 2 decimals, so here (and only here) each day's net and remote
    # time is taken at that resolution (0.01 h = 36 s); weeks, totals and the difference to the statement are
    # exact sums of these values, so the columns add up and agree with the statement day by day.
    rows, balance = [], 0              # whole seconds (multiples of 36 s for net/remote)
    exact = {}                         # date -> (net, remote, soll) in seconds
    for day in days:
        mine = entries.get(day, [])
        exact_net = sum(entry_net_seconds(e) for e in mine)
        net = at_statement_resolution(exact_net)
        remote = at_statement_resolution(sum(entry_remote_seconds(e) for e in mine))
        starts = [m for m in (_minutes(e.get('startTime')) for e in mine) if m is not None]
        ends = [m for m in (_minutes(e.get('endTime')) for e in mine) if m is not None]
        soll = target_seconds(day, per_day) if (through and day <= through) else 0
        balance += net - soll
        exact[day] = (net, remote, soll)
        flags = []
        if not mine:
            flags.append('no_entry')
        if exact_net > LONG_DAY_HOURS * SECONDS_PER_HOUR:
            flags.append('long_day')
        if starts and min(starts) < EARLIEST_START:
            flags.append('early')
        if ends and max(ends) > LATEST_END:
            flags.append('late')
        if mine and target_hours(day, per_day) == 0:
            flags.append('non_working_day')
        rows.append({'datum': day.isoformat(), 'weekday': day.weekday(), 'entries': len(mine),
                     'start': _clock_exact(min(starts)) if starts else None,
                     'end': _clock_exact(max(ends)) if ends else None,
                     'net': hours(net), 'remote': hours(remote), 'soll': hours(soll),
                     'delta': hours(net - soll), 'balance': hours(balance), 'flags': flags})

    weeks = {}
    for day, (net, _, soll) in exact.items():
        iso = day.isocalendar()
        week = weeks.setdefault((iso[0], iso[1]), {'year': iso[0], 'week': iso[1], 'days': 0, 'net': 0, 'soll': 0})
        week['days'] += 1 if net > 0 else 0
        week['net'] += net
        week['soll'] += soll
    week_rows = [{**w, 'net': hours(w['net']), 'soll': hours(w['soll']), 'delta': hours(w['net'] - w['soll'])}
                 for _, w in sorted(weeks.items())]

    worked = [r for r in rows if exact[date.fromisoformat(r['datum'])][0] > 0]
    net_total = sum(v[0] for v in exact.values())
    remote_total = sum(v[1] for v in exact.values())
    soll_total = sum(v[2] for v in exact.values())
    start_minutes = [_minutes(r['start']) for r in worked if r['start']]
    end_minutes = [_minutes(r['end']) for r in worked if r['end']]
    longest = max(worked, key=lambda r: exact[date.fromisoformat(r['datum'])][0]) if worked else None
    delta_calc = net_total - soll_total

    flex = next((e for e in flex_service.series(state) if (e['jahr'], e['monat']) == (year, month)), None)
    month_over = through == last_day
    aktuell = flex.get('aktuell') if flex else None
    return {
        'year': year, 'month': month, 'monat_name': flex_service.MONTH_NAMES[month - 1],
        'complete': month_over, 'has_entries': bool(entries), 'days': rows, 'weeks': week_rows,
        'totals': {
            'days_worked': len(worked), 'net': hours(net_total), 'remote': hours(remote_total),
            'soll': hours(soll_total), 'delta_calc': hours(delta_calc),
            'net_seconds': net_total, 'delta_seconds': delta_calc,
            'avg_net': hours(ratio(net_total, len(worked))) if worked else None,
            'avg_start': _clock(sum(start_minutes) / len(start_minutes)) if start_minutes else None,
            'avg_end': _clock(sum(end_minutes) / len(end_minutes)) if end_minutes else None,
            'longest': {'datum': longest['datum'], 'net': longest['net']} if longest else None,
            'long_days': sum(1 for r in rows if 'long_day' in r['flags']),
            'early_days': sum(1 for r in rows if 'early' in r['flags']),
            'late_days': sum(1 for r in rows if 'late' in r['flags']),
            'non_working_days': sum(1 for r in rows if 'non_working_day' in r['flags']),
            'missing_days': [r['datum'] for r in rows if 'no_entry' in r['flags']],
            'missing_hours': hours(sum(exact[date.fromisoformat(r['datum'])][2] for r in rows if 'no_entry' in r['flags'])),
        },
        'flex': ({k: flex[k] for k in ('vorperiode', 'aktuell', 'gesamt', 'status') if flex.get(k) is not None} if flex else None),
        'difference': (hours(statement_hours_to_seconds(aktuell) - delta_calc)
                       if (aktuell is not None and month_over and entries) else None),
    }


def advice(state, today=None, entries=None, analysis=None):
    """Proposals from the latest month-end balance (see the module text).

    Returns {'as_of', 'balance', 'status', 'trend', 'items'}; every item has a code (translated by the page),
    a priority (high, medium, info) and its numbers in `params`. `analysis`: analyze_month() of the latest month.
    """
    today = today or date.today()
    entries = [e for e in (entries if entries is not None else flex_service.series(state))
               if isinstance(e, dict) and isinstance(e.get('gesamt'), (int, float))]
    if not entries:
        return {'as_of': None, 'balance': None, 'status': None, 'trend': None, 'items': []}
    latest = entries[-1]
    balance = latest['gesamt']
    state_now = flex_service.status(balance)
    per_day = _number(state.get('soll_stunden_pro_tag'), 8.0) or 8.0
    changes = [statement_hours_to_seconds(e['aktuell']) for e in entries[-TREND_MONTHS:]
               if isinstance(e.get('aktuell'), (int, float))]
    trend_seconds = ratio(sum(changes), len(changes)) if changes else None
    trend = hours(trend_seconds) if changes else None
    # the balance at statement resolution (2 decimals): every threshold decision below compares it with the
    # threshold, so 40 h + 12 s (shown 40.00) is not above 40 h and 40 h + 18 s (shown 40.01) is
    balance_s = at_statement_resolution(hours_to_seconds(balance))
    per_day_s = hours_to_seconds(per_day)
    H = SECONDS_PER_HOUR

    end = date(today.year, today.month, calendar.monthrange(today.year, today.month)[1])
    plan_days = workdays(today, end, per_day)
    if len(plan_days) < MIN_HORIZON_WORKDAYS:
        following = end + timedelta(days=1)
        plan_days = workdays(today, date(following.year, following.month, calendar.monthrange(following.year, following.month)[1]), per_day)

    items = []

    def add(code, priority, **params):
        items.append({'code': code, 'priority': priority, 'params': params})

    to_s = hours_to_seconds
    over_limit = exceeds(balance_s, to_s(flex_service.LIMIT))
    if exceeds(balance_s, to_s(flex_service.CAP_LIMIT)):
        add('cap_cut', 'high', over=hours(balance_s - hours_to_seconds(flex_service.CAP_LIMIT)), limit=flex_service.CAP_LIMIT)
    if exceeds(balance_s, to_s(TARGET_BUFFER)):
        need_s = balance_s - hours_to_seconds(TARGET_BUFFER)
        need = hours(need_s)
        priority = 'high' if over_limit else 'medium'
        if over_limit:
            add('reduce', priority, balance=balance, over=hours(balance_s - hours_to_seconds(flex_service.LIMIT)),
                limit=flex_service.LIMIT, target=TARGET_BUFFER, need=need)
        else:
            add('near_limit', priority, balance=balance, to_limit=hours(hours_to_seconds(flex_service.LIMIT) - balance_s),
                limit=flex_service.LIMIT, target=TARGET_BUFFER, need=need)
        full = need_s // per_day_s
        add('flex_days', priority, days=rounded(ratio(need_s, per_day_s), 1), full_days=full,
            rest=hours(need_s - full * per_day_s), soll=per_day)
        if plan_days:
            add('shorter_days', priority, per_day=hours(ratio(need_s, len(plan_days))), workdays=len(plan_days),
                until=plan_days[-1].isoformat())
        if over_limit:
            add('approval', 'high', limit=flex_service.LIMIT)
        if trend is not None and trend > MIN_TREND_PER_MONTH:
            add('trend_up_over', 'medium', trend=trend)
    elif trend is not None and trend > MIN_TREND_PER_MONTH:
        months = ratio(hours_to_seconds(flex_service.LIMIT) - balance_s, trend_seconds)
        if months <= MAX_TREND_WARNING_MONTHS:
            add('trend_up', 'medium', trend=trend, months=rounded(months, 1), limit=flex_service.LIMIT)

    if exceeds(balance_s, to_s(10)) and analysis and analysis.get('totals'):
        totals = analysis['totals']
        if totals.get('long_days'):
            add('long_days', 'medium', n=totals['long_days'], limit=LONG_DAY_HOURS)
        if isinstance(totals.get('net_seconds'), int) and totals.get('days_worked'):
            surplus = ratio(totals['net_seconds'], totals['days_worked']) - per_day_s       # seconds per day, exact
        elif totals.get('avg_net') is not None:
            surplus = Fraction(hours_to_seconds(totals['avg_net']) - per_day_s)
        else:
            surplus = Fraction(0)
        if surplus > DAILY_SURPLUS_FROM * H:
            add('daily_surplus', 'medium', avg_over=hours(surplus),
                per_month=hours(surplus * totals['days_worked'], 1), soll=per_day)
        if totals.get('non_working_days'):
            add('weekend_work', 'medium', n=totals['non_working_days'])
        if totals.get('early_days') or totals.get('late_days'):
            add('outside_window', 'info', n=totals.get('early_days', 0) + totals.get('late_days', 0))

    if state_now in (flex_service.YELLOW_NEG, flex_service.RED_NEG):
        add('check_missing', 'high', balance=balance)
    elif falls_below(balance_s, to_s(-10)):
        add('build_up', 'info', balance=balance, need=hours(-balance_s))
    if not items:
        add('on_track', 'info', balance=balance)

    items.sort(key=lambda item: PRIORITIES[item['priority']])
    return {'as_of': {'jahr': latest['jahr'], 'monat': latest['monat'], 'monat_name': flex_service.MONTH_NAMES[latest['monat'] - 1]},
            'balance': balance, 'status': state_now, 'trend': trend, 'items': items}
