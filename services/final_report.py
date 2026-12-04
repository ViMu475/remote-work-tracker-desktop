"""History helpers and the quarterly final report.

The same rules are implemented on every platform (Kotlin `FinalReport`, JavaScript in the
Capacitor and React apps), so a result looks the same everywhere:

* a month is "over quota" when its remote hours exceed its remote limit, decided like the statement on the values
  at 2 decimals (0.01 h = 36 s, half away from zero, from the exact seconds): 12 s or 17 s above the limit still
  show the limit and are not over it, 18 s are. The sums stay exact; only the decisions use the rounded values;
* the history is sorted by year and month;
* the final report groups the months by quarter and rates each quarter by the share of the
  quarter's remote limit that was used: <= 90 % good, <= 100 % tight, above 100 % exceeded.
"""
from fractions import Fraction

from config import Config
from services.calculation import get_quartal_for_month
from services.flex_service import status as flex_status
from services.flex_service import summarize as flex_summary
from services.timeexact import (
    at_statement_resolution, exceeds, hours, hours_exact, hours_to_seconds, ratio, statement_hours_to_seconds,
)

GOOD = 'good'
TIGHT = 'tight'
EXCEEDED = 'exceeded'
TIGHT_FROM = 0.9
MIN_MONTHS_FOR_COMPLETE_QUARTER = 3


def _num(month, key):
    try:
        return float(month.get(key) or 0.0)
    except (TypeError, ValueError):
        return 0.0


def is_over_quota(month):
    """Remote above the limit at statement resolution (2 decimals): what the screen shows decides."""
    return exceeds(hours_to_seconds(_num(month, 'ist_remote_stunden_laufend')), hours_to_seconds(_num(month, 'max_remote_stunden')))


def _sort_key(month):
    try:
        year = int(month.get('jahr') or 0)
    except (TypeError, ValueError):
        year = 0
    monat = month.get('monat')
    return (year, Config.MONATS_NUMMERN.get(monat, 0) if isinstance(monat, str) else 0)


def sort_history(history, newest_first=False):
    return sorted(history or [], key=_sort_key, reverse=newest_first)


def normalize_history(history):
    """History without duplicates (the last entry of a month wins), always sorted by year and month."""
    unique = {}
    for m in history or []:
        if not isinstance(m, dict):
            continue
        key = (m.get('jahr'), m.get('monat'))
        try:
            hash(key)
        except TypeError:           # a list/dict as year or month name
            key = (repr(key[0]), repr(key[1]))
        unique[key] = m
    return sort_history(list(unique.values()))


def rate(remote, limit):
    """Rating of the (exact) sums, decided on the values at statement resolution (2 decimals): exceeded when the
    shown remote is above the shown limit, tight when it is above 90 % of the shown limit."""
    remote = at_statement_resolution(hours_to_seconds(remote))
    limit = at_statement_resolution(hours_to_seconds(limit))
    if remote > limit:
        return EXCEEDED
    if limit > 0 and remote > Fraction(TIGHT_FROM) * limit:
        return TIGHT
    return GOOD


def _quote(remote, soll):
    return float(ratio(hours_to_seconds(remote), hours_to_seconds(soll)) * 100) if soll > 0 else 0.0


def _sum_hours(values):
    """Sum of hours, added up exactly in whole seconds."""
    return hours_exact(sum(hours_to_seconds(v) for v in values))


def _month_row(m, flex=None):
    """One month of the report. `flex`: the flextime entry of that month (flex_service) or None."""
    remote, limit, soll = _num(m, 'ist_remote_stunden_laufend'), _num(m, 'max_remote_stunden'), _num(m, 'soll_stunden_gesamt')
    flex = flex or {}
    return {
        'monat': m.get('monat'), 'jahr': m.get('jahr'), 'quote': _num(m, 'individuelle_quote'),
        'remote': remote, 'max_remote': limit, 'soll': soll, 'gesamt': _num(m, 'ist_arbeitszeit_laufend'),
        'actual_quote': _quote(remote, soll), 'over': is_over_quota(m),
        'flex_total': flex.get('gesamt'), 'flex_change': flex.get('aktuell'), 'flex_status': flex_status(flex.get('gesamt')),
    }


def _quartal_label(m):
    return m.get('quartal') or get_quartal_for_month(m.get('monat'), m.get('jahr'))


def _quartal_key(label):
    try:
        q, year = label.split('/')
        return int(year), int(q.lstrip('Q'))
    except (ValueError, AttributeError):
        return (0, 0)


def _flex_lookup(flex_series):
    return {(e['jahr'], e['monat']): e for e in flex_series or [] if isinstance(e, dict) and 'jahr' in e and 'monat' in e}


def _quarter_flex(rows):
    """(balance at the end of the quarter, change during the quarter) from the months that have flextime data."""
    totals = [r['flex_total'] for r in rows if r['flex_total'] is not None]
    changes = [r['flex_change'] for r in rows if r['flex_change'] is not None]
    return (totals[-1] if totals else None), (hours(sum(statement_hours_to_seconds(c) for c in changes)) if changes else None)


def build_final_report(history, flex_series=None):
    """The quarterly report. `flex_series` (flex_service.series) adds the flextime per month and quarter and
    the whole series for the trend chart; without it the flextime values are None / empty."""
    seen = set()
    groups = {}
    flex_by_month = _flex_lookup(flex_series)
    for m in sort_history(history):
        ident = (m.get('monat'), m.get('jahr'))
        if ident in seen:
            continue
        seen.add(ident)
        number = Config.MONATS_NUMMERN.get(m.get('monat')) if isinstance(m.get('monat'), str) else None
        groups.setdefault(_quartal_label(m), []).append(_month_row(m, flex_by_month.get((m.get('jahr'), number))))

    quarters = []
    for label in sorted(groups, key=_quartal_key):
        rows = groups[label]
        remote = _sum_hours(r['remote'] for r in rows)
        limit = _sum_hours(r['max_remote'] for r in rows)
        soll = _sum_hours(r['soll'] for r in rows)
        flex_end, flex_change = _quarter_flex(rows)
        quarters.append({
            'quartal': label, 'months': rows, 'flex_end': flex_end, 'flex_change': flex_change,
            'flex_status': flex_status(flex_end),
            'month_count': len(rows), 'complete': len(rows) >= MIN_MONTHS_FOR_COMPLETE_QUARTER,
            'remote': remote, 'max_remote': limit, 'soll': soll, 'gesamt': _sum_hours(r['gesamt'] for r in rows),
            'actual_quote': _quote(remote, soll), 'months_over': sum(1 for r in rows if r['over']),
            'usage': float(ratio(hours_to_seconds(remote), hours_to_seconds(limit))) if limit > 0 else 0.0,
            'rating': rate(remote, limit),
        })

    remote = _sum_hours(q['remote'] for q in quarters)
    limit = _sum_hours(q['max_remote'] for q in quarters)
    soll = _sum_hours(q['soll'] for q in quarters)
    overall = {
        'months': sum(q['month_count'] for q in quarters), 'months_over': sum(q['months_over'] for q in quarters),
        'quarters': len(quarters), 'quarters_exceeded': sum(1 for q in quarters if q['rating'] == EXCEEDED),
        'remote': remote, 'max_remote': limit, 'soll': soll, 'actual_quote': _quote(remote, soll),
        'rating': rate(remote, limit) if quarters else None,
    }
    flex = [e for e in flex_series or [] if isinstance(e, dict)]
    return {'quarters': quarters, 'overall': overall, 'flex': {'series': flex, 'summary': flex_summary(flex)}}
