"""Release 1.3.3: fixes after the review of 1.3.2 (all values invented).

1. The monthly PDF shows hours stored as text ('7.5' from older backups) like CSV and dashboard, not 0,00.
2. Opening an entry and saving it unchanged keeps its break and remote hours, also when they are no whole
   number of seconds (typed earlier as '45,123' min or '4,123456' h).
3. One rule for typed numbers on server, form and Android: digits with at most one '.' or ',' ('.5' allowed,
   '1e1', '1_0', '+5', '5.', 'inf' not).
4. The form checks the remote hours of a mixed day before sending them.
5. "Letzte Einträge": the day balance uses the exact seconds, like the IZ next to it.
"""
import io
import json
import shutil

import pytest

from services.calculation import calculate_net_hours
from services.report_service import ReportService
from services.timeexact import entry_net_seconds, hours_to_seconds, parse_break_minutes, parse_hours_input
from tests.test_industrial_time import run

DAY = '2026-03-10'
DAY2 = '2026-03-11'
MONTH = {'monat': 'März', 'jahr': 2026, 'soll_stunden_gesamt': 160.0, 'ist_arbeitszeit_laufend': 16.0,
         'ist_remote_stunden_laufend': 8.0, 'individuelle_quote': 40.0, 'max_remote_stunden': 64.0}
needs_node = pytest.mark.skipif(shutil.which('node') is None, reason='node not installed')


def _entry(datum, start, end, pause=0, total=None, remote=None):
    net = calculate_net_hours(start, end, pause)['net'] if total is None else total
    return {'id': f'{datum}|{start}', 'datum': datum, 'startTime': start, 'endTime': end, 'pauseMinutes': pause,
            'totalStundenHeute': net, 'remoteStundenHeute': net if remote is None else remote}


def _pdf_text(records, language='de'):
    import pdfplumber
    data = ReportService().generate_monthly_pdf(MONTH, records, language)
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return '\n'.join(p.extract_text() or '' for p in pdf.pages)


# ── 1. PDF with hours stored as text ─────────────────────────────────────────────────────────────────────────

class TestPdfHoursAsText:
    def test_text_hours_of_an_older_backup_are_shown(self):
        e = _entry(DAY, '08:00', '16:00', 30, total='7.5', remote='7.5')
        assert '10.03.2026: 08:00-16:00 Pause 30 min | Remote 7,50h | Gesamt 7,50h' in _pdf_text([e])

    def test_mixed_day_with_text_hours(self):
        e = _entry(DAY, '08:00', '16:30', 30, total='8.0', remote='3.25')
        assert '10.03.2026: 08:00-16:30 Pause 30 min | Remote 3,25h | Gesamt 8,00h' in _pdf_text([e])

    def test_text_and_number_hours_give_the_same_line(self):
        net = calculate_net_hours('08:06:17', '17:21:42', 60)['net']
        line = '10.03.2026: 08:06:17-17:21:42 Pause 60 min | Remote 8,26h | Gesamt 8,26h'
        assert line in _pdf_text([_entry(DAY, '08:06:17', '17:21:42', 60, total=str(net), remote=str(net))])
        assert line in _pdf_text([_entry(DAY, '08:06:17', '17:21:42', 60)])

    def test_office_day_with_text_hours(self):
        e = _entry(DAY, '08:00', '16:00', 30, total='7.5', remote='0')
        assert 'Remote 0,00h | Gesamt 7,50h' in _pdf_text([e])

    @pytest.mark.parametrize('bad', ['abc', ''])
    def test_unreadable_text_still_writes_the_report(self, bad):
        e = _entry(DAY, '08:00', '16:00', 30, total=bad, remote=bad)
        assert '10.03.2026: 08:00-16:00' in _pdf_text([e])

    def test_net_seconds_rule_unchanged(self):
        e = _entry(DAY, '08:00', '16:00', 30, total='7.5')
        assert entry_net_seconds(e) == 0 and entry_net_seconds(e, allow_str=True) == 27000


# ── 2. edit and save unchanged keeps break and remote hours ──────────────────────────────────────────────────

@needs_node
class TestEditRoundTrip:
    @pytest.mark.parametrize('minutes', [45.123, 30, 45.5, 1799 / 60, 0, 0.001, 90.25, 7.0 / 3])
    def test_break_survives_save_unchanged(self, minutes):
        text = run(f'pauseInputText({json.dumps(minutes)})')
        assert parse_break_minutes(text) == pytest.approx(minutes, abs=1e-9)

    @pytest.mark.parametrize('h', [4.123456, 4.25, 15318 / 3600, 0.0001, 7.0 / 3, 8.0, 0.5])
    @pytest.mark.parametrize('lang', ['de', 'en'])
    def test_remote_hours_survive_save_unchanged(self, h, lang):
        text = run(f'hoursInputText({json.dumps(h)})', lang)
        assert parse_hours_input(text) == pytest.approx(h, abs=1e-9)

    def test_texts_shown(self):
        assert run('[hoursInputText(4.123456), hoursInputText(4.25), hoursInputText(15318/3600)]') == \
            ['4.123456', '4,25', '4:15:18']
        assert run('[pauseInputText(45.123), pauseInputText(45.5)]') == ['45.123', '45:30']

    def test_shown_text_passes_the_form_check(self):
        for h in (4.123456, 4.25, 15318 / 3600):
            assert run(f'hoursInputSeconds(hoursInputText({json.dumps(h)}))') == hours_to_seconds(h)


# ── 3./4. one rule for typed numbers ─────────────────────────────────────────────────────────────────────────

VALID = ['45', '45,5', '45.5', '.5', ',5', ' 45 ', '0']
INVALID = ['1e1', '1_0', '+5', '-5', '5.', '5,', 'inf', 'nan', '٤٥', '４５', '1,5,0', '1.5.0', '4,5.0', '', ' ', '.', 'abc']


class TestOneNumberRule:
    @pytest.mark.parametrize('text', VALID)
    def test_server_accepts(self, text):
        assert parse_break_minutes(text) >= 0 and parse_hours_input(text) >= 0

    @pytest.mark.parametrize('text', INVALID)
    def test_server_rejects(self, text):
        with pytest.raises(ValueError):
            parse_break_minutes(text)
        with pytest.raises(ValueError):
            parse_hours_input(text)

    @needs_node
    def test_form_agrees_with_server(self):
        got = run(f'{json.dumps(VALID + INVALID)}.map(v => [breakSeconds(v), hoursInputSeconds(v)])')
        for text, (brk, hrs) in zip(VALID + INVALID, got):
            if text in VALID:
                assert brk == round(parse_break_minutes(text) * 60), text
                assert hrs == hours_to_seconds(parse_hours_input(text)), text
            else:
                assert brk is None and hrs is None, text

    @needs_node
    @pytest.mark.parametrize('text', ['4:75', '4:15:60', '1e1', '4,5h', '-1'])
    def test_form_rejects_remote_hours_the_server_rejects(self, text):
        assert run(f'hoursInputSeconds({json.dumps(text)})') is None
        with pytest.raises(ValueError):
            parse_hours_input(text)

    def test_form_checks_remote_before_sending(self):
        from tests.test_deep_diff_fixes import _function, _js
        body = _function(_js(), 'handleProtokoll')
        assert "hoursInputSeconds(data.remote) === null" in body and "t('invalid_remote')" in body

    def test_numbers_from_json_unchanged(self):
        assert parse_break_minutes(45.5) == 45.5 and parse_hours_input(4.25) == 4.25


# ── 5. day balance of "Letzte Einträge" ─────────────────────────────────────────────────────────────────────

RECENT = ('recentEntriesHtml', 'signedDelta', 'signedHours', 'nf', 'dayShort', 'isoDate', 'locale', 'shortDate')
STUBS = ('function allFindings() { return []; }\nfunction findingText(f) { return ""; }\n'
         'function locationTag(r) { return ""; }\n')


def _recent(records, targets):
    from tests.test_deep_diff_fixes import _function, _js
    js = _js()
    extra = STUBS + '\n'.join(_function(js, n) for n in RECENT)
    days = [{'date': d, 'target': t} for d, t in targets.items()]
    return run(f'recentEntriesHtml({json.dumps(records)}, {json.dumps(days)})', extra=extra)


@needs_node
class TestRecentBalance:
    def test_balance_from_exact_seconds_of_rounded_legacy_entries(self):
        # 7:50 stored as 7.83 and 0:20 stored as 0.33: stored sum 8.16, exact 8:10 = 8.17 (IZ 8,17)
        recs = [_entry(DAY, '08:00', '15:50', total=7.83), _entry(DAY, '16:00', '16:20', total=0.33)]
        html = _recent(recs, {DAY: 8.0})
        assert '8,17' in html and '0,17 h' in html and '0,16 h' not in html

    def test_balance_with_seconds(self):
        # 4:15:30 + 3:44:55 = 8:00:25 -> +0,01 h
        recs = [_entry(DAY, '07:45:10', '12:00:40'), _entry(DAY, '12:30:05', '16:15:00')]
        assert '0,01 h' in _recent(recs, {DAY: 8.0})

    def test_balance_zero(self):
        assert '±' in _recent([_entry(DAY2, '08:00', '16:30', 30)], {DAY2: 8.0})
