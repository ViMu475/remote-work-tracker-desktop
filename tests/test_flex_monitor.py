"""The daily flextime monitor: balance today, plan for the open days, informing the supervisor (no forecast).

Rule under test: at the end of a month the balance must not be above 40 h (red above). As soon as the balance
really is above 40 h the supervisor (team leader or head of department) must be informed; no mail, no note. All values are invented round numbers; March 2026 has no public holiday.
"""
import os
import re
from datetime import date

import pytest

from services import flex_monitor
from services.flex_monitor import compute, latest_end
from services.pdf_service import credited_hours, parse_key_date
from services.statement_import import clean_flex_balance

MONDAY = date(2026, 3, 16)       # open working days from here to 31 March: 12


def entry(net, source=None, edited=False, start='08:00'):
    e = {'totalStundenHeute': net, 'remoteStundenHeute': 0, 'startTime': start, 'endTime': '16:30'}
    if source:
        e['source'] = source
    if edited:
        e['edited'] = True
    return e


def state(total=30.0, key='2026-03-13', credited=None, records=None, free=None, notified=None, verlauf=None,
          year=2026, month=3):
    saldo = {'total': total, 'year': year, 'month': month}
    if key:
        saldo['key_date'] = key
    if credited is not None:
        saldo['credited'] = credited
    st = {'soll_stunden_pro_tag': 8.0, 'gleitzeit_saldo': saldo, 'daily_records': records or {}}
    if free is not None:
        st['flex_free_days'] = free
    if notified is not None:
        st['flex_notified'] = notified
    if verlauf is not None:
        st['gleitzeit_verlauf'] = verlauf
    return st


def ten_days_of(net):
    """Plain imports with `net` hours on the ten working days 2-13 March (before the key date)."""
    days = [f'2026-03-{d:02d}' for d in (2, 3, 4, 5, 6, 9, 10, 11, 12, 13)]
    return {d: [entry(net, source='pdf_import')] for d in days}


# ── the balance today ─────────────────────────────────────────────────────

class TestBalanceToday:
    def test_without_a_statement_nothing_is_monitored(self):
        assert compute({'daily_records': {}}, today=MONDAY)['available'] is False
        assert compute({'gleitzeit_saldo': {'current': 2.0}}, today=MONDAY)['available'] is False
        assert compute({'gleitzeit_saldo': {'total': 2.0, 'key_date': 'kaputt'}}, today=MONDAY)['available'] is False

    def test_only_the_statement(self):
        m = compute(state(30.0), today=MONDAY)
        assert m['available'] is True
        assert (m['current'], m['since_statement'], m['corrections'], m['status']) == (30.0, 0.0, 0.0, 'ok')
        assert m['statement'] == {'total': 30.0, 'key_date': '2026-03-13', 'year': 2026, 'month': 3}

    def test_days_after_the_key_date_count_against_their_target(self):
        m = compute(state(30.0, records={'2026-03-16': [entry(6.0), entry(4.0)]}), today=MONDAY)
        assert (m['since_statement'], m['current']) == (2.0, 32.0)
        assert m['changes'] == [{'datum': '2026-03-16', 'net': 10.0, 'delta': 2.0, 'soll': 8.0, 'kind': 'after'}]

    def test_the_time_system_credits_at_most_ten_hours_a_day(self):
        m = compute(state(30.0, records={'2026-03-16': [entry(11.25)]}), today=MONDAY)
        assert m['current'] == 32.0

    def test_saving_a_long_imported_day_unchanged_adds_nothing(self):
        """12 h booked (11.25 h net), credited 10 h: editing it without a change must not add 1.25 h."""
        m = compute(state(30.0, credited={'2026-03-12': 10.0},
                          records={'2026-03-12': [entry(11.25, source='pdf_import', edited=True)]}), today=MONDAY)
        assert (m['current'], m['corrections']) == (30.0, 0.0)

    def test_a_corrected_day_counts_only_its_difference_to_the_credited_time(self):
        """A missing clock-out: the system credited 10 h, the real day had 7 h."""
        m = compute(state(46.0, credited={'2026-03-11': 10.0, '2026-03-12': 8.5},
                          records={'2026-03-11': [entry(7.0, source='pdf_import', edited=True)],
                                   '2026-03-12': [entry(9.0, source='pdf_import')]}), today=MONDAY)
        assert (m['corrections'], m['current']) == (-3.0, 43.0)
        assert m['changes'] == [{'datum': '2026-03-11', 'net': 7.0, 'credited': 10.0, 'delta': -3.0, 'kind': 'correction'}]

    def test_unchanged_imports_are_already_in_the_statement(self):
        m = compute(state(30.0, credited={'2026-03-12': 8.5}, records={'2026-03-12': [entry(9.0, source='pdf_import')]}),
                    today=MONDAY)
        assert m['current'] == 30.0

    def test_a_day_entered_by_hand_that_the_statement_did_not_credit_counts_fully(self):
        m = compute(state(30.0, credited={'2026-03-10': 8.0}, records={'2026-03-09': [entry(4.0)]}), today=MONDAY)
        assert m['current'] == 34.0

    def test_without_credited_hours_days_up_to_the_key_date_are_left_alone(self):
        m = compute(state(30.0, records={'2026-03-09': [entry(4.0)]}), today=MONDAY)
        assert m['current'] == 30.0

    def test_days_of_an_earlier_month_are_left_alone(self):
        m = compute(state(30.0, credited={'2026-03-10': 8.0}, records={'2026-02-27': [entry(4.0)]}), today=MONDAY)
        assert m['current'] == 30.0

    def test_a_statement_without_key_date_covers_its_whole_month(self):
        m = compute(state(30.0, key=None, month=2, records={'2026-03-02': [entry(9.0)]}), today=MONDAY)
        assert m['statement']['key_date'] == '2026-02-28'
        assert m['current'] == 31.0

    def test_flextime_days_before_today_cost_their_target_and_leave_is_neutral(self):
        m = compute(state(30.0, key='2026-03-10', free={'2026-03-11': 'flex_day', '2026-03-12': 'leave'}), today=MONDAY)
        assert (m['flex_days_taken'], m['current']) == (-8.0, 22.0)
        assert m['unrecorded_days'] == ['2026-03-13']

    @pytest.mark.parametrize('balance, status', [(35.0, 'ok'), (35.01, 'yellow_pos'), (40.0, 'yellow_pos'),
                                                 (40.01, 'red_pos'), (61.0, 'red_pos')])
    def test_above_40_hours_is_red(self, balance, status):
        m = compute(state(balance), today=MONDAY)
        assert m['status'] == status
        assert m['over_by'] == round(max(0.0, balance - 40.0), 2)


# ── the plan for the end of the month ──────────────────────────────────

class TestForecastAndPlan:
    def test_open_days_are_the_working_days_from_today_without_an_entry(self):
        m = compute(state(30.0, records={'2026-03-16': [entry(8.0)]}), today=MONDAY)
        days = [d['datum'] for d in m['plan']['days']]
        assert days[0] == '2026-03-17' and days[-1] == '2026-03-31' and len(days) == 11
        assert '2026-03-21' not in days                                  # a Saturday

    def test_there_is_no_forecast(self):
        m = compute(state(30.0, records=ten_days_of(9.0)), today=MONDAY)
        assert not {'forecast', 'forecast_status', 'usual'} & set(m)
        assert m['current'] == 30.0                                       # long days before the key date change nothing

    def test_the_plan_uses_the_usual_start(self):
        records = {d: [entry(8.0, source='pdf_import', start='07:30')] for d in ten_days_of(8.0)}
        m = compute(state(30.0, records=records), today=MONDAY)
        assert m['usual_start'] == '07:30' and m['plan']['days'][0]['start'] == '07:30'

    def test_the_plan_spreads_the_room_up_to_the_limit(self):
        m = compute(state(30.0), today=MONDAY)
        assert m['plan']['room'] == 10.0 and m['plan']['reachable'] is True
        day = m['plan']['days'][0]
        assert (day['max_net'], day['delta'], day['start'], day['latest_end']) == (8.83, 0.83, '08:00', '17:20')
        assert m['plan']['end_balance'] == 40.0

    def test_above_the_limit_the_plan_reduces_the_days(self):
        m = compute(state(42.4), today=MONDAY)
        assert m['plan']['room'] == -2.4
        assert all(d['max_net'] == 7.8 and d['delta'] == -0.2 for d in m['plan']['days'])
        assert m['plan']['end_balance'] == 40.0 and m['plan']['reachable'] is True
        assert m['plan']['flex_days'] == {'need': 2.4, 'days': 1, 'possible': True, 'end_balance': 34.4}

    def test_no_day_is_planned_longer_than_ten_hours(self):
        m = compute(state(0.0), today=MONDAY)
        assert {d['max_net'] for d in m['plan']['days']} == {10.0}
        assert m['plan']['end_balance'] == 24.0

    def test_when_working_days_are_not_enough_the_plan_says_so(self):
        m = compute(state(140.0), today=MONDAY)
        assert m['plan']['reachable'] is False and m['plan']['end_balance'] == 44.0
        assert m['plan']['flex_days'] == {'need': 100.0, 'days': 13, 'possible': False, 'end_balance': 36.0}
        assert m['notify']['required'] is True

    def test_a_planned_flextime_day_lowers_the_end_of_the_month(self):
        m = compute(state(42.0, free={'2026-03-20': 'flex_day', '2026-03-23': 'leave'}), today=MONDAY)
        assert m['plan']['planned_free'] == [{'datum': '2026-03-20', 'kind': 'flex_day', 'soll': 8.0},
                                             {'datum': '2026-03-23', 'kind': 'leave', 'soll': 8.0}]
        assert len(m['plan']['days']) == 10
        assert (m['end_if_target'], m['notify']['required']) == (34.0, True)                        # 42 h today

    def test_no_open_day_left(self):
        m = compute(state(30.0, key='2026-03-31'), today=date(2026, 3, 31))
        assert m['plan']['days'] == [] and m['plan']['reachable'] is True

    def test_the_target_of_every_day_of_the_month_is_there_for_the_entry_preview(self):
        m = compute(state(30.0), today=MONDAY)
        assert len(m['target_by_day']) == 31
        assert (m['target_by_day']['2026-03-16'], m['target_by_day']['2026-03-21']) == (8.0, 0.0)

    @pytest.mark.parametrize('start, net, end', [
        ('08:00', 8.0, '16:30'), ('08:00', 6.0, '14:30'), ('08:00', 6.25, '14:45'), ('08:00', 9.0, '17:45'),
        ('08:00', 9.25, '18:00'), ('08:00', 5.0, '13:00'), ('08:00', 0, '08:00'), ('09:00', 12.0, '20:00'),
        ('kaputt', 8.0, None),
    ])
    def test_latest_time_to_leave_includes_the_break(self, start, net, end):
        assert latest_end(start, net) == end


# ── informing the supervisor ────────────────────────────────────────────

class TestInforming:
    def test_below_the_limit_no_one_has_to_be_informed(self):
        assert compute(state(39.99), today=MONDAY)['notify']['required'] is False

    def test_at_the_limit_no_one_has_to_be_informed(self):
        assert compute(state(40.0), today=MONDAY)['notify'] == {'required': False, 'previous_over': None}

    def test_really_above_the_limit_the_supervisor_must_be_informed(self):
        m = compute(state(40.01, free={'2026-03-20': 'flex_day'}), today=MONDAY)
        assert m['notify']['required'] is True and m['end_if_target'] < 40   # even with a flextime day planned

    def test_an_old_note_from_an_earlier_version_is_ignored(self):
        m = compute(state(42.0, notified={'date': '2026-03-16', 'month': '2026-03', 'balance': 45.0}), today=MONDAY)
        assert m['notify'] == {'required': True, 'previous_over': None}

    def test_the_last_month_ended_above_the_limit(self):
        m = compute(state(30.0, verlauf=[{'jahr': 2026, 'monat': 2, 'gesamt': 41.0}]), today=MONDAY)
        assert m['notify']['previous_over'] == {'jahr': 2026, 'monat': 2, 'monat_name': 'Februar', 'gesamt': 41.0}

    def test_the_last_month_end_also_comes_from_the_previous_period_of_this_months_statement(self):
        st = state(30.0)
        st['gleitzeit_saldo']['previous'] = 40.5
        m = compute(st, today=MONDAY)
        assert m['notify']['previous_over'] == {'jahr': 2026, 'monat': 2, 'monat_name': 'Februar', 'gesamt': 40.5}
        st['gleitzeit_saldo']['previous'] = 40.0
        assert compute(st, today=MONDAY)['notify']['previous_over'] is None

    def test_in_january_the_last_month_is_december(self):
        m = compute(state(30.0, verlauf=[{'jahr': 2025, 'monat': 12, 'gesamt': 41.0}], year=2026, month=1,
                          key='2026-01-09'), today=date(2026, 1, 12))
        assert m['notify']['previous_over']['monat_name'] == 'Dezember'

    def test_an_older_month_above_the_limit_is_history(self):
        m = compute(state(30.0, verlauf=[{'jahr': 2026, 'monat': 1, 'gesamt': 45.0},
                                         {'jahr': 2026, 'monat': 2, 'gesamt': 39.0}]), today=MONDAY)
        assert m['notify']['previous_over'] is None


class TestRobustness:
    @pytest.mark.parametrize('free', ['x', {'kaputt': 'flex_day'}, {'2026-03-20': 'holiday'}, {'2026-03-20': None}])
    def test_broken_free_days_are_ignored(self, free):
        assert compute(state(30.0, free=free), today=MONDAY)['plan']['planned_free'] == []

    @pytest.mark.parametrize('records', [{'kaputt': [entry(9.0)]}, {'2026-03-16': 'x'}, {'2026-03-16': [None, 'x']}])
    def test_broken_records_are_ignored(self, records):
        assert compute(state(30.0, records=records), today=MONDAY)['current'] == 30.0

    @pytest.mark.parametrize('credited', ['x', {'kaputt': 1.0}, {'2026-03-11': 'x'}, {'2026-03-11': True}])
    def test_broken_credited_hours_are_ignored(self, credited):
        m = compute(state(30.0, credited=credited, records={'2026-03-11': [entry(6.0)]}), today=MONDAY)
        assert m['available'] is True


# ── reading key date and credited hours from a statement ───────────────────

class TestStatementParsing:
    @pytest.mark.parametrize('text, iso', [
        ('Monthly Overview for Key Date 20.03.2031', '2031-03-20'),
        ('Monatsübersicht zum Stichtag 05.07.2031', '2031-07-05'),
        ('could only be correctly evaluated up to and including 14.02.2031.', '2031-02-14'),
        ('bis einschließlich 01.12.2031 ausgewertet', '2031-12-01'),
        ('Key Date 31.02.2031', None), ('no date here', None),
    ])
    def test_key_date(self, text, iso):
        assert parse_key_date(text) == iso

    @pytest.mark.parametrize('line, hours', [
        ('02 MO  Time Postings : Remote Work  08:00  17:00  9,00  8,00  8,50  0,50  0,00 ZA01', 8.5),
        ('25 WE  Time Postings : At work  08:00  :  0,00  8,00  10,00  2,00  0,00 ZA01', 10.0),
        ('20 FR  Leave  08:00  16:30  8,00  8,00  8,00  0,00  0,00 ZA01', 8.0),
        ('11 WE  Time Postings : Remote Work  08:00  15:30  7,50  8,00  7,00  1,00-  0,00 ZA01', 7.0),
        ('01 SU  Public holiday', None),
        ('Time Postings : At work  11:30  16:00  4,50', None),
    ])
    def test_credited_hours_of_a_day_line(self, line, hours):
        assert credited_hours(line) == hours

    def test_a_statement_carries_key_date_and_credited_hours(self, tmp_path):
        from tests.test_pdf_service import _get_pdf_service, _make_statement_pdf
        pdf = _make_statement_pdf(tmp_path, 'TimeStatement_20310301_20310320.pdf', [
            'TimeStatement', 'from 01.03.2031 to 20.03.2031',
            '03 MO  Time Postings : Remote Work  08:00  17:00  9,00  8,00  8,50  0,50  0,00 ZA01',
            '04 TU  Time Postings : At work  08:00  :  0,00  8,00  10,00  2,00  0,00 ZA01',
            'Monthly Overview for Key Date 04.03.2031',
            'Flex. Bal. Prev. Period  30,00', 'Flextime Bal. Curr. Period  2,50', 'Flextime Balance Total  32,50'])
        flex = _get_pdf_service()._parse_sap_timestatement(pdf)['flex_balance']
        assert flex['key_date'] == '2031-03-04'
        assert flex['credited'] == {'2031-03-03': 8.5, '2031-03-04': 10.0}
        assert (flex['previous'], flex['current'], flex['total']) == (30.0, 2.5, 32.5)

    def test_cleaning_keeps_key_date_and_credited_hours(self):
        out = clean_flex_balance({'total': 32.5, 'year': 2031, 'month': 3, 'key_date': '2031-03-04',
                                  'credited': {'2031-03-03': 8.5, 'kaputt': 1.0, '2031-03-05': 'x', '2031-03-06': 99},
                                  'evil': 'x'})
        assert out == {'total': 32.5, 'year': 2031, 'month': 3, 'key_date': '2031-03-04', 'credited': {'2031-03-03': 8.5}}

    @pytest.mark.parametrize('key', ['2031-02-30', '04.03.2031', 20310304, None])
    def test_cleaning_drops_a_broken_key_date(self, key):
        assert 'key_date' not in clean_flex_balance({'total': 1.0, 'key_date': key})


# ── through the API (frozen date: Sunday 15 March 2026) ───────────────────

FLEX = {'previous': 37.0, 'current': 2.0, 'total': 39.0, 'year': 2026, 'month': 3, 'key_date': '2026-03-10',
        'credited': {'2026-03-09': 8.0, '2026-03-10': 10.0}}


@pytest.fixture
def monitored(client):
    """No entries of the sample state; a statement up to Tuesday 10 March with a balance of 39 h."""
    client.post('/api/delete_all_entries')
    sessions = [{'date': '2026-03-09', 'start_time': '08:00', 'end_time': '16:30', 'is_remote': True},
                {'date': '2026-03-10', 'start_time': '08:00', 'end_time': '18:00', 'is_remote': False}]
    resp = client.post('/api/pdf/import', json={'sessions': sessions, 'flex_balance': FLEX})
    assert resp.status_code == 200, resp.get_json()
    return client


def monitor(resp):
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()['state']['flex_monitor']


class TestApi:
    def test_the_statement_is_the_start(self, monitored):
        st = monitored.get('/api/state').get_json()
        assert st['gleitzeit_saldo']['key_date'] == '2026-03-10'
        assert st['gleitzeit_saldo']['credited'] == {'2026-03-09': 8.0, '2026-03-10': 10.0}
        m = st['flex_monitor']
        assert (m['available'], m['current'], m['status']) == (True, 39.0, 'yellow_pos')
        assert m['unrecorded_days'] == ['2026-03-11', '2026-03-12', '2026-03-13']

    def test_an_entry_after_the_key_date_moves_the_balance(self, monitored):
        m = monitor(monitored.post('/api/protokoll', json={'datum': '2026-03-11', 'start': '08:00', 'end': '19:00',
                                                          'pause': 45, 'location': 'office'}))
        assert (m['current'], m['status'], m['over_by']) == (41.0, 'red_pos', 1.0)       # 10.25 h, credited 10 h
        assert m['notify']['required'] is True
        assert '2026-03-11' not in m['unrecorded_days']

    def test_deleting_the_entry_moves_it_back(self, monitored):
        st = monitored.post('/api/protokoll', json={'datum': '2026-03-11', 'start': '08:00', 'end': '19:00',
                                                   'pause': 45, 'location': 'office'}).get_json()['state']
        entry_id = st['daily_records']['2026-03-11'][0]['id']
        m = monitor(monitored.delete(f'/api/delete/{entry_id}'))
        assert m['current'] == 39.0

    def test_correcting_an_imported_day_counts_the_difference(self, monitored):
        st = monitored.get('/api/state').get_json()
        e = st['daily_records']['2026-03-10'][0]
        m = monitor(monitored.put(f"/api/update/{e['id']}", json={
            'datum': '2026-03-10', 'start': '08:00', 'end': '15:00', 'pause': 30, 'location': 'office'}))
        assert m['corrections'] == -3.5 and m['current'] == 35.5        # 6.5 h instead of the credited 10 h

    def test_marking_free_days(self, monitored):
        m = monitor(monitored.post('/api/flex/free_day', json={'datum': '2026-03-11', 'kind': 'flex_day'}))
        assert m['current'] == 31.0 and m['unrecorded_days'] == ['2026-03-12', '2026-03-13']
        m = monitor(monitored.post('/api/flex/free_day', json={'datum': '2026-03-12', 'kind': 'leave'}))
        assert m['current'] == 31.0 and m['unrecorded_days'] == ['2026-03-13']
        m = monitor(monitored.post('/api/flex/free_day', json={'datum': '2026-03-11', 'kind': None}))
        assert m['current'] == 39.0
        st = monitored.get('/api/state').get_json()
        assert st['flex_free_days'] == {'2026-03-12': 'leave'}

    @pytest.mark.parametrize('body', [{'datum': 'kaputt', 'kind': 'leave'}, {'datum': '2026-03-14', 'kind': 'leave'},
                                      {'datum': '2026-03-11', 'kind': 'holiday'}, {}])
    def test_invalid_free_days_are_rejected(self, monitored, body):
        assert monitored.post('/api/flex/free_day', json=body).status_code == 400

    def test_there_is_no_route_for_a_note_any_more(self, monitored):
        assert monitored.post('/api/flex/notified', json={'notified': True}).status_code in (404, 405)

    def test_a_backup_keeps_key_date_and_credited_hours(self, monitored):
        backup = monitored.get('/api/backup').get_data()
        monitored.post('/api/clear_all_history')
        resp = monitored.post('/api/restore', data=backup, content_type='application/json')
        assert resp.status_code == 200, resp.get_json()
        st = resp.get_json()['state']
        assert st['gleitzeit_saldo']['key_date'] == '2026-03-10' and st['flex_monitor']['current'] == 39.0


# ── the page ──────────────────────────────────────────────────────────────

ROOT = os.path.join(os.path.dirname(__file__), '..')
JS = open(os.path.join(ROOT, 'static', 'js', 'app.js'), encoding='utf-8').read()
HTML = open(os.path.join(ROOT, 'templates', 'index.html'), encoding='utf-8').read()


def language_block(name):
    start = JS.index(f'    {name}: {{') + len(f'    {name}: {{')
    return JS[start:JS.index('\n    }', start)]


def keys(block):
    return set(re.findall(r"^\s{8}(\w+):", block, re.M)) | set(re.findall(r"[,{]\s*(\w+):\s*'", block))


class TestPage:
    def test_the_monitor_and_the_preview_are_in_the_page(self):
        assert 'id="flex-monitor"' in HTML and 'id="flex-preview"' in HTML

    def test_every_monitor_text_exists_in_both_languages(self):
        used = {k for k in re.findall(r"t[p]?\('(fmon_\w+)'", JS) if not k.endswith('_')}
        used |= {f'fmon_kind_{k}' for k in ('work', 'flex_day', 'leave')}       # built as 'fmon_kind_' + kind
        assert used <= keys(language_block('de')) and used <= keys(language_block('en'))

    def test_the_page_is_updated_with_every_state(self):
        update = JS[JS.index('function updateUI() {'):]
        assert 'renderFlexMonitor();' in update[:update.index('\n}\n')]

    def test_saving_above_the_limit_asks_first(self):
        body = JS[JS.index('async function handleProtokoll'):JS.index('async function handleDelete')]
        assert 'flexAfterForm()' in body and "tp('fmon_confirm_over'" in body

    def test_the_notice_names_the_supervisor(self):
        de, en = language_block('de'), language_block('en')
        assert 'Du musst deinen Vorgesetzten (Teamleiter oder Abteilungsleiter) informieren' in de
        assert 'You must inform your supervisor (team leader or head of department)' in en

    def test_only_a_notice_no_mail_and_no_button(self):
        assert 'mailto:' not in JS and 'handleFlexNotified' not in JS and 'fmon_btn_' not in JS

    def test_the_plan_offers_work_flextime_day_and_leave(self):
        assert "['work', 'flex_day', 'leave']" in JS
        assert set(flex_monitor.FREE_KINDS) == {'flex_day', 'leave'}


# ── deleting, closing a month, older statements ─────────────────────────────

def long_day(client, datum='2026-03-11'):
    """10.25 h net on a day after the key date; the time system credits 10 h: +2 h."""
    resp = client.post('/api/protokoll', json={'datum': datum, 'start': '08:00', 'end': '19:00', 'pause': 45,
                                               'location': 'office'})
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()['state']


class TestResetAndClose:
    def test_deleting_all_entries_resets_the_flextime(self, monitored):
        long_day(monitored)
        monitored.post('/api/flex/free_day', json={'datum': '2026-03-12', 'kind': 'flex_day'})
        st = monitored.post('/api/delete_all_entries').get_json()['state']
        assert st['flex_monitor']['available'] is False
        for key in ('gleitzeit_saldo', 'flex_free_days', 'flex_notified'):
            assert key not in st, key
        assert [(e['jahr'], e['monat'], e['gesamt']) for e in st['gleitzeit_verlauf']] == [(2026, 3, 39.0)]  # the trend keeps it
        assert 'gleitzeit_saldo' not in monitored.get('/api/state').get_json()

    def test_after_the_reset_a_statement_starts_it_again(self, monitored):
        monitored.post('/api/delete_all_entries')
        sessions = [{'date': '2026-03-09', 'start_time': '08:00', 'end_time': '16:30', 'is_remote': True}]
        st = monitored.post('/api/pdf/import', json={'sessions': sessions, 'flex_balance': FLEX}).get_json()['state']
        assert st['flex_monitor']['current'] == 39.0

    def test_clearing_the_whole_history_also_forgets_free_days_and_the_note(self, monitored):
        long_day(monitored)
        monitored.post('/api/flex/free_day', json={'datum': '2026-03-12', 'kind': 'flex_day'})
        st = monitored.post('/api/clear_all_history').get_json()['state']
        for key in ('gleitzeit_saldo', 'flex_free_days', 'flex_notified'):
            assert key not in st, key
        assert st['flex_monitor']['available'] is False

    def test_closing_the_month_keeps_the_balance(self, monitored):
        long_day(monitored)                                                         # +2
        imported = monitored.get('/api/state').get_json()['daily_records']['2026-03-10'][0]
        monitored.put(f"/api/update/{imported['id']}", json={'datum': '2026-03-10', 'start': '08:00', 'end': '15:00',
                                                            'pause': 30, 'location': 'office'})    # -3.5
        before = monitor(monitored.post('/api/flex/free_day', json={'datum': '2026-03-12', 'kind': 'flex_day'}))  # -8
        assert before['current'] == 29.5
        st = monitored.post('/api/month/switch').get_json()['state']
        assert not [d for d in st['daily_records'] if d.startswith('2026-03')]      # the entries are gone
        m = st['flex_monitor']
        assert (m['current'], m['carried'], m['carried_until']) == (29.5, -9.5, '2026-03-31')
        assert st['gleitzeit_saldo']['total'] == 39.0                              # the statement itself is unchanged
        assert st.get('flex_free_days') == {}

    def test_closing_the_next_empty_month_changes_nothing(self, monitored):
        long_day(monitored)
        monitored.post('/api/month/switch')                                         # March
        st = monitored.post('/api/month/switch').get_json()['state']               # April, no entries
        assert (st['flex_monitor']['current'], st['flex_monitor']['carried']) == (41.0, 2.0)
        assert st['flex_monitor']['carried_until'] == '2026-04-30'

    def test_a_new_statement_replaces_the_carried_hours(self, monitored):
        long_day(monitored)
        monitored.post('/api/month/switch')
        newer = dict(FLEX, total=45.0, key_date='2026-03-13', carried=99.0, carried_until='2026-12-31')
        st = monitored.post('/api/pdf/import', json={'sessions': [], 'flex_balance': newer}).get_json()['state']
        assert 'carried' not in st['gleitzeit_saldo'] and 'carried_until' not in st['gleitzeit_saldo']
        assert st['flex_monitor']['current'] == 45.0

    def test_an_older_statement_does_not_replace_a_newer_balance(self, monitored):
        older = {'previous': 10.0, 'current': 10.0, 'total': 20.0, 'year': 2026, 'month': 2, 'key_date': '2026-02-27'}
        st = monitored.post('/api/pdf/import', json={'sessions': [], 'flex_balance': older}).get_json()['state']
        assert st['gleitzeit_saldo']['total'] == 39.0 and st['flex_monitor']['current'] == 39.0
        assert [(e['jahr'], e['monat']) for e in st['gleitzeit_verlauf']] == [(2026, 2), (2026, 3)]

    def test_an_earlier_key_date_of_the_same_month_does_not_replace_either(self, monitored):
        earlier = dict(FLEX, total=30.0, key_date='2026-03-06')
        st = monitored.post('/api/pdf/import', json={'sessions': [], 'flex_balance': earlier}).get_json()['state']
        assert st['gleitzeit_saldo']['total'] == 39.0

    def test_the_delete_all_question_mentions_the_flextime(self):
        assert 'Gleitzeit' in language_block('de').split("confirm_delete_all: '")[1].split("',")[0]


class TestFoldMonth:
    def test_without_a_balance_nothing_is_carried(self):
        assert flex_monitor.fold_month({'daily_records': {}}, 2026, 3) is None

    def test_a_month_before_the_statement_is_not_carried(self):
        st = state(30.0, records={'2026-02-27': [entry(9.0)]})
        assert flex_monitor.fold_month(st, 2026, 2) is None
        assert 'carried' not in st['gleitzeit_saldo']

    def test_the_balance_is_the_same_before_and_after_closing(self):
        st = state(30.0, key='2026-03-10', credited={'2026-03-09': 8.0},
                   records={'2026-03-09': [entry(6.0, source='pdf_import', edited=True)], '2026-03-11': [entry(9.0)]},
                   free={'2026-03-12': 'flex_day', '2026-04-01': 'leave'})
        before = compute(st, today=MONDAY)['current']
        assert flex_monitor.fold_month(st, 2026, 3) == -9.0                       # -2 correction, +1 day, -8 flextime day
        st['daily_records'] = {}
        assert compute(st, today=MONDAY)['current'] == before == 21.0
        assert st['flex_free_days'] == {'2026-04-01': 'leave'}

    @pytest.mark.parametrize('flex, order', [
        (None, (0, 0, '')), ({'year': 2026, 'month': 3}, (2026, 3, '')),
        ({'year': 2026, 'month': 3, 'key_date': '2026-03-10'}, (2026, 3, '2026-03-10')),
        ({'year': True, 'month': 'x', 'key_date': 'kaputt'}, (0, 0, '')),
    ])
    def test_statement_order(self, flex, order):
        assert flex_monitor.statement_order(flex) == order


# ── what an entry does to the balance is shown ────────────────────────────

class TestFeedback:
    def test_the_monitor_carries_what_the_preview_needs(self):
        m = compute(state(30.0, credited={'2026-03-12': 8.5}), today=MONDAY)
        assert (m['counted_until'], m['statement_month'], m['credited']) == ('2026-03-13', '2026-03', {'2026-03-12': 8.5})

    def test_after_closing_the_month_no_correction_preview(self):
        st = state(30.0, credited={'2026-03-12': 8.5})
        flex_monitor.fold_month(st, 2026, 3)
        m = compute(st, today=MONDAY)
        assert m['credited'] == {} and m['counted_until'] == '2026-03-31'

    def test_a_day_at_exactly_its_target_changes_nothing_and_says_so(self, monitored):
        """The reported case: 8 h on a working day after the key date is exactly the target: ±0."""
        m = monitor(monitored.post('/api/protokoll', json={'datum': '2026-03-11', 'start': '08:00', 'end': '16:30',
                                                          'pause': 30, 'location': 'remote'}))
        assert m['current'] == 39.0
        assert m['changes'] == [{'datum': '2026-03-11', 'net': 8.0, 'delta': 0.0, 'soll': 8.0, 'kind': 'after'}]

    def test_a_day_the_statement_did_not_credit_counts_fully(self, monitored):
        """Another reported case: the statement says "not at work" (nothing credited), 8 h are entered: +8."""
        st = monitored.post('/api/pdf/import', json={'sessions': [], 'flex_balance': dict(FLEX, key_date='2026-03-12')}).get_json()
        m = monitor(monitored.post('/api/protokoll', json={'datum': '2026-03-11', 'start': '08:00', 'end': '16:30',
                                                          'pause': 30, 'location': 'remote'}))
        assert m['current'] == 47.0 and m['corrections'] == 8.0

    def test_the_page_shows_the_change_after_saving_and_deleting(self):
        save = JS[JS.index('async function handleProtokoll'):JS.index('async function handleDelete')]
        delete = JS[JS.index('async function handleDelete'):JS.index('function setEditMode')]
        assert 'flexSavedNote(flexBefore, flexAfter)' in save and 'flexSavedNote(flexBefore, null)' in delete

    def test_the_preview_names_the_reason(self):
        body = JS[JS.index('function updateFlexPreview'):]
        assert 'flexReason(r)' in body[:body.index('\n}\n')]
        assert 'data-fmon="changes"' in JS


# ── importing several statements at once keeps corrected days ───────────────

def batch(client, sessions, flex=None):
    month = {'year': 2026, 'month': 3, 'filename': 'TimeStatement_20260301_20260313.pdf', 'sessions': sessions,
             'flex_balance': flex, 'confirmed': True}
    resp = client.post('/api/pdf/batch/import', json={'months': [month]})
    assert resp.status_code == 200, resp.get_json()
    body = resp.get_json()
    assert body['results'][0]['status'] == 'imported', body['results']
    return body['state']


class TestBatchImport:
    def corrected(self, client):
        """11 March was imported and then corrected by hand (e.g. a missing clock-out filled in)."""
        client.post('/api/delete_all_entries')
        sessions = [{'date': '2026-03-11', 'start_time': '08:00', 'end_time': '18:00', 'is_remote': False}]
        st = client.post('/api/pdf/import', json={'sessions': sessions, 'flex_balance': FLEX}).get_json()['state']
        e = st['daily_records']['2026-03-11'][0]
        client.put(f"/api/update/{e['id']}", json={'datum': '2026-03-11', 'start': '08:00', 'end': '15:00', 'pause': 30,
                                                   'location': 'office'})

    def test_a_corrected_day_stays_when_the_statement_has_no_booking_for_it(self, client):
        self.corrected(client)
        st = batch(client, [{'date': '2026-03-12', 'start_time': '08:00', 'end_time': '16:30', 'is_remote': True}])
        day = st['daily_records']['2026-03-11']
        assert [(e['startTime'], e['endTime'], e.get('edited')) for e in day] == [('08:00', '15:00', True)]

    def test_a_corrected_day_is_replaced_when_the_statement_has_the_corrected_booking(self, client):
        self.corrected(client)
        st = batch(client, [{'date': '2026-03-11', 'start_time': '08:00', 'end_time': '15:30', 'is_remote': False}])
        day = st['daily_records']['2026-03-11']
        assert [(e['startTime'], e['endTime'], e.get('edited'), e['location']) for e in day] == [('08:00', '15:30', None, 'office')]

    def test_unchanged_imports_are_replaced_as_before(self, client):
        self.corrected(client)
        st = batch(client, [{'date': '2026-03-09', 'start_time': '08:00', 'end_time': '16:30', 'is_remote': True}])
        assert [(e['startTime'], e['location']) for e in st['daily_records']['2026-03-09']] == [('08:00', 'remote')]

    def test_an_earlier_key_date_of_the_same_month_does_not_replace_the_balance(self, client):
        self.corrected(client)
        st = batch(client, [{'date': '2026-03-09', 'start_time': '08:00', 'end_time': '16:30', 'is_remote': True}],
                   flex=dict(FLEX, total=20.0, key_date='2026-03-06'))
        assert st['gleitzeit_saldo']['total'] == 39.0

    def test_a_newer_key_date_replaces_the_balance_and_drops_carried_hours(self, client):
        self.corrected(client)
        st = batch(client, [{'date': '2026-03-09', 'start_time': '08:00', 'end_time': '16:30', 'is_remote': True}],
                   flex=dict(FLEX, total=45.0, key_date='2026-03-13', carried=5.0, carried_until='2026-03-31'))
        assert st['gleitzeit_saldo']['total'] == 45.0 and 'carried' not in st['gleitzeit_saldo']



# ── above 60 h and below -40 h / -60 h ─────────────────────────────────────

class TestCapAndNegative:
    def test_below_sixty_nothing_is_cut_off(self):
        assert compute(state(59.0), today=MONDAY)['cap_info'] is None

    def test_above_sixty_the_hours_above_are_named(self):
        m = compute(state(62.0), today=MONDAY)
        assert m['cap_info'] == {'over_now': 2.0}
        assert m['status'] == 'red_pos' and m['notify']['required'] is True

    def test_exactly_sixty_is_not_cut(self):
        assert compute(state(60.0), today=MONDAY)['cap_info'] is None

    def test_no_negative_notice_from_minus_forty_on(self):
        assert compute(state(-40.0), today=MONDAY)['negative'] is None

    def test_below_minus_forty_is_yellow_with_the_hours_to_make_up(self):
        m = compute(state(-46.0), today=MONDAY)                                     # 12 open days
        assert m['status'] == 'yellow_neg'
        assert m['negative'] == {'status': 'yellow_neg', 'need': 6.0, 'per_day': 0.5, 'reachable': True}

    def test_below_minus_sixty_is_red(self):
        m = compute(state(-61.0), today=MONDAY)
        assert m['negative']['status'] == 'red_neg' and m['negative']['need'] == 21.0

    def test_too_far_below_to_make_up_this_month(self):
        m = compute(state(-80.0), today=MONDAY)                                     # 12 days x 2 h at most
        assert m['negative']['need'] == 40.0 and m['negative']['reachable'] is False

    def test_the_page_has_both_notices_in_both_languages(self):
        for key in ('fmon_cap_now', 'fmon_negative', 'fmon_negative_red', 'fmon_negative_need',
                    'fmon_negative_unreachable'):
            assert key in keys(language_block('de')) and key in keys(language_block('en')), key
        assert 'data-fmon="cap"' in JS and 'data-fmon="negative"' in JS
        assert 'data-fmon="forecast"' not in JS and 'fmon_forecast' not in JS
