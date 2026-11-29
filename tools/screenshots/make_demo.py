"""Builds the FICTIONAL demo state for the feature screenshots (year 2030, invented round values).

    venv/bin/python tools/screenshots/make_demo.py <output.json>

The state is created through the app's own API (batch import of Jul-Oct, import of November up to the key
date 22.11.2030, one edited entry) with the clock frozen at Monday 25.11.2030 10:00, so every derived number
(history, quarter, flextime trend, monitor) is consistent. See tools/screenshots/README.md.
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
        st = c.get('/api/state').get_json()
        edited = st['daily_records']['2030-11-21'][0]
        ok(c.put(f"/api/update/{edited['id']}", json={'datum': '2030-11-21', 'start': '08:00', 'end': '16:30',
                                                      'pause': 30, 'location': 'office'}))
        ok(c.post('/api/view/current_month'))
        st = c.get('/api/state').get_json()
    m = st['flex_monitor']
    assert (m['current'], m['status'], m['notify']['required']) == (41.5, 'red_pos', True), m
    with open(state_file, encoding='utf-8') as src, open(out_path, 'w', encoding='utf-8') as dst:
        dst.write(src.read())
    print(f"demo state: {out_path} | Gleitzeit {m['current']} | Plan {[(d['datum'], d['max_net'], d['latest_end']) for d in m['plan']['days']]}")


if __name__ == '__main__':
    build(os.path.abspath(sys.argv[1]))
