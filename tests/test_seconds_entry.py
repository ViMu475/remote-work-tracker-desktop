"""Release 1.3.2: start/end with seconds, break as minutes or MM:SS, remote share as decimal hours or H:MM[:SS].

The vectors V1-V14 of the release (all values invented) through the pure functions and the real API routes.
Times without seconds are stored as before ('HH:MM'), so older data gives exactly the results of 1.3.1 (V12).
Dates are in March 2026 (the test suite freezes the date to 2026-03-15); 2026-03-09 to 03-13 are working days.
"""
import csv
import io
from datetime import date

import pytest

from services import flex_monitor
from services.calculation import calculate_net_hours, check_time_overlap, parse_clock, parse_hhmm
from services.flex_analysis import analyze_month
from services.report_service import ReportService
from services.timeexact import (
    canonical_clock, clock_text, clock_to_seconds, duration_text, entry_net_seconds, entry_remote_seconds, hours,
    hours_to_seconds, minutes_to_seconds, parse_break_minutes, parse_hours_input, span_seconds,
)

DAY = '2026-03-10'
DAY2 = '2026-03-11'
INVALID_TIMES = ['24:00', '12:60', '12:00:60', '8:00', '٠٨:٠٠', '12:00:', '08:05:5', ' 08:00', '08:00 ',
                 '24:00:00', '08:5', '0800', '08-00', '08:00:00:00', '', None, 480, '08:0a', '０８:００']


# ── pure functions ──────────────────────────────────────────────────────────────────────────────────────────

class TestClock:
    @pytest.mark.parametrize('text, seconds', [('00:00', 0), ('08:05', 29100), ('08:06:17', 29177),
                                               ('23:59:59', 86399), ('08:05:00', 29100), ('00:00:01', 1)])
    def test_valid_times_with_and_without_seconds(self, text, seconds):
        assert clock_to_seconds(text) == seconds
        assert parse_clock(text) == seconds

    @pytest.mark.parametrize('text', INVALID_TIMES)
    def test_invalid_times_are_rejected_v14(self, text):
        assert clock_to_seconds(text) is None
        assert canonical_clock(text) is None
        with pytest.raises(ValueError):
            parse_clock(text)

    @pytest.mark.parametrize('text, stored', [('08:05:00', '08:05'), ('08:05', '08:05'), ('08:06:17', '08:06:17'),
                                              ('00:00:00', '00:00'), ('23:59:59', '23:59:59')])
    def test_stored_form_drops_zero_seconds_v13(self, text, stored):
        assert canonical_clock(text) == stored

    def test_clock_text_and_duration_text(self):
        assert clock_text(29177) == '08:06:17' and clock_text(29100) == '08:05'
        assert duration_text(29725) == '8:15:25' and duration_text(0) == '0:00:00' and duration_text(-61) == '-0:01:01'

    def test_statement_times_stay_in_whole_minutes(self):
        assert parse_hhmm('08:05') == 485
        with pytest.raises(ValueError):
            parse_hhmm('08:06:17')

    def test_span_over_midnight_with_seconds(self):
        assert span_seconds('22:00:30', '06:00:15') == 28785


class TestBreakInput:
    @pytest.mark.parametrize('value, minutes', [('45:30', 45.5), ('45', 45.0), ('45,5', 45.5), ('45.5', 45.5),
                                                (45.5, 45.5), (30, 30.0), ('30:00', 30.0), ('0:00', 0.0),
                                                ('1:00:30', 60.5), (' 45:30 ', 45.5), ('120:00', 120.0),
                                                ('90:00', 90.0), ('999:59', 999 + 59 / 60), ('10:00:00', 600.0)])
    def test_minutes_and_mm_ss(self, value, minutes):
        assert parse_break_minutes(value) == minutes

    def test_mm_ss_is_exact_to_the_second_v11(self):
        assert parse_break_minutes('45:30') == 45.5 and minutes_to_seconds(45.5) == 2730
        assert minutes_to_seconds(parse_break_minutes('29:59')) == 1799
        assert minutes_to_seconds(parse_break_minutes('0:01')) == 1

    @pytest.mark.parametrize('value', ['45:60', '45:5', ':30', '45:', '1:60:00', '1:00:60', 'abc', '', '4,5,5',
                                       '٤٥', '45:3a', 'nan', 'inf', float('nan'), float('inf'), True, None, [],
                                       10 ** 400, '1:2:3:4', '1000:00', '100:00:00'])
    def test_invalid_breaks(self, value):
        with pytest.raises(ValueError):
            parse_break_minutes(value)


class TestHoursInput:
    @pytest.mark.parametrize('value, seconds', [('4,25', 15300), ('4.25', 15300), (4.25, 15300), ('4:15', 15300),
                                                ('4:15:18', 15318), ('4:00:00', 14400), ('0:00:01', 1), ('8', 28800)])
    def test_decimal_and_clock_forms(self, value, seconds):
        assert hours_to_seconds(parse_hours_input(value)) == seconds

    def test_clock_form_is_not_rounded(self):
        assert parse_hours_input('4:15:18') == 15318 / 3600 and parse_hours_input('4:15:18') != 4.26

    @pytest.mark.parametrize('value', ['4:60', '4:15:60', '4:1', 'x', '', ':15', '4,2,5', float('nan'), None, True,
                                       '100:00', '100:00:00'])
    def test_invalid_hours(self, value):
        with pytest.raises(ValueError):
            parse_hours_input(value)


class TestCalculationVectors:
    def test_v1(self):
        r = calculate_net_hours('08:06:17', '17:21:42', 60)
        assert (r['gross_seconds'], r['net_seconds']) == (33325, 29725)
        assert hours(r['net_seconds']) == 826 / 100 and duration_text(r['net_seconds']) == '8:15:25'
        assert r['pause_warning'] is None and r['pause_warning_en'] is None

    @pytest.mark.parametrize('start, end, net, iz', [('07:45:10', '12:00:40', 15330, 426 / 100),
                                                    ('12:30:05', '16:19:52', 13787, 383 / 100)])
    def test_v2_v3(self, start, end, net, iz):
        r = calculate_net_hours(start, end, 0)
        assert r['net_seconds'] == net and hours(net) == iz

    def test_v4_break_rule_to_the_second(self):
        assert calculate_net_hours('08:00:00', '14:00:00', 0)['pause_warning'] is not None
        assert calculate_net_hours('08:00:00', '13:59:59', 0)['pause_warning'] is None
        assert calculate_net_hours('08:00:00', '17:00:00', 30)['pause_warning'] is not None     # 9 h: 45 min
        assert calculate_net_hours('08:00:00', '16:59:59', 30)['pause_warning'] is None

    def test_v5_break_with_seconds(self):
        assert calculate_net_hours('08:00', '15:00', parse_break_minutes('29:59'))['pause_warning'] is not None
        assert calculate_net_hours('08:00', '15:00', parse_break_minutes('30:00'))['pause_warning'] is None

    def test_v6_over_midnight(self):
        r = calculate_net_hours('22:00:30', '06:00:15', parse_break_minutes('30:00'))
        assert (r['gross_seconds'], r['net_seconds']) == (28785, 26985) and hours(26985) == 750 / 100

    def test_v7_rounding_edge(self):
        assert calculate_net_hours('08:00:00', '16:30:18', 30)['net_seconds'] == 28818
        assert hours(28818) == 801 / 100
        assert hours(calculate_net_hours('08:00:00', '16:30:17', 30)['net_seconds']) == 800 / 100

    def test_invalid_time_raises(self):
        with pytest.raises(ValueError):
            calculate_net_hours('08:00:60', '16:00', 0)


class TestOverlapV10:
    @staticmethod
    def state(*entries):
        return {'daily_records': {DAY: [{'id': str(i), 'startTime': s, 'endTime': e} for i, (s, e) in enumerate(entries)]}}

    def test_end_equal_to_next_start_is_allowed(self):
        assert check_time_overlap(DAY, '12:00:00', '16:00', self.state(('08:00:00', '12:00:00'))) is None
        assert check_time_overlap(DAY, '08:00:00', '12:00:00', self.state(('12:00:00', '16:00'))) is None

    def test_one_second_of_overlap_is_an_error(self):
        assert check_time_overlap(DAY, '12:00', '16:00', self.state(('08:00', '12:00:01')))
        assert check_time_overlap(DAY, '07:00', '08:00:01', self.state(('08:00', '12:00')))

    def test_old_minute_entries_unchanged_v12(self):
        assert check_time_overlap(DAY, '12:00', '16:00', self.state(('08:00', '12:00'))) is None
        assert check_time_overlap(DAY, '11:59', '16:00', self.state(('08:00', '12:00')))
        assert check_time_overlap(DAY, '8:00', '16:00', self.state()) == 'Ungültiges Zeitformat'

    def test_over_midnight_with_seconds(self):
        assert check_time_overlap(DAY, '23:00', '23:30', self.state(('22:00:30', '06:00:15')))
        assert check_time_overlap(DAY, '21:00', '22:00:31', self.state(('22:00:30', '06:00:15')))
        assert check_time_overlap(DAY, '21:00', '22:00:30', self.state(('22:00:30', '06:00:15'))) is None


# ── through the API ─────────────────────────────────────────────────────────────────────────────────────────

def post(client, start, end, pause=0, datum=DAY, **extra):
    body = {'datum': datum, 'start': start, 'end': end, 'pause': pause, **extra}
    return client.post('/api/protokoll', json=body)


def entries(resp, datum=DAY):
    return resp.get_json()['state']['daily_records'][datum]


class TestEntryApi:
    def test_v1_stored_with_seconds(self, client):
        resp = post(client, '08:06:17', '17:21:42', 60, location='office')
        assert resp.status_code == 200
        e = entries(resp)[0]
        assert (e['startTime'], e['endTime'], e['pauseMinutes']) == ('08:06:17', '17:21:42', 60.0)
        assert hours_to_seconds(e['totalStundenHeute']) == 29725 and entry_net_seconds(e) == 29725
        assert e['pauseWarning'] is None and e['remoteStundenHeute'] == 0.0
        assert e['id'].startswith(f'{DAY}|08:06:17|17:21:42|')

    def test_v13_zero_seconds_are_stored_as_hh_mm(self, client):
        e = entries(post(client, '08:05:00', '16:35:00', '30:00'))[0]
        assert (e['startTime'], e['endTime'], e['pauseMinutes']) == ('08:05', '16:35', 30.0)
        assert e['id'].startswith(f'{DAY}|08:05|16:35|')

    def test_v13_same_start_and_end_after_normalising(self, client):
        resp = post(client, '08:00:00', '08:00')
        assert resp.status_code == 400 and 'Zeitangabe' in resp.get_json()['message']

    @pytest.mark.parametrize('bad', ['24:00', '12:60', '12:00:60', '8:00', '٠٨:٠٠', '12:00:'])
    def test_v14_invalid_times_are_rejected(self, client, bad):
        for start, end in ((bad, '16:00'), ('08:00', bad)):
            resp = post(client, start, end)
            assert resp.status_code == 400 and resp.get_json()['success'] is False
        assert DAY not in client.get('/api/state').get_json()['daily_records']

    def test_v5_break_mm_ss_through_the_api(self, client):
        assert entries(post(client, '08:00', '15:00', '29:59'))[0]['pauseWarning']
        e = entries(post(client, '08:00', '15:00', '30:00', datum=DAY2), DAY2)[0]
        assert e['pauseWarning'] is None and e['pauseMinutes'] == 30.0

    def test_v11_break_mm_ss_is_stored_as_minutes(self, client):
        e = entries(post(client, '08:00', '16:45:30', '45:30'))[0]
        assert e['pauseMinutes'] == 45.5 and minutes_to_seconds(e['pauseMinutes']) == 2730
        assert entry_net_seconds(e) == 8 * 3600

    @pytest.mark.parametrize('pause', ['45,5', '45.5', 45.5])
    def test_decimal_break_still_works(self, client, pause):
        assert entries(post(client, '08:00', '16:30', pause))[0]['pauseMinutes'] == 45.5

    @pytest.mark.parametrize('pause', ['45:60', 'abc', '-5', '-0:30', ':30', 'nan'])
    def test_invalid_break(self, client, pause):
        resp = post(client, '08:00', '16:30', pause)
        assert resp.status_code == 400 and resp.get_json()['message'] == 'Ungültige Pausenangabe'

    def test_v6_over_midnight(self, client):
        e = entries(post(client, '22:00:30', '06:00:15', '30:00'))[0]
        assert entry_net_seconds(e) == 26985 and hours(entry_net_seconds(e)) == 750 / 100

    @pytest.mark.parametrize('end, iz', [('16:30:18', 801 / 100), ('16:30:17', 800 / 100)])
    def test_v7(self, client, end, iz):
        e = entries(post(client, '08:00:00', end, 30))[0]
        assert hours(entry_net_seconds(e)) == iz

    def test_v8_mixed_remote_as_clock(self, client):
        e = entries(post(client, '08:06:17', '17:21:42', 60, location='mixed', remote='4:00:00'))[0]
        assert e['location'] == 'mixed' and entry_remote_seconds(e) == 14400
        day, remote = hours(entry_net_seconds(e)), hours(entry_remote_seconds(e))
        assert (day, remote, day - remote) == (826 / 100, 400 / 100, 426 / 100)

    def test_v9_remote_with_seconds_is_stored_unrounded(self, client):
        e = entries(post(client, '08:00:00', '17:00:36', 30, location='mixed', remote='4:15:18'))[0]
        assert entry_net_seconds(e) == 30636 and entry_remote_seconds(e) == 15318
        assert e['remoteStundenHeute'] == 15318 / 3600 and e['remoteStundenHeute'] not in (4.25, 4.26)
        assert hours(30636) == 851 / 100 and hours(15318) == 426 / 100

    @pytest.mark.parametrize('remote', ['4,25', '4.25', '4:15'])
    def test_remote_decimal_forms(self, client, remote):
        e = entries(post(client, '08:00', '16:30', 30, location='mixed', remote=remote))[0]
        assert entry_remote_seconds(e) == 15300

    def test_remote_above_net_is_an_error(self, client):
        resp = post(client, '08:00:00', '16:30:00', 30, location='mixed', remote='8:00:01')
        assert resp.status_code == 400 and 'Remote-Stunden' in resp.get_json()['message']
        assert post(client, '08:00:00', '16:30:00', 30, location='mixed', remote='8:00:00').status_code == 200

    @pytest.mark.parametrize('remote', ['4:60', 'x', '4:15:1'])
    def test_invalid_remote(self, client, remote):
        resp = post(client, '08:00', '16:30', 30, location='mixed', remote=remote)
        assert resp.status_code == 400 and resp.get_json()['message'] == 'Ungültige Remote-Stundenangabe'

    def test_v10_overlap_through_the_api(self, client):
        assert post(client, '08:00:00', '12:00:00').status_code == 200
        assert post(client, '12:00:00', '16:00').status_code == 200
        assert post(client, '08:00', '12:00:01', datum=DAY2).status_code == 200
        resp = post(client, '12:00', '16:00', datum=DAY2)
        assert resp.status_code == 400 and 'überschneidet' in resp.get_json()['message']

    def test_edit_with_seconds(self, client):
        e = entries(post(client, '08:00', '16:30', 30))[0]
        resp = client.put(f"/api/update/{e['id']}", json={'datum': DAY, 'start': '08:06:17', 'end': '17:21:42',
                                                           'pause': '60:00', 'location': 'mixed', 'remote': '4:15:18'})
        assert resp.status_code == 200
        e = entries(resp)[0]
        assert (e['startTime'], e['endTime'], e['pauseMinutes']) == ('08:06:17', '17:21:42', 60.0)
        assert entry_net_seconds(e) == 29725 and entry_remote_seconds(e) == 15318

    def test_edit_rejects_invalid_seconds(self, client):
        e = entries(post(client, '08:00', '16:30', 30))[0]
        resp = client.put(f"/api/update/{e['id']}", json={'datum': DAY, 'start': '08:00:60', 'end': '16:30', 'pause': 30})
        assert resp.status_code == 400

    def test_v12_minute_entry_unchanged(self, client):
        e = entries(post(client, '08:00', '16:20', 30))[0]
        assert (e['startTime'], e['endTime'], e['pauseMinutes']) == ('08:00', '16:20', 30.0)
        assert e['totalStundenHeute'] == 7 + 50 / 60 and e['remoteStundenHeute'] == e['totalStundenHeute']

    def test_csv_shows_times_as_stored(self, client):
        post(client, '08:06:17', '17:21:42', 60)
        text = client.get('/api/export/daily_csv').get_data().decode('utf-8-sig')
        row = next(r for r in csv.reader(io.StringIO(text)) if r and r[0] == DAY)
        assert row[1:6] == ['08:06:17', '17:21:42', '60.0', '8.26', '8.26']

    def test_statement_import_stays_in_whole_minutes(self, client):
        resp = client.post('/api/pdf/import', json={'sessions': [
            {'date': '2026-03-12', 'start_time': '08:00:30', 'end_time': '12:00', 'is_remote': True}]})
        body = resp.get_json()
        assert 'Ungültiges Zeitformat' in ' '.join(body.get('errors') or [body.get('message', '')])
        assert '2026-03-12' not in client.get('/api/state').get_json()['daily_records']

    def test_statement_import_checks_overlap_with_an_entry_with_seconds(self, client):
        post(client, '08:00:00', '12:00:30', datum='2026-03-12')
        resp = client.post('/api/pdf/import', json={'sessions': [
            {'date': '2026-03-12', 'start_time': '12:00', 'end_time': '16:00', 'is_remote': True}]})
        assert 'weicht vom Nachweis' in ' '.join(resp.get_json().get('errors') or [])


# ── analyses, monitor, report ───────────────────────────────────────────────────────────────────────────────

def _entry(datum, start, end, pause=0, remote=None):
    net = calculate_net_hours(start, end, pause)['net']
    return {'id': f'{datum}|{start}', 'datum': datum, 'startTime': start, 'endTime': end, 'pauseMinutes': pause,
            'totalStundenHeute': net, 'remoteStundenHeute': net if remote is None else remote}


class TestAnalyses:
    def test_month_analysis_reads_times_with_seconds(self):
        state = {'soll_stunden_pro_tag': 8.0, 'daily_records': {
            DAY: [_entry(DAY, '07:45:10', '12:00:40'), _entry(DAY, '12:30:05', '20:00:01')]}}
        row = next(r for r in analyze_month(state, 2026, 3, today=date(2026, 3, 31))['days'] if r['datum'] == DAY)
        assert (row['start'], row['end']) == ('07:45:10', '20:00:01')
        assert 'late' in row['flags'] and 'early' not in row['flags']

    def test_month_analysis_unchanged_for_minutes_v12(self):
        state = {'soll_stunden_pro_tag': 8.0, 'daily_records': {DAY: [_entry(DAY, '08:00', '20:00', 45)]}}
        a = analyze_month(state, 2026, 3, today=date(2026, 3, 31))
        row = next(r for r in a['days'] if r['datum'] == DAY)
        assert (row['start'], row['end'], row['flags']) == ('08:00', '20:00', ['long_day'])
        assert (a['totals']['avg_start'], a['totals']['avg_end']) == ('08:00', '20:00')

    def test_latest_time_to_leave_keeps_the_seconds_of_the_start(self):
        assert flex_monitor.latest_end('08:06:17', 8.0) == '16:36:17'
        assert flex_monitor.latest_end('08:00', 8.0) == '16:30'
        assert flex_monitor.latest_end('12:00:30', 12.0) == '20:00'

    def test_report_shows_times_and_break_as_stored(self):
        import pdfplumber
        month = {'monat': 'März', 'jahr': 2026, 'soll_stunden_gesamt': 160.0, 'ist_arbeitszeit_laufend': 16.0,
                 'ist_remote_stunden_laufend': 8.0, 'individuelle_quote': 40.0, 'max_remote_stunden': 64.0}
        e1 = _entry(DAY, '08:06:17', '17:21:42', 60)
        e2 = _entry(DAY2, '08:00', '16:45:30', parse_break_minutes('45:30'))
        data = ReportService().generate_monthly_pdf(month, [e1, e2], 'de')
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            text = '\n'.join(p.extract_text() or '' for p in pdf.pages)
        assert '10.03.2026: 08:06:17-17:21:42 Pause 60 min | Remote 8,26h | Gesamt 8,26h' in text
        assert '11.03.2026: 08:00-16:45:30 Pause 45:30 min | Remote 8,00h | Gesamt 8,00h' in text
