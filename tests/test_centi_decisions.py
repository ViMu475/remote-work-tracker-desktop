"""Limit decisions at statement resolution (desktop 1.3.1, "like SAP: 2 decimals").

Every limit decision (over/exceeded/within, warning/error, traffic light, quota adjustment at the quarter close)
compares the values as the statement shows them: exact seconds rounded half away from zero to 0.01 h (36 s).
So a value 12 s or 17 s above a limit shows the limit and is not over it, 18 s (0.005 h) rounds up and is over.
Sums stay exact; only the decisions use the rounded values, so the screen and the rating always agree.

All values are invented.
"""
import json
import shutil
import subprocess
from datetime import date

import pytest

from services import dashboard, flex_monitor, flex_service
from services.final_report import EXCEEDED, GOOD, TIGHT, build_final_report, is_over_quota, rate
from services.flex_analysis import advice
from services.timeexact import exceeds, falls_below
from tests.test_deep_diff_fixes import AT_LIMIT, _close_quarter, _function, _js

S = 1 / 3600                                   # one second in hours

# (seconds above the limit, over?)
ABOVE = [(0, False), (12, False), (17, False), (18, True), (36, True)]
# (seconds below the negative limit, below?)
BELOW = [(0, False), (12, False), (17, False), (18, True), (36, True)]


class TestHelpers:
    @pytest.mark.parametrize('extra, over', ABOVE)
    def test_exceeds(self, extra, over):
        assert exceeds(144000 + extra, 144000) is over

    @pytest.mark.parametrize('extra, below', BELOW)
    def test_falls_below(self, extra, below):
        assert falls_below(-144000 - extra, -144000) is below

    def test_both_sides_rounded(self):
        # 69.375 h limit shows 69.38; remote 69.38 h is 18 s above it, but both show 69.38
        assert exceeds(round(69.38 * 3600), round(69.375 * 3600)) is False
        assert exceeds(round(69.39 * 3600), round(69.375 * 3600)) is True


# ── 1. quota ───────────────────────────────────────────────────────────────────────────────────────────────

class TestQuota:
    @pytest.mark.parametrize('extra, over', ABOVE)
    def test_month_over_quota(self, extra, over):
        assert is_over_quota({'ist_remote_stunden_laufend': 64 + extra * S, 'max_remote_stunden': 64.0}) is over

    def test_example_of_the_decision(self):
        assert is_over_quota({'ist_remote_stunden_laufend': 69.38, 'max_remote_stunden': 69.375}) is False
        assert is_over_quota({'ist_remote_stunden_laufend': 69.39, 'max_remote_stunden': 69.375}) is True

    @pytest.mark.parametrize('extra, over', ABOVE)
    def test_rating_exceeded(self, extra, over):
        assert (rate(64 + extra * S, 64.0) == EXCEEDED) is over
        assert rate(64 + extra * S, 64.0) in ((EXCEEDED,) if over else (TIGHT,))

    @pytest.mark.parametrize('extra, tight', ABOVE)
    def test_rating_tight(self, extra, tight):
        # 90 % of 64 h = 57.6 h
        assert rate(57.6 + extra * S, 64.0) == (TIGHT if tight else GOOD)

    @pytest.mark.parametrize('extra, over', ABOVE)
    def test_history_row_flag(self, extra, over):
        month = {'monat': 'Mai', 'jahr': 2029, 'ist_remote_stunden_laufend': 64 + extra * S, 'max_remote_stunden': 64.0,
                 'soll_stunden_gesamt': 160.0, 'ist_arbeitszeit_laufend': 160.0, 'individuelle_quote': 40.0}
        q = build_final_report([month])['quarters'][0]
        assert q['months'][0]['over'] is over and q['months_over'] == (1 if over else 0)

    @pytest.mark.parametrize('extra, status', [(0, 'warn'), (12, 'warn'), (17, 'warn'), (18, 'err'), (36, 'err')])
    def test_dashboard_traffic_light_at_the_limit(self, extra, status):
        q = dashboard.quota({'soll_stunden_gesamt': 160, 'ist_remote_stunden_laufend': 64 + extra * S,
                             'max_remote_stunden': 64, 'individuelle_quote': 40}, 40)
        assert q['status'] == status

    @pytest.mark.parametrize('extra, status', [(0, 'ok'), (12, 'ok'), (17, 'ok'), (18, 'warn'), (36, 'warn')])
    def test_dashboard_warn_margin(self, extra, status):
        # 10 h room: remote 54 h of 64 h is still ok; it turns yellow when the shown room is below 10.00 h
        q = dashboard.quota({'soll_stunden_gesamt': 160, 'ist_remote_stunden_laufend': 54 + extra * S,
                             'max_remote_stunden': 64, 'individuelle_quote': 40}, 40)
        assert q['status'] == status


class TestQuarterClose:
    @pytest.mark.parametrize('extra, critical', [(12, False), (17, False), (18, True), (36, True)])
    def test_quarter_close_at_statement_resolution(self, app, extra, critical):
        msg, quota, rating = _close_quarter(app, (60.0, 60.0), AT_LIMIT, 60.0, extra=extra)
        if critical:
            assert msg.startswith('KRITISCH') and quota == 50.0 and rating == EXCEEDED
        else:
            assert msg.startswith('EINGEHALTEN') and quota == 60.0 and rating != EXCEEDED     # report agrees


# ── 2. flextime thresholds ─────────────────────────────────────────────────────────────────────────────────

class TestFlexStatus:
    @pytest.mark.parametrize('base, extra, expected', [
        (40, 0, flex_service.YELLOW_POS), (40, 12, flex_service.YELLOW_POS), (40, 17, flex_service.YELLOW_POS),
        (40, 18, flex_service.RED_POS), (40, 36, flex_service.RED_POS),
        (35, 12, flex_service.OK), (35, 17, flex_service.OK), (35, 18, flex_service.YELLOW_POS),
        (-40, -12, flex_service.OK), (-40, -17, flex_service.OK), (-40, -18, flex_service.YELLOW_NEG),
        (-60, -12, flex_service.YELLOW_NEG), (-60, -18, flex_service.RED_NEG), (-60, -36, flex_service.RED_NEG),
    ])
    def test_traffic_light(self, base, extra, expected):
        assert flex_service.status(base + extra * S) == expected


def carried_state(total, carried_seconds, key='2029-06-28'):
    return {'soll_stunden_pro_tag': 8.0, 'daily_records': {},
            'gleitzeit_saldo': {'total': total, 'year': 2029, 'month': 6, 'key_date': key,
                                'carried': carried_seconds * S, 'carried_until': key}}


TODAY = date(2029, 6, 29)           # the last working day of June 2029 is still open


class TestFlexMonitor:
    @pytest.mark.parametrize('extra, over', ABOVE)
    def test_inform_supervisor(self, extra, over):
        m = flex_monitor.compute(carried_state(40.0, extra), today=TODAY)
        assert m['notify']['required'] is over
        assert m['status'] == (flex_service.RED_POS if over else flex_service.YELLOW_POS)
        assert (m['plan']['flex_days'] is not None) is over

    @pytest.mark.parametrize('extra, over', ABOVE)
    def test_cap(self, extra, over):
        m = flex_monitor.compute(carried_state(60.0, extra), today=TODAY)
        assert (m['cap_info'] is not None) is over

    @pytest.mark.parametrize('extra, below', BELOW)
    def test_negative(self, extra, below):
        m = flex_monitor.compute(carried_state(-40.0, -extra), today=TODAY)
        assert (m['negative'] is not None) is below

    @pytest.mark.parametrize('end, over', [(40.0, False), (40.01, True)])
    def test_previous_month_over(self, end, over):
        # the series keeps 2 decimals, so the month end is already at statement resolution
        st = carried_state(10.0, 0, key='2029-07-03')
        st['gleitzeit_verlauf'] = [{'jahr': 2029, 'monat': 6, 'vorperiode': 0.0, 'aktuell': 0.0, 'gesamt': end}]
        st['gleitzeit_saldo'].update({'year': 2029, 'month': 7})
        m = flex_monitor.compute(st, today=date(2029, 7, 4))
        prev = m['notify']['previous_over']
        assert (prev is not None) is over

    def test_plan_reachable_at_statement_resolution(self):
        # 12 s above the limit at the end of the plan still shows 40.00: reachable
        m = flex_monitor.compute(carried_state(40.0, 12), today=TODAY)
        assert m['plan']['reachable'] is True


class TestFlexAdvice:
    @staticmethod
    def codes(balance):
        entries = [{'jahr': 2029, 'monat': 5, 'vorperiode': balance, 'aktuell': 0.0, 'gesamt': balance}]
        result = advice({'soll_stunden_pro_tag': 8.0}, today=date(2029, 6, 4), entries=entries)
        return {item['code'] for item in result['items']}, result['status']

    @pytest.mark.parametrize('extra, over', ABOVE)
    def test_over_the_limit(self, extra, over):
        codes, status = self.codes(40 + extra * S)
        assert ('approval' in codes) is over and ('reduce' in codes) is over and ('near_limit' in codes) is not over
        assert status == (flex_service.RED_POS if over else flex_service.YELLOW_POS)

    @pytest.mark.parametrize('extra, over', ABOVE)
    def test_cap_cut(self, extra, over):
        codes, _ = self.codes(60 + extra * S)
        assert ('cap_cut' in codes) is over

    @pytest.mark.parametrize('extra, below', BELOW)
    def test_negative(self, extra, below):
        codes, _ = self.codes(-40 - extra * S)
        assert ('check_missing' in codes) is below


# ── 3. front end equals the server ────────────────────────────────────────────────────────────────────────

def _node(script):
    return subprocess.run(['node', '-'], input=script, capture_output=True, text=True, encoding='utf-8', check=True).stdout.strip()


@pytest.mark.skipif(shutil.which('node') is None, reason='node not installed')
class TestFrontEnd:
    @pytest.mark.parametrize('remote, limit', [(64 + e * S, 64.0) for e, _ in ABOVE]
                             + [(69.38, 69.375), (69.39, 69.375), (64.004, 64.0), (64.005, 64.0), (0.0, 0.0)])
    def test_is_over_quota_equals_the_server(self, remote, limit):
        m = {'ist_remote_stunden_laufend': remote, 'max_remote_stunden': limit}
        js = _js()
        script = (_function(js, 'hoursToSeconds') + _function(js, 'centiHours') + _function(js, 'isOverQuota')
                  + f'\nconsole.log(isOverQuota({json.dumps(m)}));')
        assert _node(script) == ('true' if is_over_quota(m) else 'false')

    @pytest.mark.parametrize('hours_value', [64.0, 64 + 17 * S, 64 + 18 * S, -40 - 17 * S, -40 - 18 * S, 0.005, -0.005])
    def test_centi_hours_half_away_from_zero(self, hours_value):
        from services.timeexact import at_statement_resolution, hours_to_seconds
        js = _js()
        out = _node(_function(js, 'hoursToSeconds') + _function(js, 'centiHours') + f'\nconsole.log(centiHours({hours_value!r}));')
        assert int(out) == at_statement_resolution(hours_to_seconds(hours_value)) // 36

    def test_other_quota_lights_use_centi_values(self):
        js = _js()
        assert 'centiHours(' in _function(js, 'isOverQuota')
        assert 'centiHours(' in _function(js, 'drawRemoteChart')
