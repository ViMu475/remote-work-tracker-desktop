"""Exact calculation to the second (release 1.3.1).

Times are entered as HH:MM, so every duration is a whole number of seconds. Hours as floats are not exact
(7:50 = 7.8333... h); rounding them to 2 decimals before adding up loses up to 18 s per value. All sums and
balances are computed in whole seconds; only the numbers handed out are rounded.

All values are invented. June 2029 has 21 working days and no public holiday.
"""
import json
from datetime import date, datetime

import pytest

from services import dashboard, flex_monitor, history_service
from services.calculation import berechne_soll_stunden_monat, calculate_net_hours
from services.final_report import build_final_report, is_over_quota
from services.flex_analysis import advice, analyze_month, workdays
from services.state_service import StateService
from services.statement_import import clean_flex_balance, review_sessions
from services.timeexact import (
    clock_to_seconds, entry_net_seconds, entry_remote_seconds, hours, hours_exact, hours_to_seconds,
    minutes_to_seconds, rounded, span_seconds, statement_hours_to_seconds,
)

NET_7_50 = 7 + 50 / 60                         # 08:00-16:20 with 30 min break
JUNE = [d.isoformat() for d in workdays(date(2029, 6, 1), date(2029, 6, 30))]


def entry(day, start='08:00', end='16:20', pause=30, net=None, remote=None, **extra):
    net = calculate_net_hours(start, end, pause)['net'] if net is None else net
    e = {'id': f'{day}|{start}', 'datum': day, 'startTime': start, 'endTime': end, 'pauseMinutes': pause,
         'totalStundenHeute': net, 'remoteStundenHeute': net if remote is None else remote, 'location': 'remote'}
    e.update(extra)
    return e


def month_state(days, **entry_args):
    return {'soll_stunden_pro_tag': 8.0, 'individuelle_quote_prozent': 40.0,
            'daily_records': {d: [entry(d, **entry_args)] for d in days}}


# ── the helpers ─────────────────────────────────────────────────────────────────────────────────────────────

class TestHelpers:
    def test_minute_fractions_are_whole_seconds(self):
        assert hours_to_seconds(NET_7_50) == 28200
        assert hours_exact(28200) == NET_7_50
        assert hours(28200) == 7.83 and hours(28200, 4) == 7.8333

    @pytest.mark.parametrize('value, seconds', [(41.5, 149400), (-0.01, -36), (0.01, 36), (0, 0), (-12.34, -44424),
                                                (7.83, 28188)])
    def test_statement_hours_with_two_decimals_convert_exactly(self, value, seconds):
        assert statement_hours_to_seconds(value) == seconds
        assert hours(seconds) == value

    @pytest.mark.parametrize('seconds, shown', [(18, 0.01), (17, 0.0), (-18, -0.01), (-17, -0.0), (54, 0.02), (90, 0.03)])
    def test_output_rounds_half_away_from_zero_on_the_exact_value(self, seconds, shown):
        assert hours(seconds) == shown

    @pytest.mark.parametrize('value', [None, True, 'x', float('nan'), float('inf'), [], {}])
    def test_no_number_is_the_default(self, value):
        assert hours_to_seconds(value) == 0 and hours_to_seconds(value, default=None) is None

    def test_numeric_text_only_where_allowed(self):
        assert hours_to_seconds('7.5') == 0 and hours_to_seconds('7.5', allow_str=True) == 27000

    def test_clock_and_midnight(self):
        assert clock_to_seconds('23:59') == 86340 and clock_to_seconds('24:00') is None
        assert clock_to_seconds('7:50') is None and clock_to_seconds(None) is None
        assert span_seconds('22:00', '06:10') == 8 * 3600 + 600
        assert span_seconds('00:00', '23:59') == 86340

    def test_minutes_and_rounding(self):
        assert minutes_to_seconds(30) == 1800 and minutes_to_seconds(0.5) == 30
        assert rounded(1 / 3 * 100) == 33.33


# ── net hours of one entry ──────────────────────────────────────────────────────────────────────────────────

class TestNetHours:
    def test_minute_fraction_day(self):
        r = calculate_net_hours('08:00', '16:20', 30)
        assert (r['net_seconds'], r['gross_seconds']) == (28200, 30000)
        assert hours_to_seconds(r['net']) == 28200

    def test_over_midnight(self):
        r = calculate_net_hours('22:00', '06:10', 30)
        assert r['net_seconds'] == 7 * 3600 + 40 * 60

    @pytest.mark.parametrize('start, end, pause, warn', [
        ('08:00', '14:00', 0, True), ('08:00', '13:59', 0, False), ('08:00', '17:00', 30, True),
        ('08:00', '17:00', 45, False), ('08:00', '14:00', 29.99, True), ('08:00', '14:00', 30, False)])
    def test_break_rules_are_decided_on_the_exact_time(self, start, end, pause, warn):
        assert (calculate_net_hours(start, end, pause)['pause_warning'] is not None) is warn

    def test_old_entry_stored_rounded_uses_its_times(self):
        old = entry('2029-06-01', net=7.83, remote=7.83)             # older versions stored 2 decimals
        assert (entry_net_seconds(old), entry_remote_seconds(old)) == (28200, 28200)

    def test_entry_without_times_uses_its_hours(self):
        assert entry_net_seconds({'totalStundenHeute': 7.83}) == 28188

    def test_hours_that_differ_from_the_times_stay_the_authority(self):
        e = entry('2029-06-01', net=6.0, remote=2.5)
        assert (entry_net_seconds(e), entry_remote_seconds(e)) == (21600, 9000)

    def test_mixed_remote_hours(self):
        e = entry('2029-06-01', remote=3 + 20 / 60)
        assert (entry_net_seconds(e), entry_remote_seconds(e)) == (28200, 12000)


# ── drift: sums over many days and months ───────────────────────────────────────────────────────────────────

class TestMonthAnalysis:
    # The month analysis takes each day at statement resolution (0.01 h, like the time system credits it);
    # weeks and totals are exact sums of these values, so the columns add up (deep differential test 1.3.1).
    def test_three_days_add_up_exactly(self):
        a = analyze_month(month_state(JUNE[:3]), 2029, 6, today=date(2029, 6, 5))
        assert a['totals']['net'] == 23.49                       # 3 x 7.83 as the statement credits them
        assert [w['net'] for w in a['weeks']] == [7.83, 15.66]                 # Friday, then Monday + Tuesday
        assert a['totals']['delta_calc'] == -0.51
        assert a['totals']['avg_net'] == 7.83

    def test_all_31_days_of_a_month(self):
        days = [f'2029-07-{d:02d}' for d in range(1, 32)]                  # weekends included
        a = analyze_month(month_state(days), 2029, 7, today=date(2029, 8, 1))
        assert a['totals']['net'] == 242.73                                   # 31 x 7.83 (statement resolution)
        assert a['totals']['non_working_days'] == 9

    def test_whole_month_of_working_days(self):
        assert len(JUNE) == 21
        a = analyze_month(month_state(JUNE), 2029, 6, today=date(2029, 7, 10))
        t = a['totals']
        assert (t['net'], t['remote'], t['soll'], t['delta_calc']) == (164.43, 164.43, 168.0, -3.57)   # 21 x 7.83
        assert a['totals']['net_seconds'] == 21 * 28188
        assert a['days'][-1]['balance'] == -3.57

    def test_difference_to_the_statement_is_exact(self):
        st = month_state(JUNE)
        st['gleitzeit_verlauf'] = [{'jahr': 2029, 'monat': 6, 'vorperiode': 10.0, 'aktuell': -3.57, 'gesamt': 6.43}]
        assert analyze_month(st, 2029, 6, today=date(2029, 7, 10))['difference'] == 0.0

    def test_running_balance_from_the_rows_at_statement_resolution(self):
        a = analyze_month(month_state(JUNE[:3]), 2029, 6, today=date(2029, 6, 5))
        assert [r['balance'] for r in a['days']] == [-0.17, -0.34, -0.51]


class TestStateTotals:
    def test_month_totals_of_31_days(self, tmp_path):
        st = month_state(JUNE)
        st.update({'view_month': 'Juni', 'view_year': 2029, 'aktuelles_jahr': 2029, 'current_quartal': 'Q2/2029',
                   'current_month_data': {}})
        StateService(str(tmp_path / 's.json')).recalc_monthly_totals(st)
        cmd = st['current_month_data']
        assert (cmd['ist_arbeitszeit_laufend'], cmd['ist_remote_stunden_laufend']) == (164.5, 164.5)
        assert hours_to_seconds(st['quartal_data']['quartal_gesamt']) == 21 * 28200

    def test_old_state_file_with_rounded_hours_loads(self, tmp_path):
        st = month_state(JUNE)
        for d in JUNE:                                           # stored like an older version: 2 decimals
            st['daily_records'][d][0].update(totalStundenHeute=7.83, remoteStundenHeute=7.83)
        st.update({'view_month': 'Juni', 'view_year': 2029, 'monatliche_historie': [], 'current_month_data': {}})
        path = tmp_path / 'tracker_state.json'
        path.write_text(json.dumps(st), encoding='utf-8')
        loaded = StateService(str(path)).load_state()
        assert loaded['daily_records'][JUNE[0]][0]['totalStundenHeute'] == 7.83      # format kept
        assert loaded['current_month_data']['ist_arbeitszeit_laufend'] == 164.5     # was 164.43

    def test_target_with_a_fraction_per_day(self):
        assert berechne_soll_stunden_monat(2029, 6, 7.8) == 163.8                    # float sum: 163.79999999999998


class TestHistoryAndQuarter:
    def test_month_record_and_quarter_from_seconds(self):
        st = month_state(JUNE, remote=3 + 20 / 60)
        rec = history_service.build_month_record(st, 'Juni', 2029)
        assert (rec['ist_arbeitszeit_laufend'], rec['ist_remote_stunden_laufend']) == (164.5, 70.0)
        assert rec['tatsaechliche_remote_quote'] == pytest.approx(70.0 / 168.0 * 100)

    def test_quarter_of_three_months(self):
        months = [{'monat': m, 'jahr': 2029, 'quartal': 'Q2/2029', 'soll_stunden_gesamt': 160.0,
                   'ist_remote_stunden_laufend': NET_7_50 * 7, 'ist_arbeitszeit_laufend': NET_7_50 * 20,
                   'max_remote_stunden': 64.0, 'individuelle_quote': 40.0} for m in ('April', 'Mai', 'Juni')]
        summary = history_service.update_quarter_summary(months, 'Q2/2029')
        assert hours_to_seconds(summary['gesamt_ist_arbeitszeit']) == 3 * 20 * 28200
        report = build_final_report(months)
        assert report['quarters'][0]['gesamt'] == 470.0 and report['overall']['remote'] == 164.5

    def test_over_quota_is_decided_at_statement_resolution(self):
        # one minute (0.02 h) over is over; 12 s over still shows 64.00 (tests/test_centi_decisions.py)
        assert is_over_quota({'ist_remote_stunden_laufend': 64 + 1 / 60, 'max_remote_stunden': 64.0}) is True
        assert is_over_quota({'ist_remote_stunden_laufend': 64 + 12 / 3600, 'max_remote_stunden': 64.0}) is False
        assert is_over_quota({'ist_remote_stunden_laufend': 64.0, 'max_remote_stunden': 64.0}) is False


# ── flextime balance over months ────────────────────────────────────────────────────────────────────────────

def saldo_state(total, key, records, **saldo):
    return {'soll_stunden_pro_tag': 8.0, 'daily_records': records,
            'gleitzeit_saldo': dict({'total': total, 'year': int(key[:4]), 'month': int(key[5:7]), 'key_date': key}, **saldo)}


DAYS_Q2 = ((4, '2029-04-10'), (5, '2029-05-15'), (6, '2029-06-12'))        # Tuesdays


class TestFlexBalance:
    def test_balance_after_the_statement_is_exact(self):
        days = ['2029-06-04', '2029-06-05', '2029-06-06']
        st = saldo_state(10.0, '2029-06-01', {d: [entry(d)] for d in days})
        m = flex_monitor.compute(st, today=date(2029, 6, 7))
        assert m['current'] == 9.5 and m['since_statement'] == -0.5
        assert [c['delta'] for c in m['changes']] == [-0.17, -0.17, -0.17]

    def test_trend_point_at_the_statement_is_the_statement(self):
        days = ['2029-06-04', '2029-06-05', '2029-06-06']
        st = saldo_state(10.0, '2029-06-01', {d: [entry(d)] for d in days})
        st['flex_monitor'] = flex_monitor.compute(st, today=date(2029, 6, 7))
        points = dashboard.flex_trend(st, st['flex_monitor'])
        assert points[0] == {'date': '2029-06-01', 'value': 10.0}                # was 10.01 (rounded deltas)
        assert [p['value'] for p in points[1:4]] == [9.83, 9.67, 9.5]

    def test_closing_three_months_carries_exactly(self):
        # every month one day of 8:50 net after the key date: +50 min each month
        st = saldo_state(20.0, '2029-03-30', {})
        for month, day in DAYS_Q2:
            st['daily_records'] = {day: [entry(day, end='17:20')]}
            flex_monitor.fold_month(st, 2029, month)
        assert hours_to_seconds(st['gleitzeit_saldo']['carried']) == 3 * 3000          # was 2.49 h (3 x 0.83)
        m = flex_monitor.compute(dict(st, daily_records={}), today=date(2029, 7, 2))
        assert m['current'] == 22.5 and m['carried'] == 2.5

    def test_negative_balance_over_months(self):
        st = saldo_state(-0.01, '2029-03-30', {})
        for month, day in DAYS_Q2:
            st['daily_records'] = {day: [entry(day, end='15:40')]}           # 7:10 net: -50 min
            flex_monitor.fold_month(st, 2029, month)
        m = flex_monitor.compute(dict(st, daily_records={}), today=date(2029, 7, 2))
        assert (m['carried'], m['current']) == (-2.5, -2.51)

    def test_latest_end_never_exceeds_the_limit(self):
        # 0.01 h (36 s) of room on the last open day: leaving one minute later would pass the limit
        st = saldo_state(39.99, '2029-06-28', {})
        m = flex_monitor.compute(st, today=date(2029, 6, 29))
        day = m['plan']['days'][0]
        assert day['max_net'] == 8.01 and day['latest_end'] == '16:30'          # was 16:31
        assert m['plan']['end_balance'] == 40.0

    def test_statement_rounding_is_no_correction(self):
        # the statement credits 7.83 h for a day of 7:50 (it shows 2 decimals): 12 s are no correction
        d = '2029-06-04'
        st = saldo_state(10.0, '2029-06-08', {d: [entry(d, edited=True, source='pdf_import')]}, credited={d: 7.83})
        assert flex_monitor.compute(st, today=date(2029, 6, 11))['corrections'] == 0.0


class TestStatementImport:
    def test_two_decimal_values_stay_as_given(self):
        flex = clean_flex_balance({'previous': 41.5, 'current': -0.01, 'total': 41.49, 'year': 2029, 'month': 6})
        assert (flex['previous'], flex['current'], flex['total']) == (41.5, -0.01, 41.49)

    def test_carried_hours_are_not_rounded(self):
        flex = clean_flex_balance({'total': 1.0, 'carried': 2.5 + 1 / 60, 'carried_until': '2029-06-30'})
        assert hours_to_seconds(flex['carried']) == 9060

    def test_summary_of_a_month_is_exact(self):
        sessions = [{'date': d, 'start_time': '08:00', 'end_time': '16:20', 'is_remote': i % 2 == 0}
                    for i, d in enumerate(JUNE)]
        _, _, summary = review_sessions(2029, 6, sessions, today=datetime(2029, 7, 1))
        assert (summary['net_hours'], summary['remote_hours']) == (164.5, 86.17)


class TestAdvice:
    def test_flex_days_and_shorter_days_from_exact_hours(self):
        series = [{'jahr': 2029, 'monat': 6, 'gesamt': 41.5, 'aktuell': 1.0, 'monat_name': 'Juni'}]
        a = advice({'soll_stunden_pro_tag': 8.0}, today=date(2029, 7, 2), entries=series)
        codes = {i['code']: i['params'] for i in a['items']}
        assert codes['flex_days']['rest'] == 3.5 and codes['flex_days']['full_days'] == 1
        assert codes['shorter_days']['per_day'] == round(11.5 / codes['shorter_days']['workdays'], 2)


class TestSavedFormat:
    def test_carried_survives_the_json_file_exactly(self):
        st = saldo_state(20.0, '2029-03-30', {})
        for month, day in DAYS_Q2:
            st['daily_records'] = {day: [entry(day, end='17:21')]}           # +51 min each month
            flex_monitor.fold_month(st, 2029, month)
        again = json.loads(json.dumps(st))
        assert isinstance(again['gleitzeit_saldo']['carried'], float)        # same field, same type as before
        assert hours_to_seconds(again['gleitzeit_saldo']['carried']) == 3 * 51 * 60

    def test_carried_rounded_by_an_older_version_still_counts(self):
        st = saldo_state(20.0, '2029-03-30', {}, carried=2.49, carried_until='2029-06-30')
        assert flex_monitor.compute(st, today=date(2029, 7, 2))['current'] == 22.49

    def test_entries_keep_their_fields(self):
        e = entry('2029-06-01')
        assert set(e) == {'id', 'datum', 'startTime', 'endTime', 'pauseMinutes', 'totalStundenHeute',
                          'remoteStundenHeute', 'location'}
        assert isinstance(e['totalStundenHeute'], float)

    def test_monitor_without_exact_values_still_draws_the_trend(self):
        days = ['2029-06-04', '2029-06-05', '2029-06-06']
        st = saldo_state(10.0, '2029-06-01', {d: [entry(d)] for d in days})
        m = flex_monitor.compute(st, today=date(2029, 6, 7))
        m.pop('exact_seconds')                                              # stored by 1.3.0
        assert dashboard.flex_trend(st, m)[-1]['value'] == 9.5

    # 18 s tolerance (half of 0.01 h): 41 s of room are no minute, 42 s are one
    @pytest.mark.parametrize('net, end', [(8.01, '16:30'), (8 + 41 / 3600, '16:30'), (8 + 42 / 3600, '16:31'),
                                          (8 + 59 / 3600, '16:31'), (8 + 1 / 60, '16:31'),
                                          (0.0, '08:00'), (-1.0, '08:00')])
    def test_latest_end_cuts_part_minutes(self, net, end):
        assert flex_monitor.latest_end('08:00', net) == end


class TestBackupRestore:
    def test_restored_balance_keeps_the_exact_carried_hours(self, client):
        carried = 2.5 + 1 / 60
        backup = client.get('/api/state').get_json()
        backup['gleitzeit_saldo'] = {'total': 10.0, 'year': 2026, 'month': 2, 'key_date': '2026-02-27',
                                     'carried': carried, 'carried_until': '2026-02-28'}
        assert client.post('/api/restore', json=backup).get_json()['success'] is True
        saldo = client.get('/api/state').get_json()['gleitzeit_saldo']
        assert hours_to_seconds(saldo['carried']) == 9060


class TestCsvExport:
    """The CSV shows hours rounded to 2 decimals (decided on the exact seconds), never raw float noise."""

    def _line(self, client, day):
        text = client.get('/api/export/daily_csv').data.decode('utf-8-sig')
        return next(row for row in text.splitlines() if row.startswith(day)).split(',')

    def test_minute_fraction_is_written_with_two_decimals(self, client):
        res = client.post('/api/protokoll', json={'datum': '2026-03-10', 'start': '08:00', 'end': '16:20',
                                                  'pause': '30', 'location': 'remote', 'remote': ''})
        assert res.get_json()['success']
        row = self._line(client, '2026-03-10')
        assert row[4] == '7.83' and row[5] == '7.83'          # 7 h 50 min, not 7.833333333333333

    def test_office_day_keeps_zero_remote(self, client):
        res = client.post('/api/protokoll', json={'datum': '2026-03-11', 'start': '08:00', 'end': '16:20',
                                                  'pause': '30', 'location': 'office', 'remote': ''})
        assert res.get_json()['success']
        row = self._line(client, '2026-03-11')
        assert row[4] == '0.00' and row[5] == '7.83'
