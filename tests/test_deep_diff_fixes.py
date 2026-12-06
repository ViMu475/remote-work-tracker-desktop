"""Findings of the deep differential test of 1.3.1 (desktop), each with its scenario and edge cases.

All values are invented.
"""
import json
import re
import shutil
import subprocess
from datetime import date
from fractions import Fraction

import pytest

import routes.api as api_module
from services import flex_monitor
from services.calculation import assign_statement_breaks, statement_break_minutes
from services.final_report import EXCEEDED, build_final_report
from services.flex_analysis import analyze_month
from services.history_service import build_month_record
from services.statement_check import check


def _min(clock):
    return int(clock[:2]) * 60 + int(clock[3:])


def _clock(minutes):
    return f'{minutes // 60:02d}:{minutes % 60:02d}'


# ── A: latest time to leave ────────────────────────────────────────────────────────────────────────────────

def saldo_state(total, key):
    return {'soll_stunden_pro_tag': 8.0, 'daily_records': {},
            'gleitzeit_saldo': {'previous': total, 'current': 0.0, 'total': total,
                                'year': int(key[:4]), 'month': int(key[5:7]), 'key_date': key}}


class TestLatestEnd:
    def test_plan_day_of_nine_hours_leaves_at_17_45(self):
        m = flex_monitor.compute(saldo_state(19.04, '2030-08-31'), today=date(2030, 9, 2))
        day = m['plan']['days'][0]
        assert (day['max_net'], day['start'], day['latest_end']) == (9.0, '08:00', '17:45')      # was 17:29

    @pytest.mark.parametrize('seconds, end', [
        (9 * 3600 - 7, '17:45'),          # 8.9981 h: shown as 9.00 h
        (9 * 3600 - 18, '17:45'),         # exactly half of 0.01 h below: still the full minute
        (9 * 3600 - 19, '17:29'),         # more than 18 s missing: one minute less (break jump at 9:30 gross)
        (41, '08:00'), (42, '08:01'),
        (8 * 3600 + 41, '16:30'),
        (8 * 3600 + 42, '16:31'),         # 42 s + 18 s tolerance = one more minute
        (0, '08:00'), (-3600, '08:00'),
    ])
    def test_tolerance_of_half_a_hundredth(self, seconds, end):
        assert flex_monitor.latest_end('08:00', Fraction(seconds, 3600)) == end

    @pytest.mark.parametrize('total', [19.04, 19.03, 25.13, 30.5, 33.33, 36.01, 38.97, 39.99, 20.0, 31.07])
    def test_leaving_at_latest_end_gives_the_displayed_net(self, total):
        m = flex_monitor.compute(saldo_state(total, '2030-08-31'), today=date(2030, 9, 2))
        for day in m['plan']['days']:
            if day['latest_end'] is None or day['latest_end'] == '20:00':
                continue
            gross = _min(day['latest_end']) - _min(day['start'])
            net = gross - statement_break_minutes(gross)
            assert abs(net * 60 - round(day['max_net'] * 3600)) <= 60, (total, day)


# ── B: flex-month analysis at statement resolution ─────────────────────────────────────────────────────────

def _entry(d, start, end, pause, total, remote=None):
    return {'id': f'{d}|{start}', 'datum': d, 'startTime': start, 'endTime': end, 'pauseMinutes': pause,
            'totalStundenHeute': total, 'remoteStundenHeute': total if remote is None else remote, 'location': 'remote'}


MARCH = ['2029-03-05', '2029-03-06', '2029-03-07']


def _march_state(days=MARCH, end='15:50', aktuell=None):
    net = (_min(end) - 8 * 60) / 60
    st = {'soll_stunden_pro_tag': 8.0, 'daily_records': {d: [_entry(d, '08:00', end, 0, net)] for d in days}}
    if aktuell is not None:
        st['gleitzeit_verlauf'] = [{'jahr': 2029, 'monat': 3, 'vorperiode': 0.0, 'aktuell': aktuell, 'gesamt': aktuell}]
    return st


class TestFlexMonthAtStatementResolution:
    def test_columns_add_up_and_agree_with_the_statement(self):
        soll = analyze_month(_march_state(), 2029, 3, today=date(2029, 4, 10))['totals']['soll']
        aktuell = round(3 * 7.83 - soll, 2)
        a = analyze_month(_march_state(aktuell=aktuell), 2029, 3, today=date(2029, 4, 10))
        assert [r['net'] for r in a['days'] if r['entries']] == [7.83, 7.83, 7.83]
        assert [w['net'] for w in a['weeks'] if w['net']] == [23.49]
        assert (a['totals']['net'], a['totals']['remote']) == (23.49, 23.49)          # was 23.5
        assert a['totals']['delta_calc'] == aktuell
        assert a['difference'] == 0.0                                                   # was -0.01
        assert a['days'][-1]['balance'] == a['totals']['delta_calc']

    def test_weeks_and_total_are_sums_of_the_rows(self):
        days = [f'2029-03-{d:02d}' for d in (1, 2, 5, 6, 7, 8, 9, 12, 13)]
        a = analyze_month(_march_state(days, end='16:07'), 2029, 3, today=date(2029, 3, 13))   # 8:07 = 8.1166.. h
        rows = sum(round(r['net'] * 100) for r in a['days'])
        assert round(a['totals']['net'] * 100) == rows == 9 * 812
        assert sum(round(w['net'] * 100) for w in a['weeks']) == rows
        assert round(a['totals']['remote'] * 100) == rows

    @pytest.mark.parametrize('end, shown', [('08:01', 0.02), ('08:03', 0.05), ('15:50', 7.83), ('16:10', 8.17)])
    def test_half_away_from_zero_per_day(self, end, shown):
        a = analyze_month(_march_state(['2029-03-05'], end=end), 2029, 3, today=date(2029, 3, 5))
        row = next(r for r in a['days'] if r['entries'])
        assert row['net'] == a['totals']['net'] == shown          # 1 min = 0.0166.. h, 3 min = 0.05 h

    def test_cross_check_values_of_the_android_app(self):
        a = analyze_month(_march_state(aktuell=-144.51), 2029, 3, today=date(2029, 4, 10))
        t = a['totals']
        assert (t['net'], t['remote'], t['soll'], t['delta_calc'], t['avg_net']) == (23.49, 23.49, 168.0, -144.51, 7.83)
        assert a['difference'] == 0.0 and t['days_worked'] == 3

    def test_short_days_and_the_average(self):
        st = {'soll_stunden_pro_tag': 8.0, 'daily_records': {
            '2029-03-05': [_entry('2029-03-05', '08:00', '08:03', 0, 3 / 60)],
            '2029-03-06': [_entry('2029-03-06', '08:00', '08:01', 0, 1 / 60)]}}
        t = analyze_month(st, 2029, 3, today=date(2029, 4, 10))['totals']
        assert (t['net'], t['avg_net'], t['days_worked']) == (0.07, 0.04, 2)          # 0.05 + 0.02, mean 0.035

    def test_a_day_of_seconds_shows_zero_and_is_no_worked_day(self):
        d = '2029-03-05'
        st = {'soll_stunden_pro_tag': 8.0, 'daily_records': {
            d: [_entry(d, None, None, 0, 17 / 3600)], '2029-03-06': [_entry('2029-03-06', '08:00', '15:50', 0, 470 / 60)]}}
        a = analyze_month(st, 2029, 3, today=date(2029, 4, 10))
        assert next(r for r in a['days'] if r['datum'] == d)['net'] == 0.0
        assert (a['totals']['days_worked'], a['totals']['avg_net'], a['totals']['net']) == (1, 7.83, 7.83)

    def test_long_day_flag_uses_the_exact_time(self):
        d = '2029-03-05'
        st = {'soll_stunden_pro_tag': 8.0, 'daily_records': {d: [_entry(d, None, None, 0, 10 + 10 / 3600)]}}
        row = next(r for r in analyze_month(st, 2029, 3, today=date(2029, 4, 10))['days'] if r['datum'] == d)
        assert row['net'] == 10.0 and 'long_day' in row['flags']                      # 10 h 10 s: above 10 h

    def test_other_totals_stay_exact(self):
        from services.history_service import month_entry_seconds
        remote, net = month_entry_seconds(_march_state(), 'März', 2029)
        assert net == 3 * 470 * 60


# ── C: quarter close ───────────────────────────────────────────────────────────────────────────────────────

def _month_entries(year, month, minutes_per_day, days=12, extra_remote_seconds=0):
    recs = {}
    for n in range(1, days + 1):
        d = f'{year}-{month:02d}-{n:02d}'
        remote = minutes_per_day / 60 + (extra_remote_seconds / 3600 if n == days else 0)
        worked = minutes_per_day + (1 if extra_remote_seconds and n == days else 0)     # remote below the net time
        recs[d] = [_entry(d, '08:00', _clock(8 * 60 + worked), 0, worked / 60, remote)]
    return recs


def _close_quarter(app, quotas, minutes, state_quota, extra=0):
    """Jan and Feb 2025 in the history, March in the daily records; closes March (Q1/2025)."""
    names = ['Januar', 'Februar', 'März']
    history = []
    for i in range(2):
        tmp = {'soll_stunden_pro_tag': 8.0, 'individuelle_quote_prozent': quotas[i],
               'daily_records': _month_entries(2025, i + 1, minutes[i])}
        history.append(build_month_record(tmp, names[i], 2025, quote=quotas[i]))
    svc = api_module.state_service
    st = svc.load_state()
    st.update({'soll_stunden_pro_tag': 8.0, 'individuelle_quote_prozent': state_quota, 'monatliche_historie': history,
               'daily_records': _month_entries(2025, 3, minutes[2], extra_remote_seconds=extra),
               'aktueller_monat': 'März', 'aktuelles_jahr': 2025, 'view_month': 'März', 'view_year': 2025,
               'current_quartal': 'Q1/2025'})
    st.pop('gleitzeit_saldo', None)
    st['gleitzeit_verlauf'] = []
    svc.save_state(st)
    client = app.test_client()
    data = client.post('/api/month/switch').get_json()
    assert data['success'] is True
    q1 = [m for m in data['state']['monatliche_historie'] if m.get('quartal') == 'Q1/2025']
    assert len(q1) == 3
    rating = build_final_report(q1)['quarters'][0]['rating']
    return data['quartal_msg'], data['state']['individuelle_quote_prozent'], rating


# Q1/2025 with 8 h/day: 168 + 160 + 168 h; 60 % = 100.8 / 96 / 100.8 h = 12 days of 8:24 / 8:00 / 8:24
AT_LIMIT = (504, 480, 504)


class TestQuarterClose:
    def test_exactly_at_the_limit_is_kept(self, app):
        msg, quota, rating = _close_quarter(app, (60.0, 60.0), AT_LIMIT, 60.0)
        assert msg.startswith('EINGEHALTEN') and quota == 60.0                 # was KRITISCH, 50 %
        assert rating != EXCEEDED

    def test_exactly_at_the_limit_raises_a_lower_quota(self, app):
        msg, quota, rating = _close_quarter(app, (50.0, 50.0), (420, 400, 420), 50.0)     # exactly 50 %
        assert msg.startswith('EINGEHALTEN') and quota == 60.0
        assert rating != EXCEEDED

    def test_one_second_over_is_kept(self, app):
        # decided at statement resolution (2 decimals): 1 s above the limit shows the limit and is kept
        msg, quota, rating = _close_quarter(app, (60.0, 60.0), AT_LIMIT, 60.0, extra=1)
        assert msg.startswith('EINGEHALTEN') and quota == 60.0
        assert rating != EXCEEDED

    def test_half_a_hundredth_over_is_critical(self, app):
        msg, quota, rating = _close_quarter(app, (60.0, 60.0), AT_LIMIT, 60.0, extra=18)
        assert msg.startswith('KRITISCH') and quota == 50.0
        assert rating == EXCEEDED

    def test_quota_changed_inside_the_quarter_uses_each_months_limit(self, app):
        # Jan/Feb at 60 %, March at 40 % but worked at 50 %: under 60 % of the quarter, over the months' limits
        msg, quota, rating = _close_quarter(app, (60.0, 60.0), (504, 480, 420), 40.0)
        assert msg.startswith('KRITISCH') and quota == 40.0                    # lowest quota
        assert rating == EXCEEDED

    def test_quota_changed_inside_the_quarter_kept(self, app):
        # Jan/Feb at 40 %, March at 60 % and worked at 60 %: over 40 % of the quarter, within the months' limits
        msg, quota, rating = _close_quarter(app, (40.0, 40.0), (336, 320, 504), 60.0)
        assert msg.startswith('EINGEHALTEN') and quota == 60.0
        assert rating != EXCEEDED


# ── D: front end compares whole seconds ────────────────────────────────────────────────────────────────────

def _js():
    with open('static/js/app.js', encoding='utf-8') as f:
        return f.read()


def _function(js, name):
    start = js.index(f'function {name}(')
    depth, i = 0, js.index('{', start)
    while True:
        depth += {'{': 1, '}': -1}.get(js[i], 0)
        if depth == 0:
            return js[start:i + 1]
        i += 1


class TestFrontEndSeconds:
    def test_is_over_quota_compares_at_statement_resolution(self):
        js = _function(_js(), 'isOverQuota') + _function(_js(), 'centiHours') + _function(_js(), 'hoursToSeconds')
        assert 'centiHours(m.ist_remote_stunden_laufend) > centiHours(m.max_remote_stunden)' in js
        assert 'Math.round(' in js and '3600' in js and '36' in js and 'toFixed' not in js

    @pytest.mark.skipif(shutil.which('node') is None, reason='node not installed')
    @pytest.mark.parametrize('remote, limit, over', [(69.38, 69.375, False), (69.39, 69.375, True),
                                                     (297.6, 496 * 0.6, False),
                                                     (64 + 1 / 3600, 64.0, False), (64 + 18 / 3600, 64.0, True),
                                                     (64.0, 64.0, False), (64.004, 64.0, False), (64.01, 64.0, True)])
    def test_is_over_quota_agrees_with_the_server(self, remote, limit, over):
        from services.final_report import is_over_quota
        m = {'ist_remote_stunden_laufend': remote, 'max_remote_stunden': limit}
        assert is_over_quota(m) is over
        script = (_function(_js(), 'hoursToSeconds') + _function(_js(), 'centiHours') + _function(_js(), 'isOverQuota')
                  + f'\nconsole.log(isOverQuota({json.dumps(m)}));')
        out = subprocess.run(['node', '-'], input=script, capture_output=True, text=True, encoding='utf-8', check=True).stdout.strip()
        assert out == ('true' if over else 'false')

    def test_entry_preview_starts_from_the_exact_balance(self):
        body = _function(_js(), 'flexAfterForm')
        assert re.search(r'exact_seconds\.current\s*/\s*3600', body)
        assert 'hoursToSeconds(' in _function(_js(), 'dayFlexContribution')

    @pytest.mark.skipif(shutil.which('node') is None, reason='node not installed')
    @pytest.mark.parametrize('exact, shown, after_s', [
        (35999, 10.0, 35999 + 28200 - 28800),      # 9.9997 h: the preview adds the 7:50 day to the exact value
        (-18, -0.01, -18 + 28200 - 28800),
    ])
    def test_entry_preview_equals_the_server_value(self, exact, shown, after_s):
        js = _js()
        values = {'input-date': '2029-06-12', 'input-start': '08:00', 'input-end': '15:50', 'input-pause': '0'}
        m = {'current': shown, 'limit': 40, 'max_credit': 10, 'counted_until': '2029-06-08', 'statement_month': '2029-06',
             'credited': {}, 'target_by_day': {'2029-06-12': 8.0}, 'exact_seconds': {'current': exact}}
        script = '\n'.join([
            f'const VALUES = {json.dumps(values)};',
            'const document = {getElementById: id => ({value: VALUES[id]})};',
            'let trackerState = {daily_records: {}}; let editingEntryId = null;',
            f'const flexMonitor = () => ({json.dumps(m)});',
            'const findRecordById = () => null;',
            *(_function(js, n) for n in ('hoursToSeconds', 'clockSeconds', 'breakSeconds', 'isPlainImport',
                                         'formNetHours', 'dayFlexContribution', 'flexAfterForm')),
            'const r = flexAfterForm(); console.log(Math.round(r.after * 3600));',
        ])
        out = subprocess.run(['node', '-'], input=script, capture_output=True, text=True, encoding='utf-8', check=True).stdout.strip()
        assert int(out) == after_s


# ── E: system messages like the Android app ────────────────────────────────────────────────────────────────

D = '2031-07-01'                 # a Tuesday


def _day(date_, planned=8.0):
    return {'date': date_, 'planned': planned, 'credited': None, 'hours': None, 'absences': [], 'incomplete': [],
            'unread_lines': 0}


def _s(date_, start, end):
    return {'date': date_, 'start_time': start, 'end_time': end, 'is_remote': True}


class TestSystemMessages:
    @pytest.mark.parametrize('text', [
        'Clock-out cannot be delimited', 'clockout cannot be delimited', 'CLOCK-OUT  CANNOT BE DELIMITED',
        'Gehen kann nicht abgegrenzt werden', 'Gehen nicht abgegrenzt', 'Gehen nicht abgrenzbar',
        'GEHEN   NICHT ABGEGRENZT 0,00 Hinweis',
    ])
    def test_clock_out_variants(self, text):
        f = check([_day('2031-07-05', planned=0.0)], [], [{'date': '2031-07-05', 'text': text}])
        assert [(x['code'], x['text_en']) for x in f] == [('SYSTEM_MESSAGE', text)]

    @pytest.mark.parametrize('text', ['Employee not at work', 'employee  not at work', 'Mitarbeiter nicht anwesend',
                                      'Mitarbeiterin nicht anwesend', 'MITARBEITERIN NICHT ANWESEND'])
    def test_not_at_work_variants(self, text):
        f = check([_day(D)], [_s(D, '08:00', '16:00')], [{'date': D, 'text': text}])
        assert ('SYSTEM_MESSAGE', text) in [(x['code'], x['text_en']) for x in f]

    @pytest.mark.parametrize('text', ['Mitarbeiterin nicht anwesend', 'Employee not at work'])
    def test_not_at_work_variants_on_a_day_off(self, text):
        assert check([_day('2031-07-05', planned=0.0)], [], [{'date': '2031-07-05', 'text': text}]) == []

    @pytest.mark.parametrize('text', ['Pair automatically delimited', 'pair  automatically delimited',
                                      'Paar automatisch abgegrenzt', 'PAAR AUTOMATISCH ABGEGRENZT'])
    def test_auto_delimited_variants(self, text):
        f = check([_day(D)], [_s(D, '08:00', '16:00')], [{'date': D, 'text': text}])
        assert [x['code'] for x in f] == ['AUTO_DELIMITED']

    @pytest.mark.parametrize('text', ['Mitarbeiter anwesend', 'Gehen abgegrenzt', 'clock out cannot be delimited'])
    def test_other_texts_are_no_finding(self, text):
        f = check([_day(D)], [_s(D, '08:00', '16:00')], [{'date': D, 'text': text}])
        assert f == []


# ── F: break never longer than the booking ─────────────────────────────────────────────────────────────────

def _back_to_back(start, lengths):
    out, t = [], _min(start)
    for n in lengths:
        out.append((_clock(t), _clock(t + n)))
        t += n
    return out


class TestBreakAssignment:
    def test_fourteen_short_bookings_spill_the_break(self):
        sessions = _back_to_back('07:00', [42] * 14)
        assert sessions[-1][1] == '16:48'
        pauses = assign_statement_breaks(sessions)
        assert pauses == [42.0, 3.0] + [0.0] * 12                                    # was [45, 0, ...]
        assert all(p <= 42 for p in pauses) and sum(pauses) == 45

    def test_spill_goes_to_the_next_longest_booking(self):
        pauses = assign_statement_breaks(_back_to_back('08:00', [20] + [25] * 15))      # 395 min: 30 min break
        assert pauses == [0.0, 25.0, 5.0] + [0.0] * 13

    def test_long_booking_carries_the_whole_break(self):
        assert assign_statement_breaks([('08:00', '12:00'), ('12:00', '16:30')]) == [0.0, 30.0]

    def test_ties_go_to_the_first_booking(self):
        assert assign_statement_breaks([('08:00', '12:00'), ('12:00', '16:00')]) == [30.0, 0.0]

    def test_no_net_below_zero_for_any_booking(self):
        sessions = _back_to_back('06:00', [10] * 60)                                 # 10 h in 10-min pieces
        pauses = assign_statement_breaks(sessions)
        assert pauses[:5] == [10.0] * 4 + [5.0] and sum(pauses) == 45
