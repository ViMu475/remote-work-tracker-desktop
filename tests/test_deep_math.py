"""Deep mathematical, property-based, and cross-platform parity tests (Levels A–H).

Verifies exact rational arithmetic, IEEE-754 rounding traps, conservation laws, statutory break
monotonicity, flextime monitor/plan proofs, quota/quarter-close consistency, calendar/ISO-week
edge cases, and Python/JS/Kotlin parser equivalence.

When RW_MATH_PARITY_OUT is set, exports the deterministic Level-A parity snapshot as JSON so it
can be compared key-for-key against Android's DeepMathParityTest.
"""
import json
import math
import os
import random
import shutil
import subprocess
from datetime import date, timedelta
from fractions import Fraction

import pytest

from config import Config, bavarian_holidays, easter_sunday
from services import final_report, flex_analysis, flex_monitor, flex_service
from services.calculation import (
    assign_statement_breaks,
    calculate_net_hours,
    soll_sekunden_monat,
    statement_break_minutes,
)
from services.state_service import StateService
from services.timeexact import (
    CENTI_HOUR,
    SECONDS_PER_HOUR,
    SECONDS_PER_MINUTE,
    at_statement_resolution,
    clock_text,
    entry_net_seconds,
    entry_remote_seconds,
    exceeds,
    falls_below,
    hours,
    hours_exact,
    hours_to_seconds,
    minutes_to_seconds,
    parse_break_minutes,
    parse_hours_input,
    ratio,
    rounded,
    statement_hours_to_seconds,
)


def _oracle_round_half_away(frac: Fraction) -> int:
    sign = -1 if frac < 0 else 1
    return sign * math.floor(abs(frac) + Fraction(1, 2))


def _oracle_centi(seconds: int) -> int:
    return _oracle_round_half_away(Fraction(seconds, CENTI_HOUR))


# ── Level B: Exhaustive Rounding, Symmetry & Bijection Proofs ─────────────────────────────────

class TestRoundingAndBijection:

    def test_all_36_remainders_symmetry_and_monotonicity(self):
        """Every remainder r in 0..35 across negative and positive hours obeys odd symmetry & oracle."""
        prev = None
        for s in range(-720, 721):
            c = at_statement_resolution(s) // CENTI_HOUR
            assert c == _oracle_centi(s), f'mismatch at s={s}'
            assert at_statement_resolution(-s) == -at_statement_resolution(s), f'asymmetry at s={s}'
            assert hours(-s) == -hours(s), f'hours asymmetry at s={s}'
            if prev is not None:
                assert c >= prev, f'non-monotonic at s={s}'
            prev = c

    def test_hours_float_roundtrip_bijection(self):
        """Every whole second in [-1000 h, +1000 h] round-trips through Double without losing 1 s."""
        for s in range(-360000, 360001, 1):
            assert hours_to_seconds(hours_exact(s)) == s
        for s in (-3600000, -3599999, -86401, 86401, 3599999, 3600000):
            assert hours_to_seconds(hours_exact(s)) == s

    def test_minutes_float_roundtrip_bijection(self):
        """Every whole break second in [0, 24 h] round-trips through minutes float."""
        for s in range(0, 86401):
            assert minutes_to_seconds(float(Fraction(s, SECONDS_PER_MINUTE))) == s

    @pytest.mark.parametrize('value, expected_centi', [
        (0.0049, 0),
        (0.005, 1),
        (-0.0049, 0),
        (-0.005, -1),
        (1.005, 101),
        (1.155, 116),
        (2.675, 268),
        (10.125, 1013),
        (-10.125, -1013),
        (35.005, 3501),
        (40.005, 4001),
        (-40.005, -4001),
        (59.995, 6000),
    ])
    def test_statement_hours_single_rounding_no_bankers_leak(self, value, expected_centi):
        """Statement hours round once half-away-from-zero, never double-rounded and never half-to-even."""
        # Note: decimal string exact check on statement_hours_to_seconds & flex_service._hours
        assert statement_hours_to_seconds(value) == expected_centi * CENTI_HOUR
        assert flex_service._hours(value) == pytest.approx(expected_centi / 100.0, abs=1e-12)

    def test_single_rounding_ratio_across_denominators(self):
        """Exact rational division rounded once never suffers from intermediate 1-second rounding."""
        for den in range(2, 32):
            # pick numerator where num/den has exact fractional part 0.5 seconds near a centi boundary:
            # target = (k * 36 + 18) seconds = (k + 0.5) * 0.01 h -> 1/den below that must round DOWN
            num = (100 * 36 + 18) * den - 1  # strictly below 100.5 * 36
            expected = _oracle_round_half_away(Fraction(num, den) * 100 / SECONDS_PER_HOUR) / 100.0
            assert hours(ratio(num, den)) == expected
            # exactly at 100.5 * 36 must round UP (half away from zero)
            num_half = (100 * 36 + 18) * den
            assert hours(ratio(num_half, den)) == 1.01
            assert hours(ratio(-num_half, den)) == -1.01

    def test_dec31_half_day_rounds_half_away_on_odd_seconds(self):
        """Dec 31 half-day uses half-away-from-zero (not Python banker's round) even for odd-second targets."""
        # 2026-12-31 is a Thursday; Dec 2026 has 21 weekdays excluding Dec 24 (0), Dec 25/26 (holidays), Dec 31 (0.5)
        # Specifically: 20 full workdays + 1 half-day (Dec 31).
        per_day_odd = hours_exact(28801)  # 8h 0m 1s -> half is 14400.5 s -> half-away = 14401 s (banker's gives 14400)
        dec_2026_sec = soll_sekunden_monat(2026, 12, per_day_odd)
        # Count full days via even-second baseline
        full_days = (soll_sekunden_monat(2026, 12, 8.0) - 14400) // 28800
        assert dec_2026_sec == full_days * 28801 + 14401


# ── Level C: Conservation Laws & Algebraic Invariants ─────────────────────────────────────────

class TestConservationAndInvariants:

    def test_fold_month_24_month_zero_drift_conservation(self):
        """Folding & removing entries across 24 consecutive months changes flex_monitor.current by 0 s."""
        rng = random.Random(20261206)
        state = {
            'soll_stunden_pro_tag': 8.0,
            'daily_records': {},
            'flex_free_days': {},
            'gleitzeit_saldo': {'total': 12.34, 'year': 2025, 'month': 12, 'key_date': '2025-12-31'},
        }
        year, month = 2026, 1
        for _ in range(24):
            first = date(year, month, 1)
            next_m = date(year + (month // 12), (month % 12) + 1, 1)
            day = first
            while day < next_m:
                if day.weekday() < 5 and day.isoformat() not in Config.BAYERN_FEIERTAGE and (day.month, day.day) != (12, 24):
                    roll = rng.random()
                    if roll < 0.7:
                        # odd-second entry
                        dur = rng.randint(25000, 37500)  # includes >10h cap days
                        start_s = 8 * 3600 + rng.randint(0, 1800)
                        end_s = start_s + dur + 1800
                        state['daily_records'][day.isoformat()] = [{
                            'id': f'{day.isoformat()}|1',
                            'datum': day.isoformat(),
                            'startTime': clock_text(start_s),
                            'endTime': clock_text(end_s),
                            'pauseMinutes': 30.0,
                            'totalStundenHeute': hours_exact(dur),
                            'remoteStundenHeute': hours_exact(dur),
                            'location': 'remote',
                        }]
                    elif roll < 0.85:
                        state['flex_free_days'][day.isoformat()] = 'flex_day'
                    else:
                        state['flex_free_days'][day.isoformat()] = 'leave'
                day += timedelta(days=1)

            after_month = next_m + timedelta(days=1)
            before = flex_monitor.compute(state, today=after_month)['exact_seconds']['current']
            flex_monitor.fold_month(state, year, month)
            prefix = f'{year}-{month:02d}-'
            state['daily_records'] = {k: v for k, v in state['daily_records'].items() if not k.startswith(prefix)}
            after = flex_monitor.compute(state, today=after_month)['exact_seconds']['current']
            assert after == before, f'drift in {year}-{month:02d}: before={before}, after={after}'

            year, month = next_m.year, next_m.month

    def test_mixed_entry_18s_snap_vs_19s_preserved_cliff(self):
        """By 1.3.1/1.3.2 rule: remote within 18 s of net snaps to exact net; 19 s office stays distinct."""
        snap_e = {
            'startTime': '08:00:00', 'endTime': '16:30:00', 'pauseMinutes': 30.0,
            'totalStundenHeute': hours_exact(28800), 'remoteStundenHeute': hours_exact(28782), 'location': 'mixed',
        }
        assert entry_net_seconds(snap_e) == 28800
        assert entry_remote_seconds(snap_e) == 28800

        keep_e = dict(snap_e, remoteStundenHeute=hours_exact(28781))  # 19 s office
        assert entry_remote_seconds(keep_e) == 28781

        # Legacy entry WITHOUT location still snaps rounded 7.83 -> exact 7:50 (28200 s)
        legacy = {
            'startTime': '08:00',
            'endTime': '16:20',
            'pauseMinutes': 30.0,
            'totalStundenHeute': 7.83,
            'remoteStundenHeute': 7.83,
        }
        assert entry_net_seconds(legacy) == 28200
        assert entry_remote_seconds(legacy) == 28200

    def test_add_delete_invertibility_via_api(self, client):
        """Adding an odd-second entry then deleting it returns exact identical totals and flex balance."""
        before = client.get('/api/state').get_json()
        resp = client.post('/api/protokoll', json={
            'datum': '2026-03-10', 'start': '08:06:17', 'end': '17:21:42',
            'pause': '45:30', 'location': 'mixed', 'remote': '4:15:18',
        })
        assert resp.status_code == 200
        mid = resp.get_json()['state']
        entry_id = mid['daily_records']['2026-03-10'][0]['id']
        del_resp = client.delete(f'/api/delete/{entry_id}')
        assert del_resp.status_code == 200
        after = del_resp.get_json()['state']
        assert after['current_month_data'] == before['current_month_data']
        assert after['daily_records'] == before['daily_records']

    def test_permutation_invariance_history_and_daily_entries(self):
        """Permuting daily entries or history rows produces identical totals and ratings."""
        rng = random.Random(42)
        history = [
            {'monat': 'Januar', 'jahr': 2026, 'quartal': 'Q1/2026', 'individuelle_quote': 40.0,
             'soll_stunden_gesamt': 160.0, 'max_remote_stunden': 64.0,
             'ist_remote_stunden_laufend': hours_exact(230417), 'ist_arbeitszeit_laufend': 160.0},
            {'monat': 'Februar', 'jahr': 2026, 'quartal': 'Q1/2026', 'individuelle_quote': 40.0,
             'soll_stunden_gesamt': 160.0, 'max_remote_stunden': 64.0,
             'ist_remote_stunden_laufend': hours_exact(230417), 'ist_arbeitszeit_laufend': 160.0},
            {'monat': 'März', 'jahr': 2026, 'quartal': 'Q1/2026', 'individuelle_quote': 40.0,
             'soll_stunden_gesamt': 176.0, 'max_remote_stunden': 70.4,
             'ist_remote_stunden_laufend': hours_exact(253400), 'ist_arbeitszeit_laufend': 176.0},
        ]
        baseline = final_report.build_final_report(history)
        for _ in range(10):
            shuffled = list(history)
            rng.shuffle(shuffled)
            assert final_report.build_final_report(shuffled) == baseline


# ── Level D: Statutory Break Monotonicity & latest_end Optimality ─────────────────────────────

class TestBreakAndLatestEndProofs:

    def test_statement_break_monotonicity_and_bounds(self):
        """Exhaustively prove net(work) is non-decreasing in work, break in [0,45], monotonic in gap/longest."""
        for gap in (0, 5, 15, 30, 44, 45, 60, 120):
            for longest in (0, 300, 360, 361, 500):
                prev_net = -1
                for work in range(0, 961):
                    b = statement_break_minutes(work, gap, min(longest, work))
                    assert 0 <= b <= 45
                    net = work - b
                    assert net >= prev_net, f'net decreased at work={work}, gap={gap}, longest={longest}'
                    prev_net = net
                    if gap > 0:
                        assert b <= statement_break_minutes(work, gap - 1, min(longest, work))
                    if work > 360 and min(longest, work) <= 360:
                        assert net >= 360
                    if work > 570 and min(longest, work) <= 360 and gap == 0:
                        assert net >= 540

    def test_assign_statement_breaks_nested_spans_gap(self):
        """Nested/overlapping spans must compute union gaps using running max_end, not previous end."""
        # (08:00-14:00 = 360 min), nested (09:00-10:00 = 60 min), then (15:00-17:00 = 120 min)
        # Real gap between union [08:00..14:00] and [15:00..17:00] is 60 min (NOT 15:00 - 10:00 = 300 min!)
        # Wait: work = 540 min (9 h), required = 30 min, gap = 60 min -> deduction = 0.
        # Now with gap = 15 min: (08:00-14:00), (09:00-10:00), (14:15-16:15):
        # work = 540 min, required = 30, real gap = 15 -> deduction MUST be 15 min (buggy code saw 14:15-10:00 = 255 -> 0!)
        breaks = assign_statement_breaks([('08:00', '14:00'), ('09:00', '10:00'), ('14:15', '16:15')])
        assert sum(breaks) == 15.0
        assert breaks[0] == 15.0 and breaks[1] == 0.0 and breaks[2] == 0.0

    def test_calculate_net_hours_pause_warning_uses_whole_seconds(self):
        """Pause warning threshold matches net_seconds (whole seconds), matching Android."""
        assert calculate_net_hours('08:00', '14:00', 29.995)['pause_warning'] is None   # 1799.7 s -> 1800 s
        assert calculate_net_hours('08:00', '14:00', 29 + 59 / 60)['pause_warning'] is not None  # 1799 s

    def test_latest_end_optimality(self):
        """When latest_end < 20:00, net(start..latest_end) <= limit and +1 min exceeds limit."""
        for start in ('07:30', '08:00', '08:06:17'):
            start_s = 7 * 3600 + 30 * 60 if start == '07:30' else (8 * 3600 if start == '08:00' else 8 * 3600 + 6 * 60 + 17)
            for net_sec in (0, 3600, 6 * 3600, 6 * 3600 + 18, 8 * 3600, 9 * 3600, 9 * 3600 + 59, 10 * 3600):
                end_txt = flex_monitor.latest_end(start, Fraction(net_sec, SECONDS_PER_HOUR))
                assert end_txt is not None
                if end_txt == '20:00':
                    continue
                parts = [int(p) for p in end_txt.split(':')]
                end_s = parts[0] * 3600 + parts[1] * 60 + (parts[2] if len(parts) == 3 else 0)
                gross_min = (end_s - start_s) // 60
                limit_min = math.floor((Fraction(net_sec) + 18) / 60)
                assert gross_min - statement_break_minutes(gross_min) <= limit_min
                if end_s + 60 <= 20 * 3600:
                    assert (gross_min + 1) - statement_break_minutes(gross_min + 1) > limit_min


# ── Level E: Flextime Monitor & Plan Solver Proofs ────────────────────────────────────────────

class TestFlexMonitorMathProofs:

    def _state(self, total, key, month, year=2026, records=None, free=None, per_day=8.0):
        return {
            'soll_stunden_pro_tag': per_day,
            'daily_records': records or {},
            'flex_free_days': free or {},
            'gleitzeit_saldo': {'total': total, 'year': year, 'month': month, 'key_date': key},
        }

    def test_dec31_half_day_flex_days_reachability(self):
        """Taking Dec 31 (4 h half-day) off saves 4 h, NOT 8 h."""
        # Only Dec 31 (Thursday, 4 h target) is open; balance = 45 h -> need 5 h -> 1 half-day leaves 41 h -> impossible!
        m1 = flex_monitor.compute(self._state(45.0, '2026-12-30', 12), today=date(2026, 12, 31))
        assert m1['plan']['flex_days']['possible'] is False

        # Balance = 43 h -> need 3 h -> taking Dec 31 (4 h) leaves 39.0 h -> possible!
        m2 = flex_monitor.compute(self._state(43.0, '2026-12-30', 12), today=date(2026, 12, 31))
        assert m2['plan']['flex_days'] == {'need': 3.0, 'days': 1, 'possible': True, 'end_balance': 39.0}

        # Dec 30 (8 h) + Dec 31 (4 h) open, balance = 50 h -> need 10 h -> both days save 12 h -> end_balance 38.0 h!
        m3 = flex_monitor.compute(self._state(50.0, '2026-12-29', 12), today=date(2026, 12, 30))
        assert m3['plan']['flex_days'] == {'need': 10.0, 'days': 2, 'possible': True, 'end_balance': 38.0}

    def test_negative_need_and_reachable_at_statement_resolution(self):
        """Negative balance thresholds (need and reachable) both obey 0.01 h statement resolution."""
        # current = -41 h (entered negative), planned flex_day makes no difference; test 1 open day with 2 h room_up
        # 2026-03-31 is the only open workday -> room_up = 10 h - 8 h = 2 h = 7200 s.
        # Make current = -42 h - 12 s (-151212 s): need = 7212 s, at statement res 7200 s <= 7200 s -> reachable = True!
        st = self._state(-42.0, '2026-03-29', 3, records={
            '2026-03-30': [{'id': '1', 'datum': '2026-03-30', 'startTime': '08:00:12', 'endTime': '16:30:00',
                            'pauseMinutes': 30.0, 'totalStundenHeute': hours_exact(28800 - 12), 'remoteStundenHeute': 0.0}]
        })
        m = flex_monitor.compute(st, today=date(2026, 3, 31))
        assert m['negative']['reachable'] is True

        # Now 18 s over room_up: need = 7218 s -> shows 2.01 h > 2.00 h -> reachable = False!
        st2 = self._state(-42.0, '2026-03-29', 3, records={
            '2026-03-30': [{'id': '1', 'datum': '2026-03-30', 'startTime': '08:00:18', 'endTime': '16:30:00',
                            'pauseMinutes': 30.0, 'totalStundenHeute': hours_exact(28800 - 18), 'remoteStundenHeute': 0.0}]
        })
        m2 = flex_monitor.compute(st2, today=date(2026, 3, 31))
        assert m2['negative']['reachable'] is False

    def test_plan_ends_exactly_at_limit_when_unsaturated(self):
        """Whenever open days do not saturate at 0 h or 10 h, plan ends at exactly 40.00 h."""
        for balance in (25.33, 33.47, 40.0, 42.19, 47.83):
            m = flex_monitor.compute(self._state(balance, '2026-03-01', 3), today=date(2026, 3, 2))
            assert m['plan']['reachable'] is True
            assert m['plan']['end_balance'] == 40.0


# ── Level F: Quota, Quarter-Close & Final Report Consistency ──────────────────────────────────

class TestQuotaAndFinalReportProofs:

    def test_tight_from_90_percent_exact_across_limits(self):
        """FinalReport.rate agrees with exact integer inequality 10 * R > 9 * L across 1..5000 centi-hours."""
        for L in range(1, 5001, 7):
            limit_h = L / 100.0
            boundary = (9 * L) // 10
            for R in (max(0, boundary - 1), boundary, boundary + 1, L, L + 1):
                remote_h = R / 100.0
                expected = (final_report.EXCEEDED if R > L
                            else (final_report.TIGHT if 10 * R > 9 * L else final_report.GOOD))
                assert final_report.rate(remote_h, limit_h) == expected, f'R={R}, L={L}'

    def test_max_remote_stunden_matches_whole_second_rounding(self, tmp_path):
        """max_remote_stunden is rounded to whole seconds like Android TimeExact.scale."""
        svc = StateService(str(tmp_path / 'state.json'))
        state = svc.get_initial_state()
        state['view_year'] = 2026
        state['view_month'] = 'März'
        state['soll_stunden_pro_tag'] = 7.3
        state['individuelle_quote_prozent'] = 43.3
        svc.recalc_monthly_totals(state)
        soll_s = soll_sekunden_monat(2026, 3, 7.3)
        expected_sec = _oracle_round_half_away(Fraction(soll_s) * Fraction(433, 1000))
        assert state['current_month_data']['max_remote_stunden'] == hours_exact(expected_sec)

    def test_quarterly_adjustment_works_beyond_2030(self, client):
        """Closing March 2031 adjusts the quota just like Android (does not silently stop after 2030)."""
        st = client.get('/api/state').get_json()
        st['individuelle_quote_prozent'] = 50.0
        st['view_year'] = 2031
        st['view_month'] = 'März'
        st['monatliche_historie'] = [
            {'monat': 'Januar', 'jahr': 2031, 'quartal': 'Q1/2031', 'individuelle_quote': 50.0,
             'soll_stunden_gesamt': 168.0, 'max_remote_stunden': 84.0,
             'ist_remote_stunden_laufend': 90.0, 'ist_arbeitszeit_laufend': 168.0},
            {'monat': 'Februar', 'jahr': 2031, 'quartal': 'Q1/2031', 'individuelle_quote': 50.0,
             'soll_stunden_gesamt': 160.0, 'max_remote_stunden': 80.0,
             'ist_remote_stunden_laufend': 90.0, 'ist_arbeitszeit_laufend': 160.0},
        ]
        st['daily_records'] = {
            '2031-03-03': [{'id': 'm1', 'datum': '2031-03-03', 'startTime': '08:00', 'endTime': '16:30',
                            'pauseMinutes': 30.0, 'remoteStundenHeute': 8.0, 'totalStundenHeute': 8.0, 'location': 'remote'}]
        }
        client.post('/api/restore', json=st)
        client.post('/api/view/month', json={'month': 'März', 'year': 2031})
        res = client.post('/api/month/switch', json={}).get_json()
        assert res['success'] is True
        # Total remote = 188 h, total max = 84 + 80 + (21*8*0.5=84) = 248 h -> under quota -> +10% -> 60%
        assert res['state']['individuelle_quote_prozent'] == 60.0


# ── Level G: Calendar, Holidays & ISO Week Boundaries ─────────────────────────────────────────

class TestCalendarAndHolidays:

    def test_easter_and_bavarian_holidays_2025_2030(self):
        expected_easter = {
            2025: date(2025, 4, 20), 2026: date(2026, 4, 5), 2027: date(2027, 3, 28),
            2028: date(2028, 4, 16), 2029: date(2029, 4, 1), 2030: date(2030, 4, 21),
        }
        for year, d in expected_easter.items():
            assert easter_sunday(year) == d
            hols = bavarian_holidays(year)
            assert len(hols) == 13
            for h in hols:
                assert h.isoformat() in Config.BAYERN_FEIERTAGE

    def test_leap_year_2028_february_target(self):
        # Feb 2028 has 29 days: Feb 1 (Tue) .. Feb 29 (Tue) -> 21 weekdays, 0 Bavarian holidays -> 168 h
        assert soll_sekunden_monat(2028, 2, 8.0) == 21 * 8 * 3600

    def test_iso_week_year_rollover_in_month_analysis(self):
        # 2025-12-29 is Monday of ISO week 2026-W01
        st = {'soll_stunden_pro_tag': 8.0, 'daily_records': {
            '2025-12-29': [{'id': '1', 'datum': '2025-12-29', 'startTime': '08:00', 'endTime': '16:30',
                            'pauseMinutes': 30.0, 'totalStundenHeute': 8.0, 'remoteStundenHeute': 8.0}]
        }}
        res = flex_analysis.analyze_month(st, 2025, 12, today=date(2025, 12, 31))
        assert (2026, 1) in {(w['year'], w['week']) for w in res['weeks']}


# ── Level H: Strict Cross-Platform Parser Matrix (Python + JS) ────────────────────────────────

PARSER_BREAK_MATRIX = [
    ('0', 0), ('30', 1800), ('45,5', 2730), ('45.5', 2730), ('0,5', 30), ('.5', 30), (',5', 30),
    ('45:30', 2730), ('29:59', 1799), ('1:00:30', 3630), ('999:59', 59999),
    ('+30', None), ('-5', None), ('5.', None), ('1e2', None),
    ('1_000', None), ('45:60', None), ('٤٥', None), ('', None), ('abc', None),
]

PARSER_HOURS_MATRIX = [
    ('0', 0), ('4', 14400), ('4,25', 15300), ('4.25', 15300), ('0,5', 1800), ('.5', 1800), (',5', 1800),
    ('4:15', 15300), ('4:15:18', 15318), ('0:00:01', 1),
    ('+4', None), ('-1', None), ('4.', None), ('1e1', None),
    ('1_0', None), ('4:60', None), ('100:00', None), ('٤', None), ('', None),
]


class TestStrictParserMatrix:

    @pytest.mark.parametrize('text, expected_sec', PARSER_BREAK_MATRIX)
    def test_python_break_parser(self, text, expected_sec):
        if expected_sec is None:
            with pytest.raises(ValueError):
                parse_break_minutes(text)
        else:
            assert minutes_to_seconds(parse_break_minutes(text)) == expected_sec

    @pytest.mark.parametrize('text, expected_sec', PARSER_HOURS_MATRIX)
    def test_python_hours_parser(self, text, expected_sec):
        if expected_sec is None:
            with pytest.raises(ValueError):
                parse_hours_input(text)
        else:
            assert hours_to_seconds(parse_hours_input(text)) == expected_sec

    @pytest.mark.skipif(shutil.which('node') is None, reason='node not installed')
    def test_js_parser_matches_python_matrix(self):
        from tests.test_deep_diff_fixes import _function, _js
        js = _js()
        fns = '\n'.join(_function(js, n) for n in ('hoursToSeconds', 'breakSeconds', 'hoursInputSeconds', 'clockSeconds', 'entryNetSeconds', 'entryRemoteSeconds'))
        script = f"""
{fns}
const brk = {json.dumps([t for t, _ in PARSER_BREAK_MATRIX])}.map(t => breakSeconds(t));
const hrs = {json.dumps([t for t, _ in PARSER_HOURS_MATRIX])}.map(t => hoursInputSeconds(t));
const mixedSnap = entryRemoteSeconds({{
    startTime: '08:00:00', endTime: '16:30:00', pauseMinutes: 30,
    totalStundenHeute: 8, remoteStundenHeute: 28782/3600, location: 'mixed'
}});
const mixedKeep = entryRemoteSeconds({{
    startTime: '08:00:00', endTime: '16:30:00', pauseMinutes: 30,
    totalStundenHeute: 8, remoteStundenHeute: 28781/3600, location: 'mixed'
}});
console.log(JSON.stringify({{brk, hrs, mixedSnap, mixedKeep}}));
"""
        out = json.loads(subprocess.run(['node', '-'], input=script, capture_output=True, text=True, check=True).stdout)
        assert out['brk'] == [s for _, s in PARSER_BREAK_MATRIX]
        assert out['hrs'] == [s for _, s in PARSER_HOURS_MATRIX]
        assert out['mixedSnap'] == 28800 and out['mixedKeep'] == 28781


# ── Level A: Cross-Platform Differential Parity Snapshot ──────────────────────────────────────

def build_cross_platform_snapshot():
    """Deterministic mathematical snapshot compared verbatim against Android DeepMathParityTest."""
    snap = {}

    # 1. Statement hours & rounding traps
    snap['statement_seconds'] = {
        str(v): statement_hours_to_seconds(v)
        for v in (0.0, 0.0049, 0.005, -0.0049, -0.005, 1.005, 10.125, -10.125, 41.5, -0.01)
    }

    # 2. All 36 remainders of centiHours around 8 h and -8 h
    snap['centi_pos_8h'] = [at_statement_resolution(28800 + r) // CENTI_HOUR for r in range(36)]
    snap['centi_neg_8h'] = [at_statement_resolution(-28800 - r) // CENTI_HOUR for r in range(36)]

    # 3. Dec 31 odd-second target + Leap year 2028 Feb + 2026 monthly targets
    snap['soll_seconds'] = {
        '2026-03_8h': soll_sekunden_monat(2026, 3, 8.0),
        '2026-12_8h': soll_sekunden_monat(2026, 12, 8.0),
        '2026-12_odd': soll_sekunden_monat(2026, 12, hours_exact(28801)),
        '2028-02_8h': soll_sekunden_monat(2028, 2, 8.0),
    }

    # 4. Mixed entry 18 s snap vs 19 s preserved cliff
    mixed_snap = {
        'startTime': '08:00:00', 'endTime': '16:30:00', 'pauseMinutes': 30.0,
        'totalStundenHeute': hours_exact(28800), 'remoteStundenHeute': hours_exact(28782), 'location': 'mixed',
    }
    mixed_keep = dict(mixed_snap, remoteStundenHeute=hours_exact(28781))
    snap['mixed_cliff'] = {
        'snap_18s': entry_remote_seconds(mixed_snap),
        'keep_19s': entry_remote_seconds(mixed_keep),
    }

    # 5. Nested statement breaks
    snap['nested_breaks'] = assign_statement_breaks([('08:00', '14:00'), ('09:00', '10:00'), ('14:15', '16:15')])

    # 6. Pause warning boundary (29.995 min vs 29:59)
    snap['pause_warn'] = {
        '29_995': calculate_net_hours('08:00', '14:00', 29.995)['pause_warning'] is not None,
        '29_59': calculate_net_hours('08:00', '14:00', 29 + 59 / 60)['pause_warning'] is not None,
    }

    # 7. latest_end vectors
    snap['latest_end'] = {
        '08:00_8h': flex_monitor.latest_end('08:00', 8.0),
        '08:06:17_8h': flex_monitor.latest_end('08:06:17', 8.0),
        '08:00_6h18s': flex_monitor.latest_end('08:00', Fraction(6 * 3600 + 18, 3600)),
        '08:00_9h': flex_monitor.latest_end('08:00', 9.0),
    }

    # 8. Dec 31 half-day flex_days scenarios
    def _mon(total, key, td, records=None):
        st = {'soll_stunden_pro_tag': 8.0, 'daily_records': records or {}, 'flex_free_days': {},
              'gleitzeit_saldo': {'total': total, 'year': td.year, 'month': td.month, 'key_date': key}}
        return flex_monitor.compute(st, today=td)

    snap['dec31_flex_days'] = {
        '45h_only_dec31': _mon(45.0, '2026-12-30', date(2026, 12, 31))['plan']['flex_days'],
        '43h_only_dec31': _mon(43.0, '2026-12-30', date(2026, 12, 31))['plan']['flex_days'],
        '50h_dec30_31': _mon(50.0, '2026-12-29', date(2026, 12, 30))['plan']['flex_days'],
    }

    # 9. Negative reachable cliffs (12 s vs 18 s over 2 h room_up)
    m_neg_ok = _mon(-42.0, '2026-03-29', date(2026, 3, 31), {
        '2026-03-30': [{'id': '1', 'datum': '2026-03-30', 'startTime': '08:00:12', 'endTime': '16:30:00',
                        'pauseMinutes': 30.0, 'totalStundenHeute': hours_exact(28800 - 12), 'remoteStundenHeute': 0.0}]
    })
    m_neg_fail = _mon(-42.0, '2026-03-29', date(2026, 3, 31), {
        '2026-03-30': [{'id': '1', 'datum': '2026-03-30', 'startTime': '08:00:18', 'endTime': '16:30:00',
                        'pauseMinutes': 30.0, 'totalStundenHeute': hours_exact(28800 - 18), 'remoteStundenHeute': 0.0}]
    })
    snap['negative_cliffs'] = {
        'over_12s': m_neg_ok['negative'],
        'over_18s': m_neg_fail['negative'],
    }

    # 10. Final report quarter flex_change + ratings
    hist = [
        {'monat': 'Januar', 'jahr': 2026, 'quartal': 'Q1/2026', 'individuelle_quote': 40.0,
         'soll_stunden_gesamt': 160.0, 'max_remote_stunden': 64.0,
         'ist_remote_stunden_laufend': 57.6, 'ist_arbeitszeit_laufend': 160.0},
        {'monat': 'Februar', 'jahr': 2026, 'quartal': 'Q1/2026', 'individuelle_quote': 40.0,
         'soll_stunden_gesamt': 160.0, 'max_remote_stunden': 64.0,
         'ist_remote_stunden_laufend': 57.61, 'ist_arbeitszeit_laufend': 160.0},
        {'monat': 'März', 'jahr': 2026, 'quartal': 'Q1/2026', 'individuelle_quote': 40.0,
         'soll_stunden_gesamt': 176.0, 'max_remote_stunden': 70.4,
         'ist_remote_stunden_laufend': 63.36, 'ist_arbeitszeit_laufend': 176.0},
    ]
    flex_ser = [
        {'jahr': 2026, 'monat': 1, 'aktuell': 1.004, 'gesamt': 10.125},
        {'jahr': 2026, 'monat': 2, 'aktuell': 1.004, 'gesamt': 11.13},
        {'jahr': 2026, 'monat': 3, 'aktuell': 1.004, 'gesamt': 12.13},
    ]
    rep = final_report.build_final_report(hist, flex_ser)
    q = rep['quarters'][0]
    snap['final_report'] = {
        'rating': q['rating'],
        'flex_change': q['flex_change'],
        'flex_end': q['flex_end'],
        'months_over': q['months_over'],
    }

    # 11. Parser matrix + Bavarian holidays 2025-2030
    snap['parser_break'] = {t: (minutes_to_seconds(parse_break_minutes(t)) if s is not None else None)
                            for t, s in PARSER_BREAK_MATRIX}
    snap['parser_hours'] = {t: (hours_to_seconds(parse_hours_input(t)) if s is not None else None)
                            for t, s in PARSER_HOURS_MATRIX}
    snap['holidays_2025_2030'] = list(Config.BAYERN_FEIERTAGE)
    return snap


def test_cross_platform_parity_snapshot():
    snap = build_cross_platform_snapshot()
    assert snap['final_report']['rating'] == 'tight'
    assert snap['final_report']['flex_change'] == 3.0
    out = os.environ.get('RW_MATH_PARITY_OUT')
    if out:
        with open(out, 'w', encoding='utf-8') as f:
            json.dump(snap, f, ensure_ascii=False, indent=2, sort_keys=True)
