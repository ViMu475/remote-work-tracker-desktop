"""Statement check (services/statement_check.py) and what the parser reads for it.

All statements here are INVENTED (year 2031, round times and hours); no value comes from a real statement.
"""
import pytest

from services import statement_check
from services.statement_check import check
from tests.test_pdf_service import _get_pdf_service, _make_statement_pdf

HEAD = ['TimeStatement', 'from 01.07.2031 to 31.07.2031', 'Month: July - 2031',
        'Day from to Hrs Plnd Skel. Flex OT DWS']


def parse(tmp_path, lines, name='TimeStatement_20310701_20310731.pdf'):
    return _get_pdf_service()._parse_sap_timestatement(_make_statement_pdf(tmp_path, name, HEAD + lines))


def day(date, planned=8.0, hours=None, absences=(), incomplete=(), unread=0, credited=None):
    return {'date': date, 'planned': planned, 'credited': credited, 'hours': hours, 'absences': list(absences),
            'incomplete': list(incomplete), 'unread_lines': unread}


def s(date, start, end):
    return {'date': date, 'start_time': start, 'end_time': end, 'is_remote': True}


def codes(findings):
    return [(f['date'], f['code']) for f in findings]


# ── parser: day_info and messages ──────────────────────────────────────────────────────────────────────

class TestParserDayInfo:
    def test_complete_day_lines_give_planned_credited_and_hours(self, tmp_path):
        r = parse(tmp_path, ['01 TU Time Postings : At work 08:00 12:00 4,00 8,00 8,00 0,00 0,00 ZA01',
                             'Time Postings : Remote Work 13:00 17:00 4,00'])
        assert r['success'] and len(r['sessions']) == 2
        (d,) = r['day_info']
        assert d == {'date': '2031-07-01', 'planned': 8.0, 'credited': 8.0, 'hours': 8.0, 'absences': [],
                     'incomplete': [], 'unread_lines': 0}
        assert r['messages'] == []

    def test_a_booking_with_only_a_clock_in_is_no_longer_dropped_silently(self, tmp_path):
        r = parse(tmp_path, ['02 WE Time Postings : At work 08:00 : 0,00 8,00 0,00 8,00- 0,00 ZA01'])
        assert r['sessions'] == []                                    # sessions unchanged: only pairs of times
        (d,) = r['day_info']
        assert d['incomplete'] == [{'missing': 'end', 'start': '08:00', 'end': None, 'type': 'At work', 'is_remote': False}]
        assert d['unread_lines'] == 0 and d['planned'] == 8.0

    def test_a_booking_with_only_a_clock_out(self, tmp_path):
        r = parse(tmp_path, ['02 WE Time Postings : Remote Work : 16:00 0,00 8,00 0,00 8,00- 0,00 ZA01'])
        (d,) = r['day_info']
        assert d['incomplete'] == [{'missing': 'start', 'start': None, 'end': '16:00', 'type': 'Remote Work', 'is_remote': True}]

    def test_an_unknown_booking_line_is_counted_as_unread(self, tmp_path):
        r = parse(tmp_path, ['03 TH Time Postings : Space Walk 08:00 16:00 8,00 8,00 8,00 0,00 0,00 ZA01',
                             'Time Postings : At work'])
        (d,) = r['day_info']
        assert d['unread_lines'] == 2 and d['incomplete'] == []

    def test_absence_types_and_holidays(self, tmp_path):
        r = parse(tmp_path, ['04 FR Leave 08:00 16:00 8,00 8,00 8,00 0,00 0,00 ZA01',
                             '07 MO Flexitime Compensation 08:00 16:00 8,00 8,00 0,00 8,00- 0,00 ZA01',
                             '08 TU Time Postings : At work 08:00 12:00 4,00 8,00 8,00 0,00 0,00 ZA01',
                             'Leave 12:00 16:00 4,00',
                             '15 TU Assumption Day', 'off'])
        by = {d['date']: d for d in r['day_info']}
        assert by['2031-07-04']['absences'] == ['Leave']
        assert by['2031-07-07']['absences'] == ['Flexitime Compensation']
        assert by['2031-07-08']['absences'] == ['Leave'] and by['2031-07-08']['hours'] == 4.0
        assert by['2031-07-15'] == {'date': '2031-07-15', 'planned': 0.0, 'credited': None, 'hours': None,
                                    'absences': ['Assumption Day'], 'incomplete': [], 'unread_lines': 0}

    def test_german_statement(self, tmp_path):
        lines = ['Zeitnachweis', 'vom 01.10.2031 bis 31.10.2031',
                 '01 MI Zeitbuchungen : Anwesend 08:00 : 0,00 8,00 0,00 8,00- 0,00 ZA01',
                 '02 DO Urlaub 08:00 16:00 8,00 8,00 8,00 0,00 0,00 ZA01',
                 'Meldungen', '01.10.2031 Gehen kann nicht abgegrenzt werden Hinweis']
        r = _get_pdf_service()._parse_sap_timestatement(_make_statement_pdf(tmp_path, 'Zeitnachweis_20311001_20311031.pdf', lines))
        by = {d['date']: d for d in r['day_info']}
        assert by['2031-10-01']['incomplete'][0]['missing'] == 'end'
        assert by['2031-10-02']['absences'] == ['Urlaub']
        assert r['messages'] == [{'date': '2031-10-01', 'text': 'Gehen kann nicht abgegrenzt werden'}]
        assert codes(check(r['day_info'], r['sessions'], r['messages'])) == [
            ('2031-10-01', 'INCOMPLETE_BOOKING'), ('2031-10-01', 'SYSTEM_MESSAGE')]

    def test_messages_section_without_type_and_hours_columns(self, tmp_path):
        r = parse(tmp_path, ['01 TU Time Postings : At work 08:00 16:00 8,00 8,00 7,50 0,00 0,00 ZA01',
                             'Monthly Overview for Key Date 01.07.2031',
                             'Flex. Bal. Prev. Period 10,00',
                             'Messages', 'Date Message Hours Type',
                             '01.07.2031 Pair automatically delimited Note',
                             '01.07.2031 Unapproved overtime exists 2,00 Note',
                             '01.07.2031 Page 2/2'])
        assert r['messages'] == [{'date': '2031-07-01', 'text': 'Pair automatically delimited'},
                                 {'date': '2031-07-01', 'text': 'Unapproved overtime exists'}]
        assert r['key_date'] == '2031-07-01'

    def test_existing_outputs_are_unchanged(self, tmp_path):
        r = parse(tmp_path, ['01 TU Time Postings : At work 08:00 16:00 8,00 8,00 7,50 0,00 0,00 ZA01'])
        assert r['sessions'] == [{'date': '2031-07-01', 'start_time': '08:00', 'end_time': '16:00',
                                  'is_remote': False, 'type': 'At work'}]
        assert r['structure']['year'] == 2031 and r['structure']['month'] == 7


# ── the rules ──────────────────────────────────────────────────────────────────────────────────────────

D = '2031-07-01'      # a Tuesday


class TestRules:
    def test_r1_clock_out_and_clock_in_missing(self):
        f = check([day(D, incomplete=[{'missing': 'end', 'start': '08:00'}]),
                   day('2031-07-02', incomplete=[{'missing': 'start', 'end': '16:00'}])], [], [])
        assert codes(f) == [(D, 'INCOMPLETE_BOOKING'), ('2031-07-02', 'INCOMPLETE_BOOKING')]
        assert (f[0]['level'], f[0]['text_de'], f[0]['text_en']) == ('red', 'Gehen fehlt', 'Clock-out missing')
        assert (f[1]['text_de'], f[1]['text_en']) == ('Kommen fehlt', 'Clock-in missing')

    def test_r1_incomplete_booking_on_the_last_day_of_the_month(self, tmp_path):
        r = parse(tmp_path, ['30 WE Time Postings : At work 08:00 16:00 8,00 8,00 8,00 0,00 0,00 ZA01',
                             '31 TH Time Postings : At work 08:00 : 0,00 8,00 0,00 8,00- 0,00 ZA01'])
        assert codes(check(r['day_info'], r['sessions'], r['messages'])) == [('2031-07-31', 'INCOMPLETE_BOOKING')]

    def test_r2_clock_out_cannot_be_delimited_on_any_day(self):
        f = check([day('2031-07-05', planned=0.0)], [], [{'date': '2031-07-05', 'text': 'Clock-out cannot be delimited'}])
        assert codes(f) == [('2031-07-05', 'SYSTEM_MESSAGE')]
        assert f[0]['level'] == 'red' and f[0]['text_de'] == f[0]['text_en'] == 'Clock-out cannot be delimited'

    def test_r2_employee_not_at_work_on_a_working_day(self):
        f = check([day(D)], [s(D, '08:00', '16:00')], [{'date': D, 'text': 'Employee not at work'}])
        assert ('SYSTEM_MESSAGE', 'Employee not at work') in [(x['code'], x['text_en']) for x in f]

    def test_r2_employee_not_at_work_is_no_finding_with_absence_or_on_a_day_off(self):
        msg = [{'date': D, 'text': 'Employee not at work'}, {'date': '2031-07-05', 'text': 'Employee not at work'}]
        assert check([day(D, absences=['Leave']), day('2031-07-05', planned=0.0)], [], msg) == []

    def test_r2_employee_not_at_work_on_a_weekday_without_a_day_line(self):
        f = check([], [], [{'date': D, 'text': 'Employee not at work'}, {'date': '2031-07-05', 'text': 'Employee not at work'}])
        assert codes(f) == [(D, 'SYSTEM_MESSAGE')]                   # 05.07.2031 is a Saturday

    def test_r3_no_booking(self):
        f = check([day(D)], [], [])
        assert codes(f) == [(D, 'NO_BOOKING')]
        assert (f[0]['level'], f[0]['text_de'], f[0]['text_en']) == ('red', 'keine Arbeitszeit gebucht', 'no working time booked')

    def test_r3_not_on_holiday_weekend_or_absence(self, tmp_path):
        r = parse(tmp_path, ['04 FR Leave 08:00 16:00 8,00 8,00 8,00 0,00 0,00 ZA01',
                             '05 SA Leave 08:00 16:00 8,00 0,00 0,00 0,00 0,00 FREI',
                             '15 TU Assumption Day', 'off'])
        assert check(r['day_info'], r['sessions'], r['messages']) == []
        assert check([day('2031-07-05', planned=0.0), day('2031-07-15', planned=0.0, absences=['Holiday'])], [], []) == []

    def test_r4_only_morning_and_only_afternoon(self):
        f = check([day(D, hours=4.0), day('2031-07-02', hours=4.0)],
                  [s(D, '08:00', '12:00'), s('2031-07-02', '13:00', '17:00')], [])
        assert codes(f) == [(D, 'ONLY_MORNING'), ('2031-07-02', 'ONLY_AFTERNOON')]
        assert (f[0]['text_de'], f[0]['text_en']) == ('nur Vormittag gebucht', 'only morning booked')
        assert (f[1]['text_de'], f[1]['text_en']) == ('nur Nachmittag gebucht', 'only afternoon booked')

    def test_r4_booking_ending_exactly_at_13_and_starting_exactly_at_12(self):
        f = check([day(D, hours=5.0), day('2031-07-02', hours=5.0)],
                  [s(D, '08:00', '13:00'), s('2031-07-02', '12:00', '17:00')], [])
        assert codes(f) == [(D, 'ONLY_MORNING'), ('2031-07-02', 'ONLY_AFTERNOON')]

    def test_r4_one_minute_beyond_the_thresholds_is_a_full_day(self):
        assert check([day(D, hours=5.02), day('2031-07-02', hours=5.02)],
                     [s(D, '08:00', '13:01'), s('2031-07-02', '11:59', '17:00')], []) == []

    def test_r4_morning_only_with_half_day_leave_is_fine(self):
        assert check([day(D, hours=4.0, absences=['Leave'])], [s(D, '08:00', '12:00')], []) == []

    def test_r4_thresholds_are_configurable(self):
        settings = {'morning_end': '12:00', 'afternoon_start': '14:00'}
        assert check([day(D, hours=5.0)], [s(D, '08:00', '13:00')], [], settings) == []

    def test_r5_auto_delimited_is_yellow(self):
        f = check([day(D, hours=8.0)], [s(D, '08:00', '16:00')], [{'date': D, 'text': 'Pair automatically delimited'}])
        assert codes(f) == [(D, 'AUTO_DELIMITED')]
        assert f[0]['level'] == 'yellow' and f[0]['text_de'] == 'vom System automatisch geschlossen – Zeiten prüfen'

    def test_r6_gap_of_exactly_90_minutes_is_fine_91_is_not(self):
        f = check([day(D, hours=7.0), day('2031-07-02', hours=7.0)],
                  [s(D, '08:00', '11:00'), s(D, '12:30', '16:30'),
                   s('2031-07-02', '08:00', '11:00'), s('2031-07-02', '12:31', '16:31')], [])
        assert codes(f) == [('2031-07-02', 'LONG_GAP')]
        assert f[0]['level'] == 'yellow'
        assert f[0]['text_de'] == 'Unterbrechung von 1,52 h – prüfen' and f[0]['text_en'] == 'break of 1.52 h – check'

    def test_r6_gap_threshold_is_configurable(self):
        sessions = [s(D, '08:00', '11:00'), s(D, '12:00', '17:00')]
        assert check([day(D, hours=8.0)], sessions, []) == []
        assert codes(check([day(D, hours=8.0)], sessions, [], {'max_gap_minutes': 30})) == [(D, 'LONG_GAP')]

    def test_r7_unread_line(self):
        f = check([day(D, unread=1)], [], [])
        assert (D, 'UNREAD_LINE') in codes(f)
        assert [x['text_de'] for x in f if x['code'] == 'UNREAD_LINE'] == ['Buchungszeile nicht lesbar']

    def test_r8_hours_mismatch(self):
        f = check([day(D, hours=7.0)], [s(D, '08:00', '16:00')], [])
        assert codes(f) == [(D, 'HOURS_MISMATCH')] and f[0]['level'] == 'yellow'
        assert f[0]['text_de'] == 'Stunden weichen vom Nachweis ab'

    def test_r8_tolerance_and_days_with_incomplete_or_unread_lines(self):
        assert check([day(D, hours=8.1)], [s(D, '08:00', '16:00')], []) == []          # exactly 0.1 h: fine
        f = check([day(D, hours=5.0, incomplete=[{'missing': 'end', 'start': '17:00'}]),
                   day('2031-07-02', hours=5.0, unread=1)],
                  [s(D, '08:00', '16:00'), s('2031-07-02', '08:00', '16:00')], [])
        assert 'HOURS_MISMATCH' not in [x['code'] for x in f]

    def test_two_messages_on_the_same_day(self):
        msgs = [{'date': D, 'text': 'Clock-out cannot be delimited'}, {'date': D, 'text': 'Pair automatically delimited'},
                {'date': D, 'text': 'Unapproved overtime exists'}, {'date': D, 'text': 'Flex-time: yellow positive'}]
        f = check([day(D, hours=8.0)], [s(D, '08:00', '16:00')], msgs)
        assert codes(f) == [(D, 'SYSTEM_MESSAGE'), (D, 'AUTO_DELIMITED')]

    def test_one_finding_per_date_and_code(self):
        f = check([day(D, incomplete=[{'missing': 'end', 'start': '08:00'}, {'missing': 'start', 'end': '16:00'}])], [], [])
        assert codes(f) == [(D, 'INCOMPLETE_BOOKING')]
        assert f[0]['text_de'] == 'Gehen fehlt; Kommen fehlt'

    def test_sorted_by_date_then_red_before_yellow(self):
        f = check([day('2031-07-02', hours=8.0), day(D)],
                  [s('2031-07-02', '08:00', '16:00')],
                  [{'date': '2031-07-02', 'text': 'Pair automatically delimited'},
                   {'date': '2031-07-02', 'text': 'Clock-out cannot be delimited'}])
        assert codes(f) == [(D, 'NO_BOOKING'), ('2031-07-02', 'SYSTEM_MESSAGE'), ('2031-07-02', 'AUTO_DELIMITED')]

    def test_a_clean_statement_has_no_findings(self, tmp_path):
        r = parse(tmp_path, ['01 TU Time Postings : At work 08:00 12:00 4,00 8,00 8,00 0,00 0,00 ZA01',
                             'Time Postings : Remote Work 12:30 16:30 4,00',
                             '02 WE Time Postings : Remote Work 08:00 16:30 8,50 8,00 8,00 0,00 0,00 ZA01'])
        assert check(r['day_info'], r['sessions'], r['messages']) == []

    @pytest.mark.parametrize('bad', [None, 'x', [None, 1, {'date': 'nope'}], {'a': 1}])
    def test_damaged_input_gives_no_error(self, bad):
        assert check(bad, bad, bad) == []


# ── stored per month ───────────────────────────────────────────────────────────────────────────────────

class TestStore:
    def test_store_ack_and_recompute(self):
        state = {}
        first = check([day(D), day('2031-07-02', hours=7.0)], [s('2031-07-02', '08:00', '16:00')], [])
        statement_check.store(state, 2031, 7, first, '2031-07-02')
        assert statement_check.acknowledge(state, D, 'NO_BOOKING')
        assert statement_check.acknowledge(state, '2031-07-02', 'HOURS_MISMATCH')
        assert not statement_check.acknowledge(state, D, 'LONG_GAP')          # no such finding
        # a newer statement: the day without booking was corrected, the other finding is still there
        newer = check([day(D, hours=8.0), day('2031-07-02', hours=7.0)],
                      [s(D, '08:00', '16:00'), s('2031-07-02', '08:00', '16:00')], [])
        stored = statement_check.store(state, 2031, 7, newer, '2031-07-03')
        assert codes(stored['findings']) == [('2031-07-02', 'HOURS_MISMATCH')]
        assert stored['acknowledged'] == ['2031-07-02|HOURS_MISMATCH'] and stored['key_date'] == '2031-07-03'
        assert statement_check.open_findings(state) == []

    def test_findings_outside_the_month_are_not_stored(self):
        state = {}
        stored = statement_check.store(state, 2031, 7, check([day('2031-08-01')], [], []))
        assert stored['findings'] == []

    def test_auto_acknowledge_only_the_booking_codes_of_that_day(self):
        state = {}
        f = check([day(D, incomplete=[{'missing': 'end', 'start': '08:00'}])], [],
                  [{'date': D, 'text': 'Clock-out cannot be delimited'}, {'date': D, 'text': 'Pair automatically delimited'}])
        statement_check.store(state, 2031, 7, f)
        assert statement_check.auto_acknowledge(state, D) == ['INCOMPLETE_BOOKING']
        assert {x['code'] for x in statement_check.open_findings(state)} == {'SYSTEM_MESSAGE', 'AUTO_DELIMITED'}
        assert statement_check.open_red_days(state) == [D]
        assert statement_check.auto_acknowledge({}, D) == []

    def test_unacknowledge(self):
        state = {}
        statement_check.store(state, 2031, 7, check([day(D)], [], []))
        statement_check.acknowledge(state, D, 'NO_BOOKING')
        assert statement_check.open_red_days(state) == []
        statement_check.acknowledge(state, D, 'NO_BOOKING', False)
        assert statement_check.open_red_days(state) == [D]

    @pytest.mark.parametrize('raw', [None, [], 'x', {'2031-7': {}}, {'2031-07': 'x'},
                                     {'2031-07': {'findings': [{'date': D, 'code': 'BOGUS'}], 'acknowledged': ['x']}}])
    def test_normalize_damaged_checks(self, raw):
        out = statement_check.normalize_checks(raw)
        assert all(m['findings'] == [] and m['acknowledged'] == [] for m in out.values())


class TestAlignmentWithTheKotlinApps:
    def test_off_is_no_absence_but_the_holiday_name_is(self, tmp_path):
        r = parse(tmp_path, ['15 TU Assumption Day', 'off', '16 WE off'])
        by = {d['date']: d for d in r['day_info']}
        assert by['2031-07-15']['absences'] == ['Assumption Day'] and by['2031-07-16']['absences'] == []

    def test_messages_end_at_the_overview_and_the_appendix(self, tmp_path):
        r = parse(tmp_path, ['01 TU Time Postings : At work 08:00 16:00 8,00 8,00 7,50 0,00 0,00 ZA01',
                             'Messages', '01.07.2031 Pair automatically delimited Note',
                             'Overview for the period from 01.07.2031 to 31.07.2031',
                             '01.07.2031 Something after the section Note',
                             'Appendix for Time Statement'])
        assert [m['text'] for m in r['messages']] == ['Pair automatically delimited']

    def test_same_code_messages_are_joined(self):
        f = check([day(D, hours=8.0)], [s(D, '08:00', '16:00')],
                  [{'date': D, 'text': 'Clock-out cannot be delimited'}, {'date': D, 'text': 'Employee not at work'}])
        assert codes(f) == [(D, 'SYSTEM_MESSAGE')]
        assert f[0]['text_de'] == 'Clock-out cannot be delimited; Employee not at work'

    def test_rules_apply_independently(self):
        f = check([day(D, unread=1), day('2031-07-02', hours=4.0, incomplete=[{'missing': 'end', 'start': '13:30'}])],
                  [s('2031-07-02', '08:00', '12:00')], [])
        assert codes(f) == [(D, 'NO_BOOKING'), (D, 'UNREAD_LINE'),
                            ('2031-07-02', 'INCOMPLETE_BOOKING'), ('2031-07-02', 'ONLY_MORNING')]

    def test_a_statement_with_only_incomplete_bookings_can_still_be_analysed(self, tmp_path):
        pdf = _make_statement_pdf(tmp_path, 'TimeStatement_20310701_20310731.pdf',
                                  HEAD + ['02 WE Time Postings : At work 08:00 : 0,00 8,00 0,00 8,00- 0,00 ZA01'])
        r = _get_pdf_service().analyze_pdf(pdf, allow_ai=False)
        assert r['success'] and r['sessions'] == []
        assert codes(check(r['day_info'], r['sessions'], r['messages'])) == [('2031-07-02', 'INCOMPLETE_BOOKING')]
