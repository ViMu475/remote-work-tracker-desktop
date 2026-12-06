"""Release 1.3.2: the vectors V1-V13 through the real entry API and the list functions of app.js, in one table.

The table has the same form as the one of the Android app, so both can be compared value by value. With the
environment variable RW_PARITY_OUT set, the table is also written to that file (JSON). All values are invented.
"""
import json
import os
import shutil
import subprocess

import pytest

from services.timeexact import entry_net_seconds, entry_remote_seconds, minutes_to_seconds, span_seconds
from tests.test_deep_diff_fixes import _function, _js
from tests.test_industrial_time import PURE, _translations

pytestmark = pytest.mark.skipif(shutil.which('node') is None, reason='node not installed')

# name: [(start, end, pause, location, remote)], each vector on its own working day of February 2026
VECTORS = {
    'V1': [('08:06:17', '17:21:42', 60, 'remote', '')],
    'V2': [('07:45:10', '12:00:40', 0, 'remote', '')],
    'V3': [('12:30:05', '16:19:52', 0, 'office', '')],
    'V2+V3': [('07:45:10', '12:00:40', 0, 'remote', ''), ('12:30:05', '16:19:52', 0, 'office', '')],
    'V4a': [('08:00:00', '14:00:00', 0, 'remote', '')],
    'V4b': [('08:00:00', '13:59:59', 0, 'remote', '')],
    'V5a': [('08:00', '15:00', '29:59', 'remote', '')],
    'V5b': [('08:00', '15:00', '30:00', 'remote', '')],
    'V6': [('22:00:30', '06:00:15', '30:00', 'remote', '')],
    'V7a': [('08:00:00', '16:30:18', 30, 'remote', '')],
    'V7b': [('08:00:00', '16:30:17', 30, 'remote', '')],
    'V8': [('08:06:17', '17:21:42', 60, 'mixed', '4:00:00')],
    'V9': [('08:00:00', '17:00:36', 30, 'mixed', '4:15:18')],
    'V10a': [('08:00:00', '12:00:00', 0, 'remote', ''), ('12:00:00', '16:00', 0, 'remote', '')],
    'V10b': [('08:00', '12:00:01', 0, 'remote', ''), ('12:00', '16:00', 0, 'remote', '')],
    'V11': [('08:00', '16:30', '45:30', 'remote', '')],
    'V13': [('08:05:00', '16:35:00', 30, 'remote', '')],
}
DAYS = [f'2026-02-{d:02d}' for d in (2, 3, 4, 5, 6, 9, 10, 11, 12, 13, 16, 17, 18, 19, 20, 23, 24, 25, 26, 27)]

EXPECTED = {   # (dayIz, split, error, shown of the entries)
    'V1': ('8,26', None, None, ['8,26 IZ']), 'V2+V3': ('8,09', {'R': '4,26', 'B': '3,83'}, None,
                                                       ['8,09 IZ Tag', '3,83 IZ (gestrichelt)']),
    'V6': ('7,50', None, None, ['7,50 IZ']), 'V7a': ('8,01', None, None, ['8,01 IZ']),
    'V7b': ('8,00', None, None, ['8,00 IZ']), 'V8': ('8,26', {'R': '4,00', 'B': '4,26'}, None, ['8,26 IZ']),
    'V9': ('8,51', {'R': '4,26', 'B': '4,25'}, None, ['8,51 IZ']), 'V10b': ('4,00', None, True, ['4,00 IZ']),
    'V10a': ('8,00', None, None, ['8,00 IZ Tag', '4,00 IZ (gestrichelt)']),
}

SHOWN = """
(list => {
    const info = industrialByDay(list);
    const day = industrialDay(list);
    return {
        day: {centi: centiText(day.centi), split: day.mixed ? {R: centiText(day.remoteCenti), B: centiText(day.officeCenti)} : null},
        entries: list.map(e => {
            const i = info[e.datum], first = i.first === e;
            const html = industrialHtml(e, i).mark;
            const value = first ? centiText(i.day.centi) : centiText(secondsToCenti(entryNetSeconds(e)));
            if (!html.includes('>' + value + ' <')) throw new Error('mark does not show ' + value);
            return {first, iz: centiText(secondsToCenti(entryNetSeconds(e))),
                    shown: first ? `${value} ${i.count > 1 ? t('iz_day_unit') : t('iz_unit')}` : `${value} ${t('iz_unit')} (gestrichelt)`,
                    shownExact: durationText(first ? i.day.seconds : entryNetSeconds(e))};
        }),
    };
})
"""


def _shown(entries):
    js = _js()
    script = '\n'.join(["let trackerState = {language: 'de'};", _translations(js), *(_function(js, n) for n in PURE),
                        f'console.log(JSON.stringify({SHOWN}({json.dumps(entries)})));'])
    return json.loads(subprocess.run(['node', '-'], input=script, capture_output=True, text=True, encoding='utf-8', check=True).stdout)


def build_table(client):
    table = {}
    for (name, inputs), datum in zip(VECTORS.items(), DAYS):
        error = None
        for start, end, pause, location, remote in inputs:
            resp = client.post('/api/protokoll', json={'datum': datum, 'start': start, 'end': end, 'pause': pause,
                                                       'location': location, 'remote': remote})
            if resp.status_code != 200:
                error = True
        stored = sorted(client.get('/api/state').get_json()['daily_records'].get(datum, []),
                        key=lambda e: e['startTime'])
        shown = _shown(stored)
        rows = []
        for e, s in zip(stored, shown['entries']):
            pause_seconds = minutes_to_seconds(e['pauseMinutes'])
            rows.append({'start': e['startTime'], 'end': e['endTime'], 'pauseMinutes': e['pauseMinutes'],
                         'pauseSeconds': pause_seconds, 'grossSeconds': span_seconds(e['startTime'], e['endTime']),
                         'netSeconds': entry_net_seconds(e), 'remoteSeconds': entry_remote_seconds(e),
                         'iz': s['iz'], 'warning': bool(e.get('pauseWarning')), 'firstOfDay': s['first'],
                         'shown': s['shown'], 'shownExact': s['shownExact']})
        table[name] = {'error': error, 'dayNetSeconds': sum(r['netSeconds'] for r in rows),
                       'dayRemoteSeconds': sum(r['remoteSeconds'] for r in rows), 'dayIz': shown['day']['centi'],
                       'split': shown['day']['split'], 'entries': rows}
    return table


def test_parity_table(client):
    table = build_table(client)
    for name, (day_iz, split, error, shown) in EXPECTED.items():
        v = table[name]
        assert (v['dayIz'], v['split'], v['error'], [e['shown'] for e in v['entries']]) == (day_iz, split, error, shown), name
    assert table['V1']['entries'][0]['shownExact'] == '8:15:25' and table['V2+V3']['entries'][0]['shownExact'] == '8:05:17'
    assert [table[k]['entries'][0]['warning'] for k in ('V1', 'V4a', 'V4b', 'V5a', 'V5b')] == [False, True, False, True, False]
    assert table['V11']['entries'][0]['pauseSeconds'] == 2730 and table['V11']['entries'][0]['pauseMinutes'] == 45.5
    assert (table['V13']['entries'][0]['start'], table['V13']['entries'][0]['end']) == ('08:05', '16:35')
    assert (table['V1']['entries'][0]['grossSeconds'], table['V6']['entries'][0]['grossSeconds']) == (33325, 28785)
    out = os.environ.get('RW_PARITY_OUT')
    if out:
        with open(out, 'w', encoding='utf-8') as f:
            json.dump({'platform': 'desktop', 'vectors': table}, f, ensure_ascii=False, indent=2)
