"""Daily flextime monitor: the balance today and a plan for the open days of the month.

Rule: at the end of a month the flextime balance must not be above 40 hours (flex_service.LIMIT). Above that it is
shown in red. As soon as the balance really is above 40 hours, the page says that the supervisor (team leader or
head of department) has to be informed.

Balance today (`current`):
    the total of the latest statement (as of its key date, the last day the time system evaluated)
  + for every day after the key date that has entries: net hours - target hours of the day
  + for every day of the statement month up to the key date whose entries were made or changed by hand:
    net hours - the hours the statement credited that day (e.g. a missing clock-out the system closed itself)
  - target hours of every flextime day (marked as free) after the key date and before today.
Working days after the key date and before today without an entry are not counted (not recorded yet); they are
listed so they can be entered.

Closing a month removes its entries. Before that, fold_month() adds what the month's days contributed to the
balance to `carried` and moves `carried_until` to the end of that month, so the balance does not jump.

The plan: the balance at the end of the month if every open working day (no entry yet, not marked as free) is
worked exactly at its target, minus the flextime days planned from today on. What is left up to the limit is spread
over the open days; for the usual start time (median of the last worked days) the latest time to leave is shown
(the break the time system deducts is included). There is no forecast from past working habits.

Nothing here changes the state; StateService stores the result as `state['flex_monitor']`.
"""
import calendar
import math
from fractions import Fraction
from datetime import date, timedelta

from services import flex_service
from services.calculation import statement_break_minutes
from services.flex_analysis import _clock_exact, _minutes, _number, target_hours, target_seconds, workdays
from services.timeexact import (
    SECONDS_PER_HOUR, SECONDS_PER_MINUTE, TOLERANCE, entry_net_seconds, exceeds, falls_below, hours, hours_exact, hours_to_seconds,
    ratio, statement_hours_to_seconds,
)

FREE_KINDS = ('flex_day', 'leave')        # flextime day: costs the target hours; leave: neutral
MAX_DAY_HOURS = 10.0                      # never plan more than 10 h net on a day
MAX_CREDIT_HOURS = 10.0                   # the time system credits at most 10 h a day (statutory maximum)
MAX_DAY_SECONDS = int(MAX_DAY_HOURS * SECONDS_PER_HOUR)
MAX_CREDIT_SECONDS = int(MAX_CREDIT_HOURS * SECONDS_PER_HOUR)
OLD_STATEMENT_DAYS = 31                   # a key date older than this: ask for a current statement
LATEST_END = 20 * 60                      # work after 20:00 does not count
AVERAGE_DAYS = 10                         # the usual start: median of the last 10 worked days
DEFAULT_START = '08:00'


def _iso(value):
    if not isinstance(value, str) or len(value) != 10:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _hours(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _entries_by_day(state):
    out = {}
    records = state.get('daily_records')
    for key, value in (records.items() if isinstance(records, dict) else []):
        day = _iso(key)
        items = value if isinstance(value, list) else ([value] if isinstance(value, dict) else [])
        items = [e for e in items if isinstance(e, dict)]
        if day and items:
            out[day] = items
    return out


def _net(entries):
    """Net seconds of the entries of one day (exact)."""
    return sum(entry_net_seconds(e) for e in entries)


def _credit(net):
    """Seconds the time system credits for a day with `net` seconds worked."""
    return min(net, MAX_CREDIT_SECONDS)


def _plain_import(entries):
    """True when all entries of a day came unchanged from a statement (the statement already counts them)."""
    return all(e.get('source') == 'pdf_import' and not e.get('edited') for e in entries)


def basis(state):
    """The latest statement the balance starts from: {'total', 'key_date', 'year', 'month', 'credited'} or None."""
    saldo = state.get('gleitzeit_saldo')
    if not isinstance(saldo, dict) or _hours(saldo.get('total')) is None:
        return None
    year, month = saldo.get('year'), saldo.get('month')
    valid_month = (isinstance(year, int) and not isinstance(year, bool) and isinstance(month, int)
                   and not isinstance(month, bool) and 1 <= month <= 12 and 1900 <= year <= 2200)
    key = _iso(saldo.get('key_date'))
    if key is None and valid_month:
        key = date(year, month, calendar.monthrange(year, month)[1])      # older statements: the whole month
    if key is None:
        return None
    credited = {}                       # date -> seconds the statement credited (2 decimals: exact)
    raw = saldo.get('credited')
    for day, value in (raw.items() if isinstance(raw, dict) else []):
        d, h = _iso(day), _hours(value)
        if d and h is not None:
            credited[d] = statement_hours_to_seconds(h)
    carried = _hours(saldo.get('carried'))
    carried = hours_to_seconds(carried) if carried is not None else 0     # sum of whole seconds, kept unrounded
    carried_until = _iso(saldo.get('carried_until'))
    return {'total': statement_hours_to_seconds(_hours(saldo['total'])), 'key_date': key,
            'year': year if valid_month else key.year,
            'month': month if valid_month else key.month, 'credited': credited,
            'carried': carried, 'carried_until': carried_until,
            'counted_until': max(key, carried_until) if carried_until else key}


def _day_delta(base, day, entries, per_day):
    """What one day with entries adds to the balance in seconds: (delta, credited or None), or None when it adds
    nothing. The statement shows 2 decimals, so a day within 18 s of what it credited is no correction."""
    net = _credit(_net(entries))
    if day > base['counted_until']:
        return net - target_seconds(day, per_day), None
    if ((day.year, day.month) == (base['year'], base['month']) and base['credited']
            and (base['carried_until'] is None or day > base['carried_until']) and not _plain_import(entries)):
        credited = base['credited'].get(day, 0)
        if abs(net - credited) > TOLERANCE:
            return net - credited, credited
    return None


def free_days(state):
    """Days marked as flextime day or leave: {date: kind}."""
    raw = state.get('flex_free_days')
    out = {}
    for day, kind in (raw.items() if isinstance(raw, dict) else []):
        d = _iso(day)
        if d and kind in FREE_KINDS:
            out[d] = kind
    return out


def latest_end(start, net_hours):
    """Latest time to leave ('HH:MM', 'HH:MM:SS' for a start with seconds) when starting at `start` and working at most `net_hours` net,
    with the break the time system deducts; never after 20:00. None without a valid start.

    `net_hours` may be exact (Fraction); a float is taken to the whole second. The allowed net time is taken
    in whole minutes with a tolerance of 18 s (half of the 0.01 h the statement shows): 8.9981 h (shown as
    9.00 h) allow 9:00 net, 36 s of room do not allow one more minute."""
    begin = _minutes(start)
    if begin is None:
        return None
    seconds = net_hours * SECONDS_PER_HOUR if isinstance(net_hours, Fraction) else hours_to_seconds(net_hours)
    limit = max(0, math.floor((Fraction(seconds) + TOLERANCE) / SECONDS_PER_MINUTE))
    gross = 0
    for minutes in range(0, 16 * 60 + 1):              # the net time never decreases with a longer day
        if minutes - statement_break_minutes(minutes) > limit:
            break
        gross = minutes
    return _clock_exact(min(begin + gross, LATEST_END))


def _usual_start(by_day, per_day, before):
    """Median start of the last worked working days before `before` (DEFAULT_START without any)."""
    worked = [(d, e) for d, e in sorted(by_day.items())
              if d < before and target_hours(d, per_day) > 0 and _net(e) > 0]
    starts = []
    for _, entries in worked[-AVERAGE_DAYS:]:
        minutes = [m for m in (_minutes(e.get('startTime')) for e in entries) if m is not None]
        if minutes:
            starts.append(min(minutes))
    starts.sort()
    return _clock_exact(starts[len(starts) // 2]) if starts else DEFAULT_START


def _previous_month_over(state, today, limit):
    """The month before this one when it ended above the limit, else None.

    Its end balance is the "previous period" of this month's statement, or its own entry in the series.
    """
    prev_year, prev_month = (today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12)
    end = None
    for entry in flex_service.series(state):
        if (entry['jahr'], entry['monat']) == (today.year, today.month) and isinstance(entry.get('vorperiode'), (int, float)):
            end = entry['vorperiode']
        elif (entry['jahr'], entry['monat']) == (prev_year, prev_month) and isinstance(entry.get('gesamt'), (int, float)):
            end = entry['gesamt'] if end is None else end
    if end is None or not exceeds(hours_to_seconds(end), hours_to_seconds(limit)):      # 2 decimals, like the statement
        return None
    return {'jahr': prev_year, 'monat': prev_month, 'monat_name': flex_service.MONTH_NAMES[prev_month - 1], 'gesamt': end}


def compute(state, today=None):
    """The monitor for `today` (default: the current date). See the module text."""
    today = today or date.today()
    per_day = _number(state.get('soll_stunden_pro_tag'), 8.0) or 8.0
    limit = flex_service.LIMIT
    month_end = date(today.year, today.month, calendar.monthrange(today.year, today.month)[1])
    result = {'available': False, 'limit': limit, 'warn_from': flex_service.WARN_FROM, 'cap': flex_service.CAP_LIMIT,
              'today': today.isoformat(), 'month_end': month_end.isoformat(), 'per_day': per_day}
    base = basis(state)
    if base is None:
        return result

    by_day = _entries_by_day(state)
    free = free_days(state)
    key = base['counted_until']          # days up to here are in the statement (or carried from a closed month)
    limit_s = hours_to_seconds(limit)
    per_day_s = hours_to_seconds(per_day)
    # everything below is in seconds (Fraction where a share is spread over days); rounded only in the result

    # 1. the balance today
    since, corrections, changes, exact_changes = 0, 0, [], {}
    for day, entries in sorted(by_day.items()):
        found = _day_delta(base, day, entries, per_day)
        if found is None:
            continue
        delta, credited = found
        item = {'datum': day.isoformat(), 'net': hours(_net(entries)), 'delta': hours(delta)}
        exact_changes[item['datum']] = delta
        if credited is None:
            since += delta
            changes.append(dict(item, soll=hours(target_seconds(day, per_day)), kind='after'))
        else:
            corrections += delta
            changes.append(dict(item, credited=hours(credited), kind='correction'))

    taken_flex, unrecorded = 0, []
    day = key + timedelta(days=1)
    while day < today:
        soll = target_seconds(day, per_day)
        if soll > 0 and day not in by_day:
            if free.get(day) == 'flex_day':
                taken_flex -= soll
            elif day not in free:
                unrecorded.append(day.isoformat())
        day += timedelta(days=1)

    current = base['total'] + base['carried'] + since + corrections + taken_flex

    # 2. the rest of the month: open working days and the days marked as free (today included)
    first_open = max(today, key + timedelta(days=1))
    open_days, planned, planned_flex = [], [], 0
    for d in (workdays(first_open, month_end, per_day) if first_open <= month_end else []):
        if d in by_day:
            continue
        if d in free:
            planned.append({'datum': d.isoformat(), 'kind': free[d], 'soll': hours(target_seconds(d, per_day))})
            if free[d] == 'flex_day':
                planned_flex -= target_seconds(d, per_day)
        else:
            open_days.append(d)
    end_if_target = current + planned_flex              # balance at the end of the month, open days exactly at target

    start = _usual_start(by_day, per_day, today)

    # 3. the plan: what is left up to the limit, spread over the open days
    room = limit_s - end_if_target
    plan_days, end_with_plan = [], Fraction(end_if_target)
    if open_days:
        share = ratio(room, len(open_days))
        for d in open_days:
            soll = target_seconds(d, per_day)
            max_net = min(Fraction(MAX_DAY_SECONDS), max(Fraction(0), soll + share))
            end_with_plan += max_net - soll
            plan_days.append({'datum': d.isoformat(), 'weekday': d.weekday(), 'soll': hours(soll),
                              'max_net': hours(max_net), 'delta': hours(max_net - soll),
                              'start': start, 'latest_end': latest_end(start, max_net / SECONDS_PER_HOUR)})
    # every threshold decision below compares the balance at statement resolution (2 decimals, 36 s) with the
    # threshold: 40 h + 12 s shows 40.00 and is not above 40 h, 40 h + 18 s shows 40.01 and is
    reachable = not exceeds(end_with_plan, limit_s)

    flex_days = None
    if exceeds(end_if_target, limit_s):
        need = end_if_target - limit_s
        targets = sorted((target_seconds(d, per_day) for d in open_days), reverse=True)
        saved, used, possible = 0, 0, False
        for t in targets:
            saved += t
            used += 1
            if not exceeds(end_if_target - saved, limit_s):
                possible = True
                break
        if possible:
            flex_days = {'need': hours(need), 'days': used, 'possible': True,
                         'end_balance': hours(end_if_target - saved)}
        else:
            count = -(-need // per_day_s) if per_day_s > 0 else 0
            flex_days = {'need': hours(need), 'days': count, 'possible': False,
                         'end_balance': hours(end_if_target - count * per_day_s)}

    # 4. informing the supervisor: required as soon as the balance really is above the limit
    must_inform = exceeds(current, limit_s)

    # 5. hours above 60 are cut off at the end of the month; below -40 h (-60 h) the balance is yellow (red)
    cap_s = hours_to_seconds(flex_service.CAP_LIMIT)
    neg_yellow_s = hours_to_seconds(flex_service.NEG_YELLOW)
    cap_info = None
    if exceeds(current, cap_s):
        cap_info = {'over_now': hours(current - cap_s)}
    negative = None
    if falls_below(end_if_target, -neg_yellow_s) or falls_below(current, -neg_yellow_s):
        need = (-neg_yellow_s - end_if_target) if falls_below(end_if_target, -neg_yellow_s) else 0
        room_up = sum(MAX_CREDIT_SECONDS - target_seconds(d, per_day) for d in open_days)
        negative = {'status': flex_service.status(hours_exact(current)), 'need': hours(need),
                    'per_day': hours(ratio(need, len(open_days))) if open_days else None,
                    'reachable': not exceeds(need, room_up)}

    result.update({
        'available': True,
        'statement': {'total': hours(base['total']), 'key_date': base['key_date'].isoformat(),
                      'year': base['year'], 'month': base['month']},
        'carried': hours(base['carried']),
        'carried_until': base['carried_until'].isoformat() if base['carried_until'] else None,
        'since_statement': hours(since),
        'corrections': hours(corrections),
        'flex_days_taken': hours(taken_flex),
        'changes': changes,
        'unrecorded_days': unrecorded,
        'current': hours(current),
        'status': flex_service.status(hours_exact(current)),
        'over_by': hours(max(0, current - limit_s)),
        'usual_start': start,
        'end_if_target': hours(end_if_target),
        'plan': {'days': plan_days, 'room': hours(room), 'end_balance': hours(end_with_plan),
                 'reachable': reachable, 'flex_days': flex_days, 'planned_free': planned},
        'counted_until': key.isoformat(),
        'statement_age_days': (today - key).days,
        'old_statement': (today - key).days > OLD_STATEMENT_DAYS,
        'max_credit': MAX_CREDIT_HOURS,
        'statement_month': f"{base['year']}-{base['month']:02d}",
        # hours the statement credited per day, while corrections of its month still count (entry preview)
        'credited': ({d.isoformat(): hours(h) for d, h in sorted(base['credited'].items())}
                     if base['carried_until'] is None else {}),
        'target_by_day': {d.isoformat(): target_hours(d, per_day)
                          for d in (date(today.year, today.month, n) for n in range(1, month_end.day + 1))},
        'notify': {'required': must_inform, 'previous_over': _previous_month_over(state, today, limit)},
        'cap_info': cap_info,
        'negative': negative,
        # the same balance in exact seconds (the numbers above are rounded), for the overview's trend line
        'exact_seconds': {'current': current, 'flex_days_taken': taken_flex, 'changes': exact_changes},
    })
    return result


def fold_month(state, year, month):
    """Before a month is closed (its entries are removed): carry what its days added to the balance.

    Adds the contribution of the month's entries and of its flextime days to `gleitzeit_saldo['carried']`, moves
    `carried_until` to the end of the month and drops the month's free days. Returns the carried hours
    (None when there is no balance or nothing of that month counts).
    """
    base = basis(state)
    if base is None:
        return None
    per_day = _number(state.get('soll_stunden_pro_tag'), 8.0) or 8.0
    first, last = date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
    is_statement_month = (year, month) == (base['year'], base['month']) and bool(base['credited'])
    if last <= base['counted_until'] and not is_statement_month:
        return None

    by_day = _entries_by_day(state)
    added = 0                                       # seconds, exact
    for day, entries in by_day.items():
        if first <= day <= last:
            found = _day_delta(base, day, entries, per_day)
            if found:
                added += found[0]
    free = free_days(state)
    for day, kind in free.items():
        if first <= day <= last and kind == 'flex_day' and day > base['counted_until'] and day not in by_day:
            added -= target_seconds(day, per_day)

    saldo = state['gleitzeit_saldo']
    saldo['carried'] = hours_exact(base['carried'] + added)       # not rounded: converts back to the same seconds
    saldo['carried_until'] = max(base['counted_until'], last).isoformat()
    state['flex_free_days'] = {d.isoformat(): k for d, k in sorted(free.items()) if not first <= d <= last}
    return hours(added)


def statement_order(flex):
    """Sort key of a statement's balance: (year, month, key date); missing parts count as oldest."""
    if not isinstance(flex, dict):
        return (0, 0, '')
    year, month = flex.get('year'), flex.get('month')
    year = year if isinstance(year, int) and not isinstance(year, bool) else 0
    month = month if isinstance(month, int) and not isinstance(month, bool) else 0
    key = flex.get('key_date') if _iso(flex.get('key_date')) else ''
    return (year, month, key)


def reset(state):
    """Forget everything the monitor is based on (balance of the statement, free days; `flex_notified` came from
    an earlier version and is dropped as well)."""
    for key in ('gleitzeit_saldo', 'flex_free_days', 'flex_notified'):
        state.pop(key, None)
