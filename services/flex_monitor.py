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
from datetime import date, timedelta

from services import flex_service
from services.calculation import statement_break_minutes
from services.flex_analysis import _clock, _minutes, _number, target_hours, workdays

FREE_KINDS = ('flex_day', 'leave')        # flextime day: costs the target hours; leave: neutral
MAX_DAY_HOURS = 10.0                      # never plan more than 10 h net on a day
MAX_CREDIT_HOURS = 10.0                   # the time system credits at most 10 h a day (statutory maximum)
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
    return sum(_number(e.get('totalStundenHeute')) for e in entries)


def _credit(net):
    """Hours the time system credits for a day with `net` hours worked."""
    return min(net, MAX_CREDIT_HOURS)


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
    credited = {}
    raw = saldo.get('credited')
    for day, hours in (raw.items() if isinstance(raw, dict) else []):
        d, h = _iso(day), _hours(hours)
        if d and h is not None:
            credited[d] = h
    carried = _hours(saldo.get('carried')) or 0.0
    carried_until = _iso(saldo.get('carried_until'))
    return {'total': _hours(saldo['total']), 'key_date': key, 'year': year if valid_month else key.year,
            'month': month if valid_month else key.month, 'credited': credited,
            'carried': carried, 'carried_until': carried_until,
            'counted_until': max(key, carried_until) if carried_until else key}


def _day_delta(base, day, entries, per_day):
    """What one day with entries adds to the balance: (delta, credited or None), or None when it adds nothing."""
    net = _credit(_net(entries))
    if day > base['counted_until']:
        return net - target_hours(day, per_day), None
    if ((day.year, day.month) == (base['year'], base['month']) and base['credited']
            and (base['carried_until'] is None or day > base['carried_until']) and not _plain_import(entries)):
        credited = base['credited'].get(day, 0.0)
        if abs(net - credited) > 0.005:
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
    """Latest time to leave ('HH:MM') when starting at `start` and working at most `net_hours` net,
    with the break the time system deducts; never after 20:00. None without a valid start."""
    begin = _minutes(start)
    if begin is None:
        return None
    limit = round(max(0.0, net_hours) * 60)
    gross = 0
    for minutes in range(0, 16 * 60 + 1):              # the net time never decreases with a longer day
        if minutes - statement_break_minutes(minutes) > limit:
            break
        gross = minutes
    return _clock(min(begin + gross, LATEST_END))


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
    return _clock(starts[len(starts) // 2]) if starts else DEFAULT_START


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
    if end is None or end <= limit:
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

    # 1. the balance today
    since, corrections, changes = 0.0, 0.0, []
    for day, entries in sorted(by_day.items()):
        found = _day_delta(base, day, entries, per_day)
        if found is None:
            continue
        delta, credited = found
        item = {'datum': day.isoformat(), 'net': round(_net(entries), 2), 'delta': round(delta, 2)}
        if credited is None:
            since += delta
            changes.append(dict(item, soll=round(target_hours(day, per_day), 2), kind='after'))
        else:
            corrections += delta
            changes.append(dict(item, credited=round(credited, 2), kind='correction'))

    taken_flex, unrecorded = 0.0, []
    day = key + timedelta(days=1)
    while day < today:
        soll = target_hours(day, per_day)
        if soll > 0 and day not in by_day:
            if free.get(day) == 'flex_day':
                taken_flex -= soll
            elif day not in free:
                unrecorded.append(day.isoformat())
        day += timedelta(days=1)

    current = base['total'] + base['carried'] + since + corrections + taken_flex

    # 2. the rest of the month: open working days and the days marked as free (today included)
    first_open = max(today, key + timedelta(days=1))
    open_days, planned = [], []
    for d in (workdays(first_open, month_end, per_day) if first_open <= month_end else []):
        if d in by_day:
            continue
        if d in free:
            planned.append({'datum': d.isoformat(), 'kind': free[d], 'soll': round(target_hours(d, per_day), 2)})
        else:
            open_days.append(d)
    planned_flex = -sum(p['soll'] for p in planned if p['kind'] == 'flex_day')
    end_if_target = current + planned_flex              # balance at the end of the month, open days exactly at target

    start = _usual_start(by_day, per_day, today)

    # 3. the plan: what is left up to the limit, spread over the open days
    room = limit - end_if_target
    plan_days, end_with_plan = [], end_if_target
    if open_days:
        share = room / len(open_days)
        for d in open_days:
            soll = target_hours(d, per_day)
            max_net = min(MAX_DAY_HOURS, max(0.0, soll + share))
            end_with_plan += max_net - soll
            plan_days.append({'datum': d.isoformat(), 'weekday': d.weekday(), 'soll': round(soll, 2),
                              'max_net': round(max_net, 2), 'delta': round(max_net - soll, 2),
                              'start': start, 'latest_end': latest_end(start, max_net)})
    reachable = end_with_plan <= limit + 0.005

    flex_days = None
    if end_if_target > limit + 0.005:
        need = end_if_target - limit
        count = math.ceil(need / per_day - 1e-9)
        flex_days = {'need': round(need, 2), 'days': count, 'possible': count <= len(open_days),
                     'end_balance': round(end_if_target - count * per_day, 2)}

    # 4. informing the supervisor: required as soon as the balance really is above the limit
    must_inform = current > limit + 0.005

    # 5. hours above 60 are cut off at the end of the month; below -40 h (-60 h) the balance is yellow (red)
    cap = flex_service.CAP_LIMIT
    cap_info = None
    if current > cap + 0.005:
        cap_info = {'over_now': round(current - cap, 2)}
    negative = None
    if end_if_target < -flex_service.NEG_YELLOW - 0.005 or current < -flex_service.NEG_YELLOW - 0.005:
        need = max(0.0, -flex_service.NEG_YELLOW - end_if_target)
        room_up = sum(MAX_CREDIT_HOURS - target_hours(d, per_day) for d in open_days)
        negative = {'status': flex_service.status(current), 'need': round(need, 2),
                    'per_day': round(need / len(open_days), 2) if open_days else None,
                    'reachable': need <= room_up + 0.005}

    result.update({
        'available': True,
        'statement': {'total': round(base['total'], 2), 'key_date': base['key_date'].isoformat(),
                      'year': base['year'], 'month': base['month']},
        'carried': round(base['carried'], 2),
        'carried_until': base['carried_until'].isoformat() if base['carried_until'] else None,
        'since_statement': round(since, 2),
        'corrections': round(corrections, 2),
        'flex_days_taken': round(taken_flex, 2),
        'changes': changes,
        'unrecorded_days': unrecorded,
        'current': round(current, 2),
        'status': flex_service.status(current),
        'over_by': round(max(0.0, current - limit), 2),
        'usual_start': start,
        'end_if_target': round(end_if_target, 2),
        'plan': {'days': plan_days, 'room': round(room, 2), 'end_balance': round(end_with_plan, 2),
                 'reachable': reachable, 'flex_days': flex_days, 'planned_free': planned},
        'counted_until': key.isoformat(),
        'statement_age_days': (today - key).days,
        'old_statement': (today - key).days > OLD_STATEMENT_DAYS,
        'max_credit': MAX_CREDIT_HOURS,
        'statement_month': f"{base['year']}-{base['month']:02d}",
        # hours the statement credited per day, while corrections of its month still count (entry preview)
        'credited': ({d.isoformat(): round(h, 2) for d, h in sorted(base['credited'].items())}
                     if base['carried_until'] is None else {}),
        'target_by_day': {d.isoformat(): target_hours(d, per_day)
                          for d in (date(today.year, today.month, n) for n in range(1, month_end.day + 1))},
        'notify': {'required': must_inform, 'previous_over': _previous_month_over(state, today, limit)},
        'cap_info': cap_info,
        'negative': negative,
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
    added = 0.0
    for day, entries in by_day.items():
        if first <= day <= last:
            found = _day_delta(base, day, entries, per_day)
            if found:
                added += found[0]
    free = free_days(state)
    for day, kind in free.items():
        if first <= day <= last and kind == 'flex_day' and day > base['counted_until'] and day not in by_day:
            added -= target_hours(day, per_day)

    saldo = state['gleitzeit_saldo']
    saldo['carried'] = round(base['carried'] + added, 2)
    saldo['carried_until'] = max(base['counted_until'], last).isoformat()
    state['flex_free_days'] = {d.isoformat(): k for d, k in sorted(free.items()) if not first <= d <= last}
    return round(added, 2)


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
