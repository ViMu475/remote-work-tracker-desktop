"""Release 1.3.2: Industriezeit (IZ) in the entry list and in the overview "Letzte Einträge".

IZ = net hours with 2 decimals, rounded half away from zero from the exact seconds. The first entry of a day
(earliest start) shows the day value, further entries their own value (dashed); a day with remote AND office
seconds shows the split R + B with B = day - R in whole hundredths. A click copies the number (de '8,26',
en '8.26'). The functions of static/js/app.js run in node and are compared with the server (services/timeexact.py).
All values are invented (the vectors of the release).
"""
import json
import os
import re
import shutil
import subprocess

import pytest

from services.calculation import calculate_net_hours
from services.timeexact import entry_net_seconds, entry_remote_seconds, hours, parse_break_minutes
from tests.test_deep_diff_fixes import _function, _js

pytestmark = pytest.mark.skipif(shutil.which('node') is None, reason='node not installed')

ROOT = os.path.join(os.path.dirname(__file__), '..')
DAY = '2026-03-10'
PURE = ('hoursToSeconds', 'clockSeconds', 'breakSeconds', 'hoursInputSeconds', 'entryNetSeconds', 'entryRemoteSeconds',
        'secondsToCenti', 'centiText', 'durationText', 'pauseText', 'industrialDay', 'compareStart', 'industrialByDay',
        'izButton', 'industrialHtml', 'exactHtml', 'escapeHtml', 'tp', 'currentLang', 't', 'hoursInputText',
        'pauseInputText')


def _translations(js):
    start = js.index('const translations = {')
    depth, i = 0, js.index('{', start)
    while True:
        depth += {'{': 1, '}': -1}.get(js[i], 0)
        if depth == 0:
            return js[start:i + 1] + ';'
        i += 1


def run(expr, lang='de', extra=''):
    js = _js()
    script = '\n'.join([f'let trackerState = {{language: {json.dumps(lang)}}};', _translations(js),
                        *(_function(js, n) for n in PURE), extra, f'console.log(JSON.stringify({expr}));'])
    out = subprocess.run(['node', '-'], input=script, capture_output=True, text=True, encoding='utf-8', check=True).stdout.strip()
    return json.loads(out)


def entry(start, end, pause=0, remote=None, datum=DAY):
    net = calculate_net_hours(start, end, pause)['net']
    return {'id': f'{datum}|{start}', 'datum': datum, 'startTime': start, 'endTime': end, 'pauseMinutes': pause,
            'totalStundenHeute': net, 'remoteStundenHeute': net if remote is None else remote}


def centi(seconds):
    return round(hours(seconds) * 100)


V1 = entry('08:06:17', '17:21:42', 60, remote=0.0)
V2 = entry('07:45:10', '12:00:40')                     # remote
V3 = entry('12:30:05', '16:19:52', remote=0.0)         # office
V8 = entry('08:06:17', '17:21:42', 60, remote=4.0)
V9 = entry('08:00:00', '17:00:36', 30, remote=15318 / 3600)


# ── the pure functions equal the server ──────────────────────────────────────────────────────────────────────

class TestParsing:
    @pytest.mark.parametrize('text, seconds', [('08:05', 29100), ('08:06:17', 29177), ('23:59:59', 86399),
                                               ('24:00', None), ('12:60', None), ('12:00:60', None), ('8:00', None),
                                               ('٠٨:٠٠', None), ('12:00:', None), ('08:00 ', None), ('', None)])
    def test_clock_seconds_v14(self, text, seconds):
        assert run(f'clockSeconds({json.dumps(text)})') == seconds

    @pytest.mark.parametrize('text, seconds', [('45', 2700), ('45,5', 2730), ('45:30', 2730), ('29:59', 1799),
                                               ('1:00:30', 3630), ('90:00', 5400), ('45:60', None), ('abc', None), ('٤٥', None),
                                               ('1000:00', None), ('100:00:00', None)])
    def test_break_seconds_v11(self, text, seconds):
        assert run(f'breakSeconds({json.dumps(text)})') == seconds

    @pytest.mark.parametrize('text, seconds', [('4,25', 15300), ('4.25', 15300), ('4:15', 15300), ('4:15:18', 15318),
                                               ('4:00:00', 14400), ('4:60', None), ('x', None)])
    def test_hours_input_seconds(self, text, seconds):
        assert run(f'hoursInputSeconds({json.dumps(text)})') == seconds

    def test_form_values_round_trip_without_losing_seconds(self):
        assert run("[pauseInputText(45.5), pauseInputText(30), pauseInputText(1799/60)]") == ['45:30', '30', '29:59']
        assert run("[hoursInputText(4.25), hoursInputText(15318/3600)]") == ['4,25', '4:15:18']
        assert run("hoursInputText(4.25)", 'en') == '4.25'


class TestEqualsServer:
    @pytest.mark.parametrize('e', [V1, V2, V3, V8, V9, entry('22:00:30', '06:00:15', 30),
                                   entry('08:00', '16:20', 30),                                   # 7:50 (V12)
                                   dict(entry('08:00', '16:20', 30), totalStundenHeute=7.83),     # stored rounded
                                   dict(entry('08:00', '16:20', 30), totalStundenHeute=7.0),      # stored wins
                                   dict(entry('08:00', '16:45:30', parse_break_minutes('45:30')))])
    def test_entry_seconds(self, e):
        assert run(f'[entryNetSeconds({json.dumps(e)}), entryRemoteSeconds({json.dumps(e)})]') == \
            [entry_net_seconds(e), entry_remote_seconds(e)]

    @pytest.mark.parametrize('seconds', [0, 17, 18, 19, 53, 54, 90, 29725, 15330, 13787, 28818, 28817, 26985,
                                         15318, 30636, 29117, -18, -17])
    def test_round2_half_away_from_zero(self, seconds):
        assert run(f'secondsToCenti({seconds})') == centi(seconds)

    def test_texts(self):
        assert run('[centiText(826), centiText(5), centiText(0), durationText(29725), durationText(29117)]') == \
            ['8,26', '0,05', '0,00', '8:15:25', '8:05:17']
        assert run('centiText(826)', 'en') == '8.26'
        assert run("[pauseText(60), pauseText(45.5), pauseText(30), pauseText(0)]") == \
            ['60min', '45:30 min', '30min', '0min']


# ── the vectors ─────────────────────────────────────────────────────────────────────────────────────────────

class TestVectors:
    def day(self, *entries):
        return run(f'industrialDay({json.dumps(list(entries))})')

    def test_v1_pure_office_day(self):
        d = self.day(V1)
        assert (d['seconds'], d['centi'], d['mixed'], d['remoteCenti']) == (29725, 826, False, None)

    def test_v2_v3_mixed_by_two_entries(self):
        d = self.day(V2, V3)
        assert (d['seconds'], d['centi'], d['remoteCenti'], d['officeCenti']) == (29117, 809, 426, 383)
        assert run('durationText(29117)') == '8:05:17'

    @pytest.mark.parametrize('end, value', [('16:30:18', 801), ('16:30:17', 800)])
    def test_v7(self, end, value):
        assert self.day(entry('08:00:00', end, 30))['centi'] == value

    def test_v6(self):
        assert self.day(entry('22:00:30', '06:00:15', 30))['centi'] == 750

    def test_v8_mixed_entry(self):
        d = self.day(V8)
        assert (d['centi'], d['remoteCenti'], d['officeCenti']) == (826, 400, 426)

    def test_v9_split_adds_up_to_the_day(self):
        d = self.day(V9)
        assert (d['seconds'], d['centi'], d['remoteCenti'], d['officeCenti']) == (30636, 851, 426, 425)
        assert d['remoteCenti'] + d['officeCenti'] == d['centi']

    def test_pure_remote_day_has_no_split(self):
        d = self.day(V2, entry('12:30:05', '16:19:52'))
        assert d['mixed'] is False and d['officeCenti'] is None and d['centi'] == 809

    @pytest.mark.parametrize('remote_seconds', [1, 17, 18, 35, 15318, 29706])
    def test_split_always_adds_up(self, remote_seconds):
        d = self.day(dict(V1, remoteStundenHeute=remote_seconds / 3600))
        assert d['mixed'] and d['remoteCenti'] + d['officeCenti'] == d['centi'] == 826
        assert d['remoteCenti'] == centi(remote_seconds)

    @pytest.mark.parametrize('remote_seconds', [29707, 29724, 29725])
    def test_remote_within_18_s_of_net_is_a_remote_day_without_split(self, remote_seconds):
        d = self.day(dict(V1, remoteStundenHeute=remote_seconds / 3600))      # rule of entry_remote_seconds (1.3.1)
        assert d['mixed'] is False and d['remoteCenti'] is None and d['centi'] == 826

    def test_first_entry_is_the_earliest_start(self):
        later = dict(V3, id='b')
        by_day = run(f'industrialByDay({json.dumps([later, V2])})')[DAY]
        assert by_day['first']['startTime'] == '07:45:10' and by_day['count'] == 2


# ── the marks ───────────────────────────────────────────────────────────────────────────────────────────────

def marks(records, lang='de'):
    expr = (f'(() => {{ const r = {json.dumps(records)}; const info = industrialByDay(r);'
            ' return r.map(e => industrialHtml(e, info[e.datum])); })()')
    return run(expr, lang)


class TestMarks:
    def test_v2_v3_day_mark_split_and_dashed_second_entry(self):
        first, second = marks([V2, V3])
        assert 'class="iz iz-day"' in first['mark'] and '>8,09 <span class="iz-unit">IZ Tag</span>' in first['mark']
        assert '⏱' in first['mark'] and '8:05:17' in first['mark']
        assert 'class="iz iz-remote"' in first['split'] and '4,26' in first['split']
        assert 'class="iz iz-office"' in first['split'] and '3,83' in first['split']
        assert first['split'].index('🏠') < first['split'].index('+') < first['split'].index('🏢')
        assert 'class="iz iz-entry"' in second['mark'] and '>3,83 <span class="iz-unit">IZ</span>' in second['mark']
        assert '3:49:47' in second['mark'] and second['split'] == ''

    def test_single_entry_day_says_iz_and_has_no_split(self):
        (m,) = marks([V1])
        assert '>8,26 <span class="iz-unit">IZ</span>' in m['mark'] and '8:15:25' in m['mark'] and m['split'] == ''

    def test_v8_v9_split(self):
        (m8,) = marks([V8])
        assert '>8,26 <' in m8['mark'] and '4,00' in m8['split'] and '4,26' in m8['split']
        (m9,) = marks([V9])
        assert '>8,51 <' in m9['mark'] and '4,26' in m9['split'] and '4,25</button>' in m9['split']

    def test_buttons_are_accessible(self):
        first, _ = marks([V2, V3])
        buttons = re.findall(r'<button[^>]*>', first['mark'] + first['split'])
        assert len(buttons) == 3 and all('type="button"' in b and 'aria-label=' in b for b in buttons)
        assert 'aria-label="Industriezeit 8,09 kopieren"' in first['mark']
        assert 'title="Industriezeit: Stunden mit 2 Nachkommastellen"' in first['mark']
        assert 'data-iz-copy="4,26"' in first['split'] and 'data-iz-copy="3,83"' in first['split']

    def test_english(self):
        first, second = marks([V2, V3], 'en')
        assert '>8.09 <span class="iz-unit">dec day</span>' in first['mark'] and 'data-iz-copy="8.09"' in first['mark']
        assert 'aria-label="Copy decimal hours 8.09"' in first['mark'] and '>3.83 <span class="iz-unit">dec</span>' in second['mark']

    def test_other_days_do_not_mix(self):
        other = entry('08:00', '16:30', 30, datum='2026-03-11')
        a, b = marks([V2, other])
        assert '4,26' in a['mark'] and '8,00' in b['mark'] and 'IZ Tag' not in a['mark'] + b['mark']


# ── copy ────────────────────────────────────────────────────────────────────────────────────────────────────

def copy(clipboard, exec_ok=True):
    js = _js()
    script = '\n'.join([
        "let trackerState = {language: 'de'};", _translations(js),
        *(_function(js, n) for n in ('tp', 't', 'currentLang')),
        'const log = [];',
        f'const navigator = {clipboard};',
        'const window = {isSecureContext: true};',
        "const document = {body: {appendChild: () => {}}, createElement: () => ({style: {}, setAttribute() {}, select() {}, remove() {}}),"
        f" execCommand: c => {{ log.push('exec:' + c); return {json.dumps(exec_ok)}; }}}};",
        "function showMessage(m, type, ms) { log.push([m, type, ms || null]); }",
        'async ' + _function(js, 'copyIz'),
        "copyIz({getAttribute: () => '8,26', focus() {}}).then(() => console.log(JSON.stringify(log)));",
    ])
    return json.loads(subprocess.run(['node', '-'], input=script, capture_output=True, text=True, encoding='utf-8', check=True).stdout)


class TestCopy:
    def test_copies_the_number_and_confirms(self):
        log = copy("{clipboard: {writeText: async v => log.push('clip:' + v)}}")
        assert log[0] == 'clip:8,26' and log[1] == ['8,26 kopiert', 'success', 2500]

    def test_fallback_when_the_clipboard_is_refused(self):
        log = copy("{clipboard: {writeText: async () => { throw new Error('denied'); }}}")
        assert log == ['exec:copy', ['8,26 kopiert', 'success', 2500]]

    def test_failure_is_reported(self):
        log = copy('{}', exec_ok=False)
        assert log == ['exec:copy', ['Kopieren nicht möglich: 8,26', 'error', None]]


# ── wiring and texts ────────────────────────────────────────────────────────────────────────────────────────

class TestWiring:
    def test_entry_list_and_overview_show_the_marks(self):
        js = _js()
        update = js[js.index("const recordList = document.getElementById('daily-record-list');"):]
        update = update[:update.index("const historyList")]
        assert 'industrialByDay(records)' in update and 'industrialHtml(r, industrial[r.datum])' in update
        assert '${iz.mark}${iz.split}' in update and 'pauseText(r.pauseMinutes)' in update
        recent = _function(js, 'recentEntriesHtml')
        assert 'industrialByDay(records)' in recent and '${iz.mark}' in recent and 'iz.split' in recent

    def test_all_new_texts_in_both_languages(self):
        js = _js()
        keys = ['iz_unit', 'iz_day_unit', 'iz_title', 'iz_copy', 'iz_copy_remote', 'iz_copy_office', 'iz_copied',
                'iz_copy_failed', 'iz_exact', 'pause_placeholder', 'remote_hours_placeholder']
        for lang in ('de', 'en'):
            assert all(run(f"translations.{lang}.{k}") for k in keys)
        assert run('translations.de.iz_title') == 'Industriezeit: Stunden mit 2 Nachkommastellen'

    def test_form_accepts_seconds(self):
        html = open(os.path.join(ROOT, 'templates', 'index.html'), encoding='utf-8').read()
        assert re.search(r'<input type="time" id="input-start"[^>]*step="1"', html)
        assert re.search(r'<input type="time" id="input-end"[^>]*step="1"', html)
        assert re.search(r'<input type="text" id="input-pause"', html)
        assert re.search(r'<input type="text" id="input-remote"', html)

    def test_styles_are_built(self):
        css = open(os.path.join(ROOT, 'static', 'css', 'app.css'), encoding='utf-8').read()
        for cls in ('.iz{', '.iz-day', '.iz-entry', '.iz-remote', '.iz-office', '.iz-exact', '.iz-line', '.sr-only'):
            assert cls in css


class TestHoursLinesAgreeWithTheMarks:
    """The remote/total hours next to the marks come from the same exact seconds (4.255 h is 4,26, not 4,25)."""

    def test_v9_remote_line_equals_the_split(self):
        assert run(f'centiText(secondsToCenti(entryRemoteSeconds({json.dumps(V9)})))') == '4,26'
        assert run(f'centiText(secondsToCenti(entryNetSeconds({json.dumps(V9)})))') == '8,51'

    def test_list_and_overview_use_the_exact_seconds(self):
        js = _js()
        assert "${t('remote_word')}: ${centiText(secondsToCenti(entryRemoteSeconds(r)))}h" in js
        recent = _function(js, 'recentEntriesHtml')
        assert 'secondsToCenti(entryNetSeconds(r))' in recent and 'secondsToCenti(entryRemoteSeconds(r))' in recent
        assert 'hoursText(r.remoteStundenHeute)' not in recent
