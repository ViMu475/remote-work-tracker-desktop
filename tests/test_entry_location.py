"""Where a day was worked (remote, office, mixed) and editing imported entries.

All values are invented round numbers; the sample state is March 2026 (see conftest), the 2nd and
3rd already hold entries, so these tests use 9 to 13 March.
"""
import os
import re

import pytest

from routes.api import location_for


def log(client, **fields):
    body = {'datum': '2026-03-09', 'start': '08:00', 'end': '16:30', 'pause': 30}
    body.update(fields)
    return client.post('/api/protokoll', json=body)


def entries(state, day):
    return state['daily_records'].get(day, [])


def month(state):
    return state['current_month_data']


def quota(state):
    m = month(state)
    return m['ist_remote_stunden_laufend'] / m['ist_arbeitszeit_laufend']


def import_sessions(client, sessions):
    resp = client.post('/api/pdf/import', json={'sessions': sessions})
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()


def session(day, start, end, remote=True):
    return {'date': day, 'start_time': start, 'end_time': end, 'is_remote': remote}


# ── A: choosing the work location ────────────────────────────────────────

class TestLocationOnEntry:
    def test_office_day_counts_as_work_but_not_as_remote(self, client):
        before = month(client.get('/api/state').get_json())
        resp = log(client, location='office')
        assert resp.status_code == 200, resp.get_json()
        state = resp.get_json()['state']
        entry, = entries(state, '2026-03-09')
        assert (entry['location'], entry['remoteStundenHeute'], entry['totalStundenHeute']) == ('office', 0, 8.0)
        assert month(state)['ist_remote_stunden_laufend'] == pytest.approx(before['ist_remote_stunden_laufend'])
        assert month(state)['ist_arbeitszeit_laufend'] == pytest.approx(before['ist_arbeitszeit_laufend'] + 8.0)

    def test_office_day_lowers_the_remote_quota(self, client):
        before = quota(client.get('/api/state').get_json())
        after = quota(log(client, location='office').get_json()['state'])
        assert after < before

    def test_remote_day_counts_fully_as_remote(self, client):
        entry, = entries(log(client, location='remote').get_json()['state'], '2026-03-09')
        assert (entry['location'], entry['remoteStundenHeute']) == ('remote', 8.0)

    def test_remote_day_ignores_stray_hours(self, client):
        entry, = entries(log(client, location='remote', remote='2').get_json()['state'], '2026-03-09')
        assert entry['remoteStundenHeute'] == 8.0

    def test_office_day_ignores_stray_hours(self, client):
        entry, = entries(log(client, location='office', remote='2').get_json()['state'], '2026-03-09')
        assert entry['remoteStundenHeute'] == 0

    def test_mixed_day_takes_the_remote_hours(self, client):
        entry, = entries(log(client, location='mixed', remote='3').get_json()['state'], '2026-03-09')
        assert (entry['location'], entry['remoteStundenHeute'], entry['totalStundenHeute']) == ('mixed', 3.0, 8.0)

    def test_mixed_day_without_hours_is_rejected(self, client):
        resp = log(client, location='mixed', remote='')
        assert resp.status_code == 400
        assert 'gemischt' in resp.get_json()['message'].lower()

    def test_mixed_day_with_more_remote_than_net_is_rejected(self, client):
        assert log(client, location='mixed', remote='9').status_code == 400

    def test_mixed_day_with_negative_hours_is_rejected(self, client):
        assert log(client, location='mixed', remote='-1').status_code == 400

    def test_mixed_day_with_all_or_no_hours_gets_the_matching_location(self, client):
        state = log(client, location='mixed', remote='8').get_json()['state']
        assert entries(state, '2026-03-09')[0]['location'] == 'remote'
        state = log(client, datum='2026-03-10', location='mixed', remote='0').get_json()['state']
        assert entries(state, '2026-03-10')[0]['location'] == 'office'

    @pytest.mark.parametrize('bad', ['home', 'REMOTE', 1, ['office'], {'x': 1}])
    def test_unknown_location_is_rejected(self, client, bad):
        resp = log(client, location=bad)
        assert resp.status_code == 400
        assert entries(client.get('/api/state').get_json(), '2026-03-09') == []

    def test_rejected_entry_changes_nothing(self, client):
        before = client.get('/api/state').get_json()
        log(client, location='mixed', remote='')
        assert client.get('/api/state').get_json()['daily_records'] == before['daily_records']


class TestOlderClientsWithoutLocation:
    """Requests from before the location field (empty hours = whole day remote) keep working."""

    def test_empty_hours_mean_remote(self, client):
        entry, = entries(log(client, remote='').get_json()['state'], '2026-03-09')
        assert (entry['remoteStundenHeute'], entry['location']) == (8.0, 'remote')

    def test_zero_hours_mean_office(self, client):
        entry, = entries(log(client, remote='0').get_json()['state'], '2026-03-09')
        assert (entry['remoteStundenHeute'], entry['location']) == (0, 'office')

    def test_some_hours_mean_mixed(self, client):
        entry, = entries(log(client, remote='4').get_json()['state'], '2026-03-09')
        assert (entry['remoteStundenHeute'], entry['location']) == (4.0, 'mixed')


@pytest.mark.parametrize('remote,total,want', [
    (8, 8, 'remote'), (0, 8, 'office'), (3, 8, 'mixed'), (0, 0, 'remote'), (7.999, 8, 'remote'),
])
def test_location_follows_from_the_hours(remote, total, want):
    assert location_for(remote, total) == want


class TestChangingTheLocation:
    def test_office_entry_can_be_changed_to_remote(self, client):
        entry, = entries(log(client, location='office').get_json()['state'], '2026-03-09')
        resp = client.put(f"/api/update/{entry['id']}", json={
            'datum': '2026-03-09', 'start': '08:00', 'end': '16:30', 'pause': 30, 'location': 'remote'})
        assert resp.status_code == 200, resp.get_json()
        updated, = entries(resp.get_json()['state'], '2026-03-09')
        assert (updated['location'], updated['remoteStundenHeute']) == ('remote', 8.0)

    def test_remote_entry_can_be_changed_to_mixed(self, client):
        entry, = entries(log(client, location='remote').get_json()['state'], '2026-03-09')
        resp = client.put(f"/api/update/{entry['id']}", json={
            'datum': '2026-03-09', 'start': '08:00', 'end': '16:30', 'pause': 30, 'location': 'mixed', 'remote': '2'})
        updated, = entries(resp.get_json()['state'], '2026-03-09')
        assert (updated['location'], updated['remoteStundenHeute']) == ('mixed', 2.0)

    def test_invalid_location_on_update_keeps_the_entry(self, client):
        entry, = entries(log(client, location='office').get_json()['state'], '2026-03-09')
        resp = client.put(f"/api/update/{entry['id']}", json={
            'datum': '2026-03-09', 'start': '08:00', 'end': '16:30', 'pause': 30, 'location': 'moon'})
        assert resp.status_code == 400
        kept, = entries(client.get('/api/state').get_json(), '2026-03-09')
        assert kept == entry


class TestImportedLocation:
    def test_statement_sessions_carry_their_location(self, client):
        state = import_sessions(client, [session('2026-03-09', '08:00', '16:30', remote=True),
                                         session('2026-03-10', '08:00', '16:30', remote=False)])['state']
        assert entries(state, '2026-03-09')[0]['location'] == 'remote'
        assert entries(state, '2026-03-10')[0]['location'] == 'office'
        assert entries(state, '2026-03-10')[0]['remoteStundenHeute'] == 0


# ── D: editing an imported entry ─────────────────────────────────────────

def edit(client, entry, **fields):
    body = {'datum': entry['datum'], 'start': entry['startTime'], 'end': entry['endTime'],
            'pause': entry['pauseMinutes'], 'location': entry.get('location', 'remote')}
    body.update(fields)
    resp = client.put(f"/api/update/{entry['id']}", json=body)
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()['state']


class TestEditingAnImportedEntry:
    def test_edited_import_stays_an_import(self, client):
        state = import_sessions(client, [session('2026-03-11', '08:00', '17:00', remote=False)])['state']
        entry, = entries(state, '2026-03-11')
        updated, = entries(edit(client, entry, end='16:00'), '2026-03-11')
        assert updated['source'] == 'pdf_import'
        assert updated['edited'] is True
        assert (updated['endTime'], updated['location'], updated['id']) == ('16:00', 'office', entry['id'])

    def test_edited_manual_entry_stays_manual(self, client):
        entry, = entries(log(client, location='office').get_json()['state'], '2026-03-09')
        updated, = entries(edit(client, entry, end='16:00'), '2026-03-09')
        assert 'source' not in updated and 'edited' not in updated

    def test_newer_statement_corrects_an_edited_import(self, client):
        """A missing clock-out was filled in by hand; the corrected statement then replaces it."""
        state = import_sessions(client, [session('2026-03-11', '08:00', '18:00', remote=False)])['state']
        entry, = entries(state, '2026-03-11')
        edit(client, entry, end='15:00')
        result = import_sessions(client, [session('2026-03-11', '08:30', '15:00', remote=False)])
        assert result['errors'] == []
        assert (result['imported_count'], result['updated_count']) == (0, 1)
        day, = entries(result['state'], '2026-03-11')
        assert (day['startTime'], day['endTime'], day['source']) == ('08:30', '15:00', 'pdf_import')
        assert 'edited' not in day

    def test_newer_statement_replaces_an_unedited_import_with_other_times(self, client):
        # the time system corrected the booking (other end, other place): the newer statement wins
        import_sessions(client, [session('2026-03-11', '08:00', '15:00', remote=True)])
        result = import_sessions(client, [session('2026-03-11', '08:00', '16:00', remote=False)])
        assert result['imported_count'] == 0 and result['updated_count'] == 1 and result['errors'] == []
        day, = entries(result['state'], '2026-03-11')
        assert (day['startTime'], day['endTime'], day['location']) == ('08:00', '16:00', 'office')
        assert day['remoteStundenHeute'] == 0

    def test_own_entry_with_the_statement_times_is_confirmed(self, client):
        log(client, datum='2026-03-11', start='08:00', end='16:00', pause=30, location='remote')
        result = import_sessions(client, [session('2026-03-11', '08:00', '16:00', remote=True)])
        assert result['errors'] == [] and result['confirmed_count'] == 1 and result['imported_count'] == 0
        assert 'eigene Einträge bestätigt' in result['message']
        day, = entries(result['state'], '2026-03-11')
        assert day['source'] == 'pdf_import'

    def test_statement_never_replaces_a_manual_entry(self, client):
        log(client, datum='2026-03-11', start='08:00', end='12:00', pause=0, location='office')
        result = import_sessions(client, [session('2026-03-11', '09:00', '15:00', remote=False)])
        assert result['imported_count'] == 0 and len(result['errors']) == 1
        assert 'Eigener Eintrag 08:00-12:00 weicht vom Nachweis 09:00-15:00 ab' in result['errors'][0]
        day, = entries(result['state'], '2026-03-11')
        assert 'source' not in day and day['endTime'] == '12:00'

    def test_day_with_two_sessions_can_be_imported_twice(self, client):
        sessions = [session('2026-03-12', '08:00', '11:00', remote=True),
                    session('2026-03-12', '11:30', '16:30', remote=False)]
        import_sessions(client, sessions)
        result = import_sessions(client, sessions)
        assert result['errors'] == []
        assert (result['imported_count'], result['updated_count']) == (0, 2)
        day = entries(result['state'], '2026-03-12')
        assert sorted((e['startTime'], e['location']) for e in day) == [('08:00', 'remote'), ('11:30', 'office')]

    def test_new_statement_with_split_day_replaces_one_edited_import(self, client):
        state = import_sessions(client, [session('2026-03-13', '08:00', '16:00', remote=True)])['state']
        entry, = entries(state, '2026-03-13')
        edit(client, entry, start='08:30')
        result = import_sessions(client, [session('2026-03-13', '08:00', '11:00', remote=True),
                                          session('2026-03-13', '11:30', '16:00', remote=False)])
        assert result['errors'] == []
        assert (result['imported_count'], result['updated_count']) == (1, 1)
        day = entries(result['state'], '2026-03-13')
        assert sorted(e['startTime'] for e in day) == ['08:00', '11:30']


# ── the entry form in the page ───────────────────────────────────────────

ROOT = os.path.join(os.path.dirname(__file__), '..')
JS = open(os.path.join(ROOT, 'static', 'js', 'app.js'), encoding='utf-8').read()
HTML = open(os.path.join(ROOT, 'templates', 'index.html'), encoding='utf-8').read()


def language_block(name):
    start = JS.index(f'    {name}: {{') + len(f'    {name}: {{')
    return JS[start:JS.index('\n    }', start)]


def keys(block):
    return set(re.findall(r"^\s{8}(\w+):", block, re.M)) | set(re.findall(r"[,{]\s*(\w+):\s*'", block))


class TestEntryForm:
    def test_location_select_offers_the_three_choices(self):
        select = re.search(r'<select id="input-location".*?</select>', HTML, re.S).group(0)
        assert re.findall(r'<option value="(\w+)"', select) == ['remote', 'office', 'mixed']

    def test_remote_hours_field_is_hidden_until_mixed_is_chosen(self):
        assert re.search(r'<div id="remote-hours-field" class="hidden">', HTML)
        assert 'id="input-remote"' in HTML

    def test_form_sends_the_location(self):
        body = JS[JS.index('async function handleProtokoll'):JS.index('async function handleDelete')]
        assert "location: location" in body
        assert "remote: location === 'mixed' ? remoteInput : ''" in body

    @pytest.mark.parametrize('key', ['location', 'loc_remote', 'loc_office', 'loc_mixed',
                                     'badge_office', 'badge_mixed', 'edited_badge', 'remote_h', 'log_worktime'])
    def test_texts_exist_in_both_languages(self, key):
        assert key in keys(language_block('de')) and key in keys(language_block('en'))

    def test_all_texts_used_by_the_form_are_in_the_page(self):
        form = HTML[HTML.index('<dialog id="entry-modal"'):]          # 1.3.0: the form is a dialog
        form = form[:form.index('</dialog>')]
        assert 'id="log-title"' in form and 'id="input-location"' in form
        for key in re.findall(r'data-i18n="(\w+)"', form):
            assert key in keys(language_block('de')), key

    def test_script_uses_only_elements_that_exist(self):
        for element_id in ('input-location', 'remote-hours-field', 'input-remote'):
            assert f"getElementById('{element_id}')" in JS
            assert f'id="{element_id}"' in HTML


# ── German number format ────────────────────────────────────────────────

class TestGermanNumbers:
    def test_german_message_uses_comma_and_german_date(self, client):
        client.post('/api/language', json={'language': 'de'})
        msg = log(client, location='office').get_json()['message']
        assert 'Protokoll für 09.03.2026 gespeichert. Netto: 8,00h' in msg

    def test_english_message_keeps_the_point(self, client):
        client.post('/api/language', json={'language': 'en'})
        msg = log(client, location='office').get_json()['message']
        assert 'Net: 8.00h' in msg

    def test_german_error_for_mixed_hours_uses_comma(self, client):
        msg = log(client, location='mixed', remote='9.5').get_json()['message']
        assert msg == 'Remote-Stunden (9,50h) > Netto (8,00h)'

    def test_the_page_formats_numbers_by_language(self):
        body = JS[JS.index('function nf('):]
        body = body[:body.index('\n}\n')]
        assert "currentLang() === 'de' ? text.replace('.', ',') : text" in body
        signed = JS[JS.index('function signedHours'):]
        assert "nf(n, 2)" in signed[:signed.index('\n}\n')]
        assert '.toFixed(2)}h' not in JS                   # every visible hour value goes through nf()


# ── Newer statement over older data (regression: corrected booking kept the old version) ──

class TestNewerStatementOverOlderData:
    """A newer statement of the same month must leave the app exactly at the statement's bookings.

    Scenario (invented values): an earlier statement booked a day remote with an early end; the user typed
    two later days by hand. The newer statement corrects the first day (later end, office) and books the
    two typed days with exactly the typed times. Before the fix this gave three overlap errors and kept
    the old version of the corrected day (remote quota too high).
    """
    OLD = [session('2026-03-09', '08:00', '15:00', remote=True),
           session('2026-03-10', '08:00', '16:30', remote=False)]
    NEW = [session('2026-03-09', '08:00', '16:00', remote=False),      # corrected: end and place
           session('2026-03-10', '08:00', '16:30', remote=False),      # unchanged
           session('2026-03-11', '08:00', '17:00', remote=True),       # typed by hand before, same times
           session('2026-03-12', '09:00', '17:00', remote=True)]       # typed by hand before, same times

    def setup(self, client):
        import_sessions(client, self.OLD)
        log(client, datum='2026-03-11', start='08:00', end='17:00', pause=30, location='remote')
        log(client, datum='2026-03-12', start='09:00', end='17:00', pause=30, location='remote')

    def bookings(self, state):
        return sorted((d, e['startTime'], e['endTime'], e['location'])
                      for d in ('2026-03-09', '2026-03-10', '2026-03-11', '2026-03-12')
                      for e in entries(state, d))

    def expected(self):
        return sorted((s['date'], s['start_time'], s['end_time'], 'remote' if s['is_remote'] else 'office')
                      for s in self.NEW)

    def test_no_errors_and_the_app_matches_the_statement(self, client):
        self.setup(client)
        result = import_sessions(client, self.NEW)
        assert result['errors'] == []
        assert (result['imported_count'], result['updated_count'], result['confirmed_count']) == (0, 2, 2)
        assert self.bookings(result['state']) == self.expected()

    def test_remote_hours_follow_the_corrected_day(self, client):
        self.setup(client)
        state = import_sessions(client, self.NEW)['state']
        assert entries(state, '2026-03-09')[0]['remoteStundenHeute'] == 0
        remote = sum(e['remoteStundenHeute'] for d in ('2026-03-09', '2026-03-10', '2026-03-11', '2026-03-12')
                     for e in entries(state, d))
        assert remote == pytest.approx(8.5 + 7.5)                  # only the two remote days (11th, 12th), 30 min break each

    def test_loading_the_newer_statement_again_changes_nothing(self, client):
        self.setup(client)
        first = import_sessions(client, self.NEW)['state']
        again = import_sessions(client, self.NEW)
        assert again['errors'] == [] and again['imported_count'] == 0
        assert self.bookings(again['state']) == self.bookings(first)

    def test_an_older_statement_after_the_newer_one_does_not_bring_back_old_times(self, client):
        # a statement is the authority for its own bookings; reloading the older one replaces again, but
        # the newer one loaded afterwards restores the correct state – order of loading never leaves both
        self.setup(client)
        import_sessions(client, self.NEW)
        import_sessions(client, self.OLD)
        state = import_sessions(client, self.NEW)['state']
        assert self.bookings(state) == self.expected()
        assert all(len(entries(state, d)) == 1 for d in ('2026-03-09', '2026-03-10', '2026-03-11', '2026-03-12'))

    def test_own_entry_with_other_times_is_kept_and_named_in_the_error(self, client):
        import_sessions(client, self.OLD)
        log(client, datum='2026-03-11', start='08:00', end='12:00', pause=0, location='remote')
        result = import_sessions(client, self.NEW)
        assert any('2026-03-11' in e and 'Eigener Eintrag 08:00-12:00' in e for e in result['errors'])
        day, = entries(result['state'], '2026-03-11')
        assert day['endTime'] == '12:00' and 'source' not in day
        assert len(result['errors']) == 1                          # the other days import cleanly

    def test_split_day_corrected_part_replaces_only_its_own_import(self, client):
        import_sessions(client, [session('2026-03-13', '08:00', '11:00', remote=True),
                                 session('2026-03-13', '12:00', '16:00', remote=False)])
        result = import_sessions(client, [session('2026-03-13', '08:00', '11:30', remote=True),
                                          session('2026-03-13', '12:00', '16:00', remote=False)])
        assert result['errors'] == []
        assert sorted((e['startTime'], e['endTime']) for e in entries(result['state'], '2026-03-13')) == \
            [('08:00', '11:30'), ('12:00', '16:00')]

    def test_two_sessions_of_one_request_never_replace_each_other(self, client):
        result = import_sessions(client, [session('2026-03-13', '08:00', '12:00'),
                                          session('2026-03-13', '11:00', '15:00')])
        assert result['imported_count'] == 1 and len(result['errors']) == 1
        assert [(e['startTime'], e['endTime']) for e in entries(result['state'], '2026-03-13')] == [('08:00', '12:00')]

    def test_flextime_monitor_counts_the_corrected_day_once(self, client):
        self.setup(client)
        state = import_sessions(client, self.NEW)['state']
        nets = [e['totalStundenHeute'] for d in ('2026-03-09',) for e in entries(state, d)]
        assert nets == [pytest.approx(7.5)]                        # 08:00-16:00 minus 30 min, once
