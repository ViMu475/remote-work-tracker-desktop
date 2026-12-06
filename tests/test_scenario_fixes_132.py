"""Regressions found by the month scenarios of release 1.3.2 (tests/test_month_scenarios_132.py). Invented values.

1. Room left of the remote quota: the overview showed the exact difference rounded (65,60 - 16,955 = 48,645 -> 48,65)
   next to the shown 65,60 and 16,96; the Android app shows 48,64. Now the difference of the shown values.
2. Monthly report: the summary formatted the stored float (16,955 h -> "16,95") while every other place shows 16,96.
3. Break warning with seconds: a break of 29:59 was reported as "Pause (0,50h) < Minimum (0,50h)". Now "0:29:59h".
"""
import io

import pdfplumber
import pytest

from services.calculation import calculate_net_hours
from services.dashboard import quota
from services.report_service import ReportService
from tests.test_deep_diff_fixes import _js


def _month(remote_seconds, soll=164.0, max_remote=65.6, quote=40.0):
    return {'soll_stunden_gesamt': soll, 'max_remote_stunden': max_remote, 'individuelle_quote': quote,
            'ist_remote_stunden_laufend': remote_seconds / 3600, 'ist_arbeitszeit_laufend': 0.0,
            'monat': 'Dezember', 'jahr': 2026}


class TestRoomIsTheDifferenceOfTheShownValues:
    def test_scenario_remote_exactly_on_the_half_hundredth(self):
        q = quota(_month(61038), 40.0)                    # 16,955 h
        assert (q['remote'], q['max_remote'], q['room'], q['status']) == (16.96, 65.6, 48.64, 'ok')

    @pytest.mark.parametrize('seconds, room, status', [
        (61037, 48.65, 'ok'),        # 16,9547 h -> 16,95
        (61056, 48.64, 'ok'),        # 16,96 h exactly
        (0, 65.6, 'ok'),
        (236160, 0.0, 'warn'),       # = the maximum
        (236177, 0.0, 'warn'),       # 17 s above: still 65,60 shown
        (236178, -0.01, 'err'),      # 65,605 h -> 65,61 shown: over
        (270018, -9.41, 'err'),      # 75,005 h -> 75,01
    ])
    def test_edges(self, seconds, room, status):
        q = quota(_month(seconds), 40.0)
        assert (q['room'], q['status']) == (room, status)

    def test_max_with_more_decimals(self):
        # 43,5 % of 164 h = 71,34 h; 10,005 h remote (36018 s) shows 10,01: room 61,33
        assert quota(_month(36018, max_remote=71.34, quote=43.5), 43.5)['room'] == 61.33

    def test_the_tiles_use_the_shown_room(self):
        js = _js()
        start = js.index("const verbleibendEl = document.getElementById('display-verbleibend');")
        block = js[js.rindex('const shownRoom', 0, start):start + 300]
        assert 'nf(Math.max(0, shownRoom) / 100, 2)' in block
        assert 'rawVerbleibend' not in js


class TestReportSummaryRounding:
    def _text(self, remote_seconds, language='de'):
        data = _month(remote_seconds)
        data['ist_arbeitszeit_laufend'] = 119763 / 3600
        pdf = ReportService().generate_monthly_pdf(data, [], language=language)
        with pdfplumber.open(io.BytesIO(pdf)) as doc:
            return '\n'.join(p.extract_text() or '' for p in doc.pages)

    def test_scenario_value(self):
        text = self._text(61038)
        assert 'Ist Remote: 16,96' in text and 'Ist Arbeitszeit: 33,27' in text and 'Max Remote: 65,60' in text

    @pytest.mark.parametrize('seconds, shown', [(61037, '16,95'), (61038, '16,96'), (61056, '16,96'), (18, '0,01'),
                                                (17, '0,00')])
    def test_edges(self, seconds, shown):
        assert f'Ist Remote: {shown}' in self._text(seconds)

    def test_english(self):
        assert '16.96' in self._text(61038, 'en')


class TestBreakWarningWithSeconds:
    @pytest.mark.parametrize('start, end, pause, de, en', [
        ('08:00:00', '14:00:01', 29 + 59 / 60, 'Pause (0:29:59h) < gesetzl. Minimum (0,50h)!',
         'Break (0:29:59h) < legal minimum (0.50h)!'),
        ('07:00:00', '16:00:01', 44 + 59 / 60, 'Pause (0:44:59h) < gesetzl. Minimum (0,75h)!',
         'Break (0:44:59h) < legal minimum (0.75h)!'),
        ('07:00:00', '16:00:00', 30.5, 'Pause (0:30:30h) < gesetzl. Minimum (0,75h)!',
         'Break (0:30:30h) < legal minimum (0.75h)!'),
    ])
    def test_break_with_seconds_is_shown_to_the_second(self, start, end, pause, de, en):
        r = calculate_net_hours(start, end, pause)
        assert r['pause_warning_de'].endswith(de) and r['pause_warning_en'].endswith(en)

    @pytest.mark.parametrize('pause, shown', [(0, '0,00'), (29, '0,48'), (15, '0,25')])
    def test_whole_minutes_unchanged(self, pause, shown):
        assert f'Pause ({shown}h)' in calculate_net_hours('08:00', '14:00', pause)['pause_warning_de']

    @pytest.mark.parametrize('end, pause', [('14:00:01', 30), ('13:59:59', 0), ('16:59:59', 30)])
    def test_no_warning(self, end, pause):
        assert calculate_net_hours('08:00:00', end, pause)['pause_warning_de'] is None

    def test_through_the_api(self, client):
        r = client.post('/api/protokoll', json={'datum': '2026-03-10', 'start': '08:00:00', 'end': '14:00:01',
                                                'pause': '29:59', 'location': 'remote'}).get_json()
        assert r['success'] and 'Pause (0:29:59h)' in r['message']
        entry = r['state']['daily_records']['2026-03-10'][-1]
        assert entry['pauseWarningDe'].endswith('Pause (0:29:59h) < gesetzl. Minimum (0,50h)!')


class TestBreakInTheCsv:
    """CSV export (1.3.3): a break with seconds is written as 'M:SS' ('30:20'), whole minutes stay a number ('30')."""

    @pytest.mark.parametrize('stored, text', [
        (30, '30'), (30.0, '30'), (0, '0'), (0.0, '0'), ('45', '45'),
        (30 + 20 / 60, '30:20'), (45.5, '45:30'), (29 + 59 / 60, '29:59'), (90.0, '90'), (1 / 60, '0:01'),
        (59 / 60, '0:59'), (45.123, '45.123'), (None, ''), ('abc', 'abc'),
    ])
    def test_break_text(self, stored, text):
        from services.timeexact import break_csv_text
        assert break_csv_text(stored) == text
