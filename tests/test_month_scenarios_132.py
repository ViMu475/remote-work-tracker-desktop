"""Release 1.3.2: realistic month scenarios end to end (December 2026, "today" = Sunday 06.12.2026 10:00).

Every scenario goes through the real routes (statement PDF analysed and imported, entries typed with seconds, edited,
deleted, findings checked) and is summed up in a snapshot of the same form as the Android test MonthScenarioTest:
day IZ and split (rendered by the functions of app.js), entries, month totals, quota, flextime monitor, findings.
With RW_SCENARIO_OUT set, the snapshots are written to that file (JSON) so both platforms can be compared value by
value. All values are INVENTED (no person, no real statement).

    S1 statement for 01.-02.12., the other days typed: seconds and MM:SS break, a mixed entry with H:MM:SS remote
       share, a day with a remote morning and an office afternoon
    S2 typed entries first, then a statement (same times: confirmed, other times: kept and reported), a newer
       statement that extends the range (corrects, adds, newer balance), the older one again
    S3 edit and delete with seconds, an edited import (flag "edited", correction against the credited hours)
    S4 rounding edges (8:00:17 / 8:00:18), overnight entry, break rule at 6 h and 9 h +-1 s (November)
    S5 statement check: findings, fixed by typed entries, checked and unchecked, IZ = credited hours
    S6 month switch November / December, CSV export and monthly report with seconds
"""
import io
import json
import os
import shutil
import subprocess

import pdfplumber
import pytest
from freezegun import freeze_time
from reportlab.pdfgen import canvas

from services.calculation import parse_clock as clock_seconds
from services.timeexact import entry_net_seconds, entry_remote_seconds, minutes_to_seconds
from tests.test_deep_diff_fixes import _function, _js
from tests.test_industrial_time import PURE, _translations

pytestmark = pytest.mark.skipif(shutil.which('node') is None, reason='node not installed')

TODAY = '2026-12-06 10:00:00'
WEEKDAYS = ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU']


# ---- fictional statements ---------------------------------------------------------------------------------

def _num(hours):
    return f'{abs(hours):.2f}'.replace('.', ',') + ('-' if hours < 0 else '')


def statement_lines(key_date, days, flex, messages=()):
    """A statement of December 2026. days: {day: (credited, [(start, end, hrs, 'Remote Work'|'At work'), ...])}."""
    from datetime import date
    out = ['TimeStatement', 'from 01.12.2026 to 31.12.2026', 'Day from to Hrs Plnd Skel. Time Flex OT']
    for day in sorted(days):
        credited, bookings = days[day]
        label = f'{day:02d} {WEEKDAYS[date(2026, 12, day).weekday()]}'
        if not bookings:
            out.append(f'{label} {_num(0)} {_num(8)} {_num(0)} {_num(-8)} {_num(0)} ZA01')
            continue
        start, end, hrs, kind = bookings[0]
        out.append(f'{label} Time Postings : {kind} {start} {end} {_num(hrs)} {_num(8)} {_num(credited)} '
                   f'{_num(credited - 8)} {_num(0)} ZA01')
        out += [f'Time Postings : {k} {s} {e} {_num(h)}' for s, e, h, k in bookings[1:]]
    out.append(f'Monthly Overview for Key Date {key_date}')
    out += [f'Flex. Bal. Prev. Period {_num(flex[0])}', f'Flextime Bal. Curr. Period {_num(flex[1])}',
            f'Flextime Balance Total {_num(flex[2])}']
    return out + list(messages)


def pdf_bytes(lines):
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer)
    y = 800
    for line in lines:
        c.setFont('Helvetica', 8)
        c.drawString(30, y, line)
        y -= 13
    c.save()
    return buffer.getvalue()


R, O = 'Remote Work', 'At work'
# S1: 01.12. remote, 02.12. office in two bookings (the 45 min between them are the break)
P1 = statement_lines('02.12.2026', {1: (8.25, [('07:30', '16:15', 8.75, R)]),
                                    2: (8.25, [('08:00', '12:00', 4.0, O), ('12:45', '17:00', 4.25, O)])},
                     (12.5, 0.5, 13.0))
# S2: the first statement (01.-02.12.) and a newer one (01.-04.12.) with a corrected 01.12.
P2A = statement_lines('02.12.2026', {1: (8.0, [('08:00', '16:30', 8.5, O)]), 2: (8.0, [('08:00', '16:30', 8.5, R)])},
                      (5.0, 0.0, 5.0))
P2B = statement_lines('04.12.2026', {1: (8.25, [('08:00', '16:45', 8.75, O)]), 2: (8.08, [('07:55', '16:30', 8.58, R)]),
                                     3: (7.75, [('07:45', '16:00', 8.25, R)]), 4: (8.42, [('08:10', '17:05', 8.92, O)])},
                      (5.0, 0.5, 5.5))
# S5: only morning, no booking, hours column differs, a 2 h gap
P5 = statement_lines('04.12.2026', {1: (4.5, [('08:00', '12:30', 4.5, R)]), 2: (0.0, []),
                                    3: (8.0, [('08:00', '16:30', 8.8, O)]),
                                    4: (8.0, [('08:00', '11:00', 3.0, R), ('13:00', '18:00', 5.0, O)])},
                     (-2.0, -3.5, -5.5))


# ---- driver -----------------------------------------------------------------------------------------------

SHOWN = """
(days => {
    const out = {};
    for (const [datum, list] of Object.entries(days)) {
        const info = industrialByDay(list)[datum];
        const day = industrialDay(list);
        out[datum] = {iz: centiText(day.centi), split: day.mixed ? [centiText(day.remoteCenti), centiText(day.officeCenti)] : null,
                      exact: durationText(info.day.seconds), first: info.first.startTime,
                      marks: list.map(e => industrialHtml(e, info).mark.includes('iz-dashed') ? 'dashed' : 'day')};
    }
    return out;
})
"""


def rendered(days):
    """IZ, split and marks of every day as the entry list of app.js shows them."""
    if not days:
        return {}
    js = _js()
    script = '\n'.join(["let trackerState = {language: 'de'};", _translations(js), *(_function(js, n) for n in PURE),
                        f'console.log(JSON.stringify({SHOWN}({json.dumps(days)})));'])
    return json.loads(subprocess.run(['node', '-'], input=script, capture_output=True, text=True, encoding='utf-8',
                                     check=True).stdout)


def de2(value):
    text = f'{value:.2f}'.replace('.', ',')
    return '0,00' if text == '-0,00' else text


class Driver:
    def __init__(self, client):
        self.c = client
        self.last = None

    def state(self):
        return self.c.get('/api/state').get_json()

    def add(self, datum, start, end, pause, location, remote=''):
        r = self.c.post('/api/protokoll', json={'datum': datum, 'start': start, 'end': end, 'pause': pause,
                                                'location': location, 'remote': remote}).get_json()
        assert r['success'], r['message']
        return r

    def entry(self, datum, start):
        return next(e for e in self.state()['daily_records'][datum] if e['startTime'] == start)

    def edit(self, datum, start, new_start, new_end, pause, location, remote=''):
        eid = self.entry(datum, start)['id']
        r = self.c.put(f'/api/update/{eid}', json={'datum': datum, 'start': new_start, 'end': new_end, 'pause': pause,
                                                    'location': location, 'remote': remote}).get_json()
        assert r['success'], r['message']
        return r

    def delete(self, datum, start):
        r = self.c.delete(f"/api/delete/{self.entry(datum, start)['id']}").get_json()
        assert r['success'], r['message']

    def ack(self, date, code, on=True):
        r = self.c.post('/api/statement_check/ack' if on else '/api/statement_check/unack',
                        json={'date': date, 'code': code}).get_json()
        assert r['success']

    def import_statement(self, lines):
        analysis = self.c.post('/api/pdf/analyze', data={'file': (io.BytesIO(pdf_bytes(lines)), 'TimeStatement.pdf')},
                               content_type='multipart/form-data').get_json()
        assert analysis['success']
        r = self.c.post('/api/pdf/import', json=analysis).get_json()
        self.last = {'added': r['imported_count'], 'corrected': r['updated_count'], 'confirmed': r['confirmed_count'],
                     'errors': r['errors'],
                     'findings': [f"{f['date']}|{f['code']}" for f in analysis.get('checks') or []]}
        return self.last

    def after(self, result, month_key):
        """The snapshot after an import, with the import's result."""
        return dict(self.snapshot(month_key), result=result)

    def view(self, year, month_name):
        assert self.c.post('/api/view/month', json={'month': month_name, 'year': year}).get_json()['success']

    def snapshot(self, month_key):
        st = self.state()
        days = {d: sorted(es, key=lambda e: clock_seconds(e['startTime'])) for d, es in st['daily_records'].items()
                if d.startswith(month_key + '-')}
        shown = rendered(days)
        out_days = {}
        for d in sorted(days):
            entries = days[d]
            out_days[d] = {
                'iz': shown[d]['iz'], 'split': shown[d]['split'], 'exact': shown[d]['exact'],
                'netSeconds': sum(entry_net_seconds(e) for e in entries),
                'remoteSeconds': sum(entry_remote_seconds(e) for e in entries),
                'entries': ['|'.join([e['startTime'], e['endTime'], str(minutes_to_seconds(e['pauseMinutes'])),
                                      str(entry_net_seconds(e)), str(entry_remote_seconds(e)), e.get('location') or '',
                                      'pdf' if e.get('source') == 'pdf_import' else 'manual',
                                      'edited' if e.get('edited') else '', 'warn' if e.get('pauseWarning') else ''])
                            for e in entries]}
        m, q = st['current_month_data'], st['dashboard']['quota']
        month = {'key': f"{m['jahr']}-{list_month(m['monat']):02d}",
                 'istSeconds': round(m['ist_arbeitszeit_laufend'] * 3600),
                 'remoteSeconds': round(m['ist_remote_stunden_laufend'] * 3600),
                 'soll': de2(m['soll_stunden_gesamt']), 'maxRemote': de2(m['max_remote_stunden']),
                 'ist': de2(st['dashboard']['hours']['actual']), 'remote': de2(q['remote']),
                 'quotaPct': de2(q['used_pct']), 'room': de2(q['room'])}
        fm = st['flex_monitor']
        flex = None
        if fm.get('available'):
            flex = {'current': de2(fm['current']), 'since': de2(fm['since_statement']),
                    'corrections': de2(fm['corrections']), 'countedUntil': fm['counted_until'],
                    'usualStart': fm['usual_start'], 'room': de2(fm['plan']['room']),
                    'endBalance': de2(fm['plan']['end_balance']), 'reachable': fm['plan']['reachable'],
                    'unrecorded': fm['unrecorded_days'],
                    'changes': [f"{c['datum']} {c['kind']} {de2(c['delta'])}" for c in fm['changes']],
                    'plan': [f"{p['datum']} {de2(p['max_net'])} {p['latest_end']}" for p in fm['plan']['days']]}
        checks = (st.get('statement_checks') or {}).get(month_key) or {}
        acked = set(checks.get('acknowledged') or [])
        findings = [f"{f['date']}|{f['code']}|{f['level']}|{'checked' if f['date'] + '|' + f['code'] in acked else 'open'}"
                    for f in checks.get('findings') or []]
        return {'days': out_days, 'month': month, 'flex': flex, 'findings': findings}


def list_month(name):
    from config import Config
    return Config.MONATS_NUMMERN[name]


# ---- the scenarios ----------------------------------------------------------------------------------------

def run_s1(d):
    d.state()
    snaps = {'S1.import': d.after(d.import_statement(P1), '2026-12')}
    d.add('2026-12-03', '07:15:30', '11:45:15', '0', 'remote')
    d.add('2026-12-03', '12:30:00', '16:47:44', '15:30', 'office')
    d.add('2026-12-04', '07:58:41', '16:43:05', '30:20', 'mixed', '4:12:33')
    snaps['S1.month'] = d.snapshot('2026-12')
    return snaps


def run_s2_s3(d):
    d.state()
    snaps = {}
    d.add('2026-12-01', '08:00', '16:30', '30', 'office')
    d.add('2026-12-02', '08:00:17', '16:30:00', '30', 'remote')
    d.add('2026-12-03', '07:45:00', '16:00:30', '30:00', 'remote')
    snaps['S2.manual'] = d.snapshot('2026-12')
    snaps['S2.statementA'] = d.after(d.import_statement(P2A), '2026-12')
    d.delete('2026-12-02', '08:00:17')
    snaps['S2.deleted'] = d.snapshot('2026-12')
    snaps['S2.statementB'] = d.after(d.import_statement(P2B), '2026-12')
    snaps['S2.olderAgain'] = d.after(d.import_statement(P2A), '2026-12')
    snaps['S2.newerAgain'] = d.after(d.import_statement(P2B), '2026-12')
    # S3: edit and delete with seconds
    d.edit('2026-12-03', '07:45', '07:44:50', '16:00:00', '30', 'remote')
    snaps['S3.editManual'] = d.snapshot('2026-12')
    d.edit('2026-12-04', '08:10', '08:10:00', '17:20:30', '30', 'office')
    snaps['S3.editImport'] = d.snapshot('2026-12')
    d.delete('2026-12-04', '08:10')
    snaps['S3.deleteImport'] = d.snapshot('2026-12')
    return snaps


S4_ENTRIES = [('2026-11-16', '08:00:00', '16:30:17', '30', 'remote', ''),
              ('2026-11-17', '08:00:00', '16:30:18', '30', 'remote', ''),
              ('2026-11-18', '22:15:10', '06:05:40', '45:00', 'remote', ''),
              ('2026-11-19', '08:00:00', '14:00:00', '0', 'remote', ''),
              ('2026-11-20', '08:00:00', '13:59:59', '0', 'remote', ''),
              ('2026-11-23', '08:00:00', '14:00:01', '29:59', 'remote', ''),
              ('2026-11-24', '08:00:00', '14:00:01', '30:00', 'remote', ''),
              ('2026-11-25', '07:00:00', '16:00:00', '30:00', 'remote', ''),
              ('2026-11-26', '07:00:00', '15:59:59', '30', 'remote', ''),
              ('2026-11-27', '07:00:00', '16:00:01', '44:59', 'remote', ''),
              ('2026-11-30', '07:00:00', '16:00:01', '45:00', 'mixed', '3:59:59')]


def run_s4(d):
    d.state()
    for args in S4_ENTRIES:
        d.add(*args)
    d.view(2026, 'November')
    return {'S4.november': d.snapshot('2026-11')}


def run_s5(d):
    d.state()
    snaps = {'S5.import': d.after(d.import_statement(P5), '2026-12')}
    d.add('2026-12-02', '08:00:00', '16:30:45', '30', 'remote')
    d.add('2026-12-01', '13:15:00', '17:00:20', '0', 'office')
    snaps['S5.fixed'] = d.snapshot('2026-12')
    d.ack('2026-12-03', 'HOURS_MISMATCH')
    snaps['S5.checked'] = d.snapshot('2026-12')
    d.ack('2026-12-03', 'HOURS_MISMATCH', on=False)
    snaps['S5.unchecked'] = d.snapshot('2026-12')
    d.edit('2026-12-04', '13:00', '13:00:00', '18:20:30', '0', 'office')
    snaps['S5.editImport'] = d.snapshot('2026-12')
    d.delete('2026-12-01', '13:15')
    snaps['S5.deleteFix'] = d.snapshot('2026-12')
    return snaps


def run_s6(d):
    snaps = run_s1(d)
    d.add('2026-11-27', '07:30:00', '15:45:45', '30:15', 'office')
    d.add('2026-11-30', '08:00:00', '16:30:30', '30', 'remote')
    d.view(2026, 'November')
    snaps = {'S6.november': d.snapshot('2026-11')}
    d.view(2026, 'Dezember')
    snaps['S6.december'] = d.snapshot('2026-12')
    return snaps


@pytest.fixture
def fresh(tmp_path, app):
    """A factory for clients on an empty state file (created on the first request, "today" = 06.12.2026)."""
    import routes.api as api
    counter = iter(range(100))

    def make():
        api.state_service.data_file = str(tmp_path / f'state_{next(counter)}.json')
        return app.test_client()
    return make


def all_snapshots(fresh):
    out = {}
    for run in (run_s1, run_s2_s3, run_s4, run_s5, run_s6):
        out.update(run(Driver(fresh())))
    return out


@pytest.fixture
def snaps(fresh):
    with freeze_time(TODAY):
        return all_snapshots(fresh)


def entries_of(snap, day):
    return snap['days'][day]['entries']


# ---- S1 -----------------------------------------------------------------------------------------------------

class TestS1StatementThenTyped:
    def test_import_of_the_first_days(self, snaps):
        s = snaps['S1.import']
        assert s['result'] == {'added': 3, 'corrected': 0, 'confirmed': 0, 'errors': [], 'findings': []}

    def test_days(self, snaps):
        days = snaps['S1.month']['days']
        assert (days['2026-12-01']['iz'], days['2026-12-01']['split']) == ('8,25', None)       # = credited 8,25
        assert entries_of(snaps['S1.month'], '2026-12-01') == ['07:30|16:15|1800|29700|29700|remote|pdf||']
        assert days['2026-12-02']['iz'] == '8,25' and days['2026-12-02']['split'] is None       # gap 45 min = the break
        assert entries_of(snaps['S1.month'], '2026-12-02') == ['08:00|12:00|0|14400|0|office|pdf||',
                                                              '12:45|17:00|0|15300|0|office|pdf||']
        # remote morning + office afternoon: 30719 s -> 8,53; R 16185 s -> 4,50; B = 8,53 - 4,50 = 4,03 (not 4,04)
        assert (days['2026-12-03']['netSeconds'], days['2026-12-03']['iz'], days['2026-12-03']['split']) == \
            (30719, '8,53', ['4,50', '4,03'])
        assert entries_of(snaps['S1.month'], '2026-12-03') == ['07:15:30|11:45:15|0|16185|16185|remote|manual||',
                                                              '12:30|16:47:44|930|14534|0|office|manual||']
        assert days['2026-12-03']['exact'] == '8:31:59'
        # mixed entry: 29644 s -> 8,23; remote 4:12:33 = 15153 s -> 4,21; B = 4,02 (office alone would be 4,03)
        assert (days['2026-12-04']['iz'], days['2026-12-04']['split']) == ('8,23', ['4,21', '4,02'])
        assert entries_of(snaps['S1.month'], '2026-12-04') == ['07:58:41|16:43:05|1820|29644|15153|mixed|manual||']

    def test_month(self, snaps):
        m = snaps['S1.month']['month']
        assert (m['istSeconds'], m['remoteSeconds']) == (119763, 61038)
        # remote 61038 s = 16,955 h is shown as 16,96: the room is 65,60 - 16,96 = 48,64 (what the user sees)
        assert m == dict(m, soll='164,00', maxRemote='65,60', ist='33,27', remote='16,96', quotaPct='10,34', room='48,64')

    def test_flextime(self, snaps):
        f = snaps['S1.month']['flex']
        # 13,00 + (30719 - 28800) + (29644 - 28800) s = 13,7675 h
        assert (f['current'], f['since'], f['corrections'], f['countedUntil']) == ('13,77', '0,77', '0,00', '2026-12-02')
        assert f['changes'] == ['2026-12-03 after 0,53', '2026-12-04 after 0,23']
        assert (f['room'], f['endBalance'], f['reachable'], f['unrecorded']) == ('26,23', '40,00', True, [])
        assert f['usualStart'] == '07:58:41'               # median start of 01.-04.12.
        assert len(f['plan']) == 17 and f['plan'][0] == '2026-12-07 9,54 18:15:41'
        assert f['plan'][-1] == '2026-12-31 5,54 13:30:41'  # 31.12. is a half day


# ---- S2 / S3 ------------------------------------------------------------------------------------------------

class TestS2TypedThenStatements:
    def test_typed_days(self, snaps):
        days = snaps['S2.manual']['days']
        assert [days[d]['iz'] for d in sorted(days)] == ['8,00', '8,00', '7,76']    # 28783 s -> 7,9953 -> 8,00

    def test_first_statement_confirms_same_times_and_reports_other_times(self, snaps):
        s = snaps['S2.statementA']
        assert s['result']['confirmed'] == 1 and (s['result']['added'], s['result']['corrected']) == (0, 0)
        # whole minutes in the statement, 17 seconds more typed: kept and reported, never replaced
        assert s['result']['errors'] == ['2026-12-02: Eigener Eintrag 08:00:17-16:30 weicht vom Nachweis 08:00-16:30 ab – bitte prüfen']
        assert entries_of(s, '2026-12-01') == ['08:00|16:30|1800|28800|0|office|pdf||']
        assert entries_of(s, '2026-12-02') == ['08:00:17|16:30|1800|28783|28783|remote|manual||']
        assert s['flex']['current'] == '4,76'          # 5,00 + (27930 - 28800) s after the key date

    def test_newer_statement_extends_and_corrects(self, snaps):
        s = snaps['S2.statementB']
        assert {k: s['result'][k] for k in ('added', 'corrected', 'confirmed')} == {'added': 2, 'corrected': 1, 'confirmed': 0}
        assert s['result']['errors'] == ['2026-12-03: Eigener Eintrag 07:45-16:00:30 weicht vom Nachweis 07:45-16:00 ab – bitte prüfen']
        assert entries_of(s, '2026-12-01') == ['08:00|16:45|1800|29700|0|office|pdf||']
        assert [s['days'][d]['iz'] for d in sorted(s['days'])] == ['8,25', '8,08', '7,76', '8,42']   # = credited
        # newer balance; the typed 03.12. is 30 s above the credited 7,75 h: a correction of +0,01
        assert (s['flex']['current'], s['flex']['countedUntil'], s['flex']['corrections']) == ('5,51', '2026-12-04', '0,01')

    def test_older_statement_again_keeps_the_newer_balance(self, snaps):
        s = snaps['S2.olderAgain']
        # documented: a statement is the authority for its own bookings, the older one corrects them back ...
        assert (s['result']['corrected'], s['result']['added'], s['result']['errors']) == (2, 0, [])
        assert entries_of(s, '2026-12-01') == ['08:00|16:30|1800|28800|0|office|pdf||']
        # ... but never the balance: key date 04.12. stays
        assert (s['flex']['countedUntil'], s['flex']['current']) == ('2026-12-04', '5,51')
        n = snaps['S2.newerAgain']
        assert entries_of(n, '2026-12-01') == ['08:00|16:45|1800|29700|0|office|pdf||']
        assert n['days'] == snaps['S2.statementB']['days']


class TestS3EditDelete:
    def test_edit_typed_entry_with_seconds(self, snaps):
        s = snaps['S3.editManual']
        assert entries_of(s, '2026-12-03') == ['07:44:50|16:00|1800|27910|27910|remote|manual||']
        # 10 s above the credited 7,75 h: within the 18 s of the statement's resolution, no correction
        assert (s['days']['2026-12-03']['iz'], s['flex']['corrections'], s['flex']['current']) == ('7,75', '0,00', '5,50')

    def test_edit_imported_entry(self, snaps):
        s = snaps['S3.editImport']
        # 9:10:30 gross needs 45 min: break warning; flag "edited"; 31230 - 30312 s = +0,255 h -> +0,26
        assert entries_of(s, '2026-12-04') == ['08:10|17:20:30|1800|31230|0|office|pdf|edited|warn']
        assert s['days']['2026-12-04']['iz'] == '8,68'
        assert (s['flex']['corrections'], s['flex']['current']) == ('0,26', '5,76')
        assert s['flex']['changes'] == ['2026-12-04 correction 0,26']

    def test_delete_imported_entry(self, snaps):
        s = snaps['S3.deleteImport']
        assert '2026-12-04' not in s['days']
        assert (s['flex']['current'], s['month']['istSeconds']) == ('5,50', 29700 + 29100 + 27910)


# ---- S4 -----------------------------------------------------------------------------------------------------

class TestS4Edges:
    def test_rounding_edges_and_overnight(self, snaps):
        days = snaps['S4.november']['days']
        assert [days[d]['iz'] for d in ('2026-11-16', '2026-11-17', '2026-11-18')] == ['8,00', '8,01', '7,09']
        assert entries_of(snaps['S4.november'], '2026-11-18') == ['22:15:10|06:05:40|2700|25530|25530|remote|manual||']

    def test_break_rule_to_the_second(self, snaps):
        warn = {d: v['entries'][0].endswith('|warn') for d, v in snaps['S4.november']['days'].items()}
        assert warn == {'2026-11-16': False, '2026-11-17': False, '2026-11-18': False,
                        '2026-11-19': True,    # 6:00:00 without break
                        '2026-11-20': False,   # 5:59:59
                        '2026-11-23': True,    # 6:00:01 with 29:59
                        '2026-11-24': False,   # 6:00:01 with 30:00
                        '2026-11-25': True,    # 9:00:00 with 30:00
                        '2026-11-26': False,   # 8:59:59 with 30:00
                        '2026-11-27': True,    # 9:00:01 with 44:59
                        '2026-11-30': False}   # 9:00:01 with 45:00

    def test_november(self, snaps):
        s = snaps['S4.november']
        assert s['days']['2026-11-30']['split'] == ['4,00', '4,25']          # 3:59:59 remote -> 4,00
        assert s['month'] == dict(s['month'], key='2026-11', soll='168,00', maxRemote='67,20', ist='79,60',
                                  remote='75,35', quotaPct='44,85', room='-8,15')
        assert (s['month']['istSeconds'], s['month']['remoteSeconds']) == (286569, 271267)
        assert s['flex'] is None


# ---- S5 -----------------------------------------------------------------------------------------------------

class TestS5StatementCheck:
    def test_findings_of_the_statement(self, snaps):
        s = snaps['S5.import']
        assert s['result']['findings'] == ['2026-12-01|ONLY_MORNING', '2026-12-02|NO_BOOKING',
                                           '2026-12-03|HOURS_MISMATCH', '2026-12-04|LONG_GAP']
        assert s['findings'] == ['2026-12-01|ONLY_MORNING|red|open', '2026-12-02|NO_BOOKING|red|open',
                                 '2026-12-03|HOURS_MISMATCH|yellow|open', '2026-12-04|LONG_GAP|yellow|open']

    def test_iz_of_imported_days_is_the_credited_time(self, snaps):
        days = snaps['S5.import']['days']
        assert {d: v['iz'] for d, v in days.items()} == {'2026-12-01': '4,50', '2026-12-03': '8,00', '2026-12-04': '8,00'}
        assert days['2026-12-04']['split'] == ['3,00', '5,00']
        assert snaps['S5.import']['flex']['current'] == '-5,50'

    def test_typed_entries_settle_the_red_days(self, snaps):
        s = snaps['S5.fixed']
        assert s['findings'][:2] == ['2026-12-01|ONLY_MORNING|red|checked', '2026-12-02|NO_BOOKING|red|checked']
        assert s['days']['2026-12-02']['iz'] == '8,01' and s['days']['2026-12-01']['split'] == ['4,50', '3,76']
        # corrections against the credited hours: 01.12. +13520 s, 02.12. +28845 s
        assert (s['flex']['corrections'], s['flex']['current']) == ('11,77', '6,27')

    def test_check_and_uncheck(self, snaps):
        assert snaps['S5.checked']['findings'][2] == '2026-12-03|HOURS_MISMATCH|yellow|checked'
        assert snaps['S5.unchecked']['findings'][2] == '2026-12-03|HOURS_MISMATCH|yellow|open'

    def test_edited_import_keeps_the_yellow_finding(self, snaps):
        s = snaps['S5.editImport']
        assert s['findings'][3] == '2026-12-04|LONG_GAP|yellow|open'
        assert entries_of(s, '2026-12-04')[1] == '13:00|18:20:30|0|19230|0|office|pdf|edited|'
        assert s['flex']['current'] == '6,61'

    def test_deleting_the_fix_keeps_the_check(self, snaps):
        # documented: "checked" is not taken back when the typed entry that settled the day is deleted
        assert snaps['S5.deleteFix']['findings'][0] == '2026-12-01|ONLY_MORNING|red|checked'


# ---- S6 -----------------------------------------------------------------------------------------------------

class TestS6MonthsAndExports:
    def test_month_switch(self, snaps):
        n, d = snaps['S6.november'], snaps['S6.december']
        assert n['month'] == dict(n['month'], key='2026-11', ist='15,77', remote='8,01', quotaPct='4,77', room='59,19')
        assert d['month'] == snaps['S1.month']['month'] and d['days'] == snaps['S1.month']['days']
        assert d['flex'] == snaps['S1.month']['flex']           # the monitor is about today, not the viewed month

    def test_csv_and_monthly_report_show_the_seconds(self, fresh):
        with freeze_time(TODAY):
            december = fresh()
            run_s1(Driver(december))
            csv_text = december.get('/api/export/daily_csv').data.decode('utf-8-sig')
            report = december.get('/api/report/monthly_pdf').data
        assert '2026-12-03,07:15:30,11:45:15,0,4.50,4.50' in csv_text
        assert '2026-12-03,12:30,16:47:44,15:30,' in csv_text                  # break with seconds as M:SS
        assert '2026-12-04,07:58:41,16:43:05,30:20,4.21,8.23' in csv_text
        with pdfplumber.open(io.BytesIO(report)) as pdf:
            text = '\n'.join(p.extract_text() or '' for p in pdf.pages)
        assert '04.12.2026: 07:58:41-16:43:05 Pause 30:20 min | Remote 4,21h | Gesamt 8,23h' in text
        assert '03.12.2026: 12:30-16:47:44 Pause 15:30 min' in text
        assert 'Ist Arbeitszeit: 33,27' in text and 'Ist Remote: 16,96' in text


def test_write_snapshots(snaps):
    """The snapshots for the comparison with the Android app (RW_SCENARIO_OUT)."""
    assert len(snaps) == 20
    out = os.environ.get('RW_SCENARIO_OUT')
    if out:
        with open(out, 'w', encoding='utf-8') as f:
            json.dump({'platform': 'desktop', 'snapshots': snaps}, f, ensure_ascii=False, indent=1, sort_keys=True)
