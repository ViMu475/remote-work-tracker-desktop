"""Builds the FICTIONAL demo state for the feature screenshots (year 2030, invented round values).

    venv/bin/python tools/screenshots/make_demo.py <output.json>

The state is created through the app's own API (batch import of Jul-Oct, import of November up to the key
date 22.11.2030, the entries of 20.-22.11. made exact to the second by hand) with the clock frozen at Monday
25.11.2030 10:00, so every derived number (history, quarter, flextime trend, monitor) is consistent.
See tools/screenshots/README.md.
"""
import os
import sys
import tempfile
from datetime import date, timedelta

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
TODAY = '2030-11-25 10:00:00'


def workdays(year, month, last_day=None):
    from config import Config
    day = date(year, month, 1)
    while day.month == month and (last_day is None or day.day <= last_day):
        if day.weekday() < 5 and day.isoformat() not in Config.BAYERN_FEIERTAGE:
            yield day
        day += timedelta(days=1)


def session(day, start, end):
    remote = day.weekday() == 0 or (day.weekday() == 3 and day.isocalendar()[1] % 2 == 0)
    return {'date': day.isoformat(), 'start_time': start, 'end_time': end,
            'is_remote': remote}                                   # Mondays and every second Thursday


def november_sessions():
    long_days = {4, 5, 6, 7, 11, 12, 13, 14, 18}                   # 8.50 h, the others 8.00 h
    return [session(d, '08:00', '17:00' if d.day in long_days else '16:30') for d in workdays(2030, 11, 22)]


def november_flex():
    credited = {s['date']: 8.5 if s['end_time'] == '17:00' else 8.0 for s in november_sessions()}
    return {'previous': 37.0, 'current': 4.5, 'total': 41.5, 'year': 2030, 'month': 11,
            'key_date': '2030-11-22', 'credited': credited}


# Wed 20.11.: one mixed entry, 3:31:12 of it remote (3.52 + 4.48 = 8.00 decimal hours)
# Thu 21.11.: office, to the second: 8:00:18 net = 8.01 decimal hours (18 s: still the statement's 8.00 h)
# Fri 22.11.: two entries, the morning remote, the afternoon at the office (4.24 + 3.76 = 8.00 decimal hours)
EXACT_DAYS = {
    '2030-11-20': [{'start': '08:00', 'end': '16:30', 'pause': 30, 'location': 'mixed', 'remote': '3:31:12'}],
    '2030-11-21': [{'start': '07:41:27', 'end': '16:11:45', 'pause': 30, 'location': 'office'}],
    '2030-11-22': [{'start': '07:52:14', 'end': '12:06:39', 'pause': 0, 'location': 'remote'},
                   {'start': '12:36:39', 'end': '16:22:14', 'pause': 0, 'location': 'office'}],
}


def build(out_path):
    state_file = os.path.join(tempfile.mkdtemp(), 'state.json')
    os.environ['RW_DATA_FILE'] = state_file
    sys.path.insert(0, ROOT)
    os.chdir(ROOT)
    from freezegun import freeze_time
    with freeze_time(TODAY):
        from app import app
        import routes.api as api
        api.state_service.data_file = state_file
        c = app.test_client()

        def ok(resp):
            body = resp.get_json()
            assert resp.status_code == 200 and body.get('success', True), body
            return body

        ok(c.post('/api/quote', json={'quote': 40}))
        months = []
        for month, total in ((7, 22.0), (8, 27.0), (9, 32.0), (10, 37.0)):
            sessions = [session(d, '08:00', '16:45') for d in workdays(2030, month)]
            last = date(2030, month + 1, 1) - timedelta(days=1)
            months.append({'year': 2030, 'month': month, 'filename': f'TimeStatement_2030{month:02d}01_{last:%Y%m%d}.pdf',
                           'sessions': sessions, 'confirmed': True,
                           'flex_balance': {'previous': total - 5.0, 'current': 5.0, 'total': total, 'year': 2030,
                                            'month': month, 'key_date': last.isoformat()}})
        body = ok(c.post('/api/pdf/batch/import', json={'months': months}))
        assert all(r['status'] == 'imported' for r in body['results']), body['results']

        ok(c.post('/api/pdf/import', json={'sessions': november_sessions(), 'flex_balance': november_flex()}))
        # entries made exact by hand (release 1.3.2: times to the second), each day still within 18 s of what the
        # statement credited (8.00 h), so the flextime stays the same; see EXACT_DAYS
        st = c.get('/api/state').get_json()
        for day, entries in EXACT_DAYS.items():
            first, *more = entries
            entry_id = st['daily_records'][day][0]['id']
            ok(c.put(f'/api/update/{entry_id}', json={'datum': day, **first}))
            for extra in more:
                ok(c.post('/api/protokoll', json={'datum': day, **extra}))
        ok(c.post('/api/view/current_month'))
        st = c.get('/api/state').get_json()
    m = st['flex_monitor']
    assert (m['current'], m['status'], m['notify']['required']) == (41.5, 'red_pos', True), m
    with open(state_file, encoding='utf-8') as src, open(out_path, 'w', encoding='utf-8') as dst:
        dst.write(src.read())
    print(f"demo state: {out_path} | Gleitzeit {m['current']} | Plan {[(d['datum'], d['max_net'], d['latest_end']) for d in m['plan']['days']]}")


if __name__ == '__main__':
    build(os.path.abspath(sys.argv[1]))
