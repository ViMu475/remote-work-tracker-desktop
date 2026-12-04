"""1.3.0 layout "Dashboard": the data helpers of the overview (services/dashboard.py), the page structure
(sidebar, views, cards), the texts in both languages and that nothing is loaded from outside."""
import os
import re
from datetime import date

import pytest

from services import dashboard

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
JS = open(os.path.join(ROOT, 'static', 'js', 'app.js'), encoding='utf-8').read()
HTML = open(os.path.join(ROOT, 'templates', 'index.html'), encoding='utf-8').read()
CSS = open(os.path.join(ROOT, 'static', 'css', 'app.css'), encoding='utf-8').read()


def language_block(name):
    start = JS.index(f'    {name}: {{') + len(f'    {name}: {{')
    return JS[start:JS.index('\n    }', start)]


def texts(block):
    return dict(re.findall(r"(\w+): '((?:[^'\\]|\\.)*)'", block))


DE, EN = texts(language_block('de')), texts(language_block('en'))


def entry(day, total, remote, location=None, start='08:00', end='16:30'):
    e = {'id': f'{day}-{start}', 'datum': day, 'startTime': start, 'endTime': end, 'pauseMinutes': 30,
         'totalStundenHeute': total, 'remoteStundenHeute': remote}
    if location:
        e['location'] = location
    return e


def state(**extra):
    s = {'view_month': 'November', 'view_year': 2030, 'soll_stunden_pro_tag': 8.0, 'individuelle_quote_prozent': 40,
         'daily_records': {
             '2030-11-04': [entry('2030-11-04', 8.0, 8.0, 'remote')],
             '2030-11-05': [entry('2030-11-05', 8.5, 0.0, 'office')],
             '2030-11-06': [entry('2030-11-06', 8.0, 3.0, 'mixed')],
             '2030-11-07': [entry('2030-11-07', 4.0, 0.0), entry('2030-11-07', 4.0, 4.0, start='13:00', end='17:00')],
             '2030-11-19': [entry('2030-11-19', 4.0, 0.0, 'office', end='12:00')],
             '2030-10-31': [entry('2030-10-31', 8.0, 8.0, 'remote')],          # other month: not counted
         },
         'flex_free_days': {'2030-11-08': 'flex_day', '2030-11-12': 'leave'},
         'statement_checks': {'2030-11': {'key_date': '2030-11-22', 'acknowledged': ['2030-11-20|LONG_GAP'], 'findings': [
             {'date': '2030-11-19', 'level': 'red', 'code': 'ONLY_MORNING', 'text_de': 'nur Vormittag gebucht', 'text_en': 'only morning booked'},
             {'date': '2030-11-19', 'level': 'yellow', 'code': 'LONG_GAP', 'text_de': 'x', 'text_en': 'x'},
             {'date': '2030-11-20', 'level': 'yellow', 'code': 'LONG_GAP', 'text_de': 'x', 'text_en': 'x'},
             {'date': '2030-11-21', 'level': 'yellow', 'code': 'LONG_GAP', 'text_de': 'x', 'text_en': 'x'},
         ]}},
         'current_month_data': {'soll_stunden_gesamt': 160.0, 'ist_remote_stunden_laufend': 46.5, 'max_remote_stunden': 64.0,
                                'individuelle_quote': 40}}
    s.update(extra)
    return s


TODAY = date(2030, 11, 25)


# ── data helpers ─────────────────────────────────────────────────────────────────────────────────────────

class TestCalendar:
    def days(self, s=None):
        return {d['date']: d for d in dashboard.month_calendar(s or state(), 2030, 11, TODAY)}

    def test_one_item_per_day_with_weekday(self):
        cal = dashboard.month_calendar(state(), 2030, 11, TODAY)
        assert len(cal) == 30 and cal[0]['date'] == '2030-11-01' and cal[0]['weekday'] == 4      # 1.11.2030: Friday
        assert [d['day'] for d in cal] == list(range(1, 31))

    def test_kind_follows_the_entries_and_marked_days(self):
        d = self.days()
        assert d['2030-11-04']['kind'] == 'remote' and d['2030-11-05']['kind'] == 'office'
        assert d['2030-11-06']['kind'] == 'mixed'
        assert d['2030-11-07']['kind'] == 'mixed'                       # an office and a remote entry on one day
        assert d['2030-11-08']['kind'] == 'flex_day' and d['2030-11-12']['kind'] == 'leave'
        assert d['2030-11-01']['kind'] == 'free' and d['2030-11-01']['target'] == 0     # holiday (Allerheiligen)
        assert d['2030-11-02']['kind'] == 'free'                        # Saturday
        assert d['2030-11-11']['kind'] == 'none'                        # past working day without entry
        assert d['2030-11-26']['kind'] == 'future' and d['2030-11-26']['future']
        assert d['2030-11-25']['today'] and not d['2030-11-24']['today']

    def test_open_findings_colour_the_day_red_before_yellow_and_checked_ones_not(self):
        d = self.days()
        assert d['2030-11-19']['level'] == 'red'                        # red and yellow on the same day
        assert d['2030-11-20']['level'] is None                         # checked
        assert d['2030-11-21']['level'] == 'yellow'
        assert d['2030-11-04']['level'] is None

    def test_old_entries_without_location_follow_their_hours(self):
        assert dashboard.entry_location({'totalStundenHeute': 8, 'remoteStundenHeute': 8}) == 'remote'
        assert dashboard.entry_location({'totalStundenHeute': 8, 'remoteStundenHeute': 0}) == 'office'
        assert dashboard.entry_location({'totalStundenHeute': 8, 'remoteStundenHeute': 2}) == 'mixed'


class TestWeeksAndHours:
    def test_hours_per_iso_week_split_into_remote_and_office(self):
        weeks = dashboard.month_weeks(state(), 2030, 11)
        assert [w['week'] for w in weeks] == [44, 45, 46, 47, 48]
        w45 = weeks[1]
        assert w45 == {'week': 45, 'remote': 15.0, 'office': 17.5, 'total': 32.5}
        assert weeks[3]['office'] == 4.0 and weeks[3]['remote'] == 0.0
        assert weeks[0]['total'] == 0.0                                 # 1.–3.11. no entries, kept with 0

    def test_month_hours_until_today_and_whole_month(self):
        h = dashboard.month_hours(state(), 2030, 11, TODAY)
        assert h['actual'] == 36.5                                      # October entry not counted
        assert h['target_to_date'] == 16 * 8.0 and h['target_month'] == 20 * 8.0

    def test_past_month_counts_the_whole_target(self):
        h = dashboard.month_hours(state(), 2030, 10, TODAY)
        assert h['target_to_date'] == h['target_month']


class TestQuota:
    def test_uses_the_users_quota_and_the_remaining_room(self):
        q = dashboard.quota({'soll_stunden_gesamt': 160, 'ist_remote_stunden_laufend': 46.5, 'max_remote_stunden': 80,
                             'individuelle_quote': 50}, 50)
        assert q['quota'] == 50 and q['used_pct'] == pytest.approx(29.06, abs=0.01)
        assert q['room'] == 33.5 and q['status'] == 'ok'

    @pytest.mark.parametrize('remote,status', [(50.0, 'ok'), (58.0, 'warn'), (64.0, 'warn'), (64.5, 'err')])
    def test_traffic_light(self, remote, status):
        q = dashboard.quota({'soll_stunden_gesamt': 160, 'ist_remote_stunden_laufend': remote, 'max_remote_stunden': 64,
                             'individuelle_quote': 40}, 40)
        assert q['status'] == status

    def test_no_target_no_division_by_zero(self):
        assert dashboard.quota({}, 40)['used_pct'] == 0.0


class TestFlexTrend:
    def monitor(self):
        return {'available': True, 'today': '2030-11-25', 'counted_until': '2030-11-22', 'current': 43.0,
                'flex_days_taken': 0.0, 'statement': {'year': 2030, 'month': 11, 'total': 41.5, 'key_date': '2030-11-22'},
                'changes': [{'datum': '2030-11-25', 'delta': 1.5, 'kind': 'after'},
                            {'datum': '2030-11-20', 'delta': 0.5, 'kind': 'correction'}]}

    def series(self):
        return [{'jahr': 2030, 'monat': m, 'gesamt': g} for m, g in ((7, 22.0), (8, 27.0), (9, 32.0), (10, 37.0), (11, 41.5))]

    def test_month_ends_then_statement_then_entries_up_to_today(self):
        s = state(gleitzeit_verlauf=self.series())
        points = dashboard.flex_trend(s, self.monitor())
        assert [p['date'] for p in points] == ['2030-07-31', '2030-08-31', '2030-09-30', '2030-10-31', '2030-11-22', '2030-11-25']
        assert points[-1]['value'] == 43.0 and points[-2]['value'] == 41.5     # 43 - the day after the statement
        assert points[3]['value'] == 37.0

    def test_today_is_added_when_nothing_was_entered_since(self):
        m = dict(self.monitor(), changes=[], current=41.5)
        points = dashboard.flex_trend(state(), m)
        assert points == [{'date': '2030-11-22', 'value': 41.5}, {'date': '2030-11-25', 'value': 41.5}]

    def test_without_monitor_only_the_month_ends(self):
        points = dashboard.flex_trend(state(gleitzeit_verlauf=self.series()), {'available': False})
        assert points[-1] == {'date': '2030-11-30', 'value': 41.5} and len(points) == 5

    def test_nothing_known_nothing_drawn(self):
        assert dashboard.flex_trend({}, None) == []


class TestCompute:
    def test_compute_has_every_part_for_the_viewed_month(self):
        out = dashboard.compute(state(), TODAY)
        assert (out['year'], out['month'], out['today']) == (2030, 11, '2030-11-25')
        assert set(out) >= {'calendar', 'weeks', 'quota', 'hours', 'flex_trend', 'open_days'}
        assert out['open_days'] == 2                                    # 19. and 21.; the 20. was checked

    def test_viewed_month_other_than_today(self):
        out = dashboard.compute(state(view_month='Oktober'), TODAY)
        assert out['month'] == 10 and len(out['calendar']) == 31

    def test_state_endpoint_carries_the_dashboard(self, client):
        body = client.get('/api/state').get_json()
        assert isinstance(body['dashboard'], dict) and 'calendar' in body['dashboard']

    def test_saving_an_entry_returns_a_fresh_dashboard(self, client):
        res = client.post('/api/protokoll', json={'datum': '2026-03-09', 'start': '08:00', 'end': '16:30', 'pause': '30',
                                                  'location': 'remote', 'remote': ''})
        body = res.get_json()
        assert body['success'], body
        assert 'dashboard' in body['state']


# ── page structure ───────────────────────────────────────────────────────────────────────────────────────

class TestPage:
    def test_sidebar_has_every_area_and_the_data_and_app_groups(self):
        side = HTML[HTML.index('<aside class="side"'):HTML.index('</aside>')]
        for view in ('overview', 'entries', 'flex', 'reports', 'open', 'settings'):
            assert f"showView('{view}')" in side, view
        for dialog in ('pdf-import-modal', 'batch-import-modal', 'export-modal', 'backup-modal', 'about-modal'):
            assert f"openDialog('{dialog}')" in side, dialog
        for key in ('nav_group_data', 'nav_group_app', 'nav_local'):
            assert f'data-i18n="{key}"' in side
        assert 'id="nav-open-badge"' in side and 'v{{ version }}' in side
        assert 'aria-expanded="false"' in side and 'aria-controls="side-nav"' in side    # menu below 900 px

    def test_every_view_exists_once(self):
        for view in ('overview', 'entries', 'flex', 'reports', 'open', 'settings'):
            assert HTML.count(f'data-view="{view}"') == 1, view
            assert f'{view}: ' in JS[JS.index('const VIEWS'):JS.index('\n', JS.index('const VIEWS'))]

    def test_top_bar_has_month_switcher_and_the_main_action(self):
        top = HTML[HTML.index('<header class="topbar"'):HTML.index('</header>')]
        assert 'handleMonthStep(-1)' in top and 'handleMonthStep(1)' in top
        assert 'id="view-month-select"' in top and 'id="view-year-select"' in top
        assert 'openEntryDialog()' in top and 'data-i18n="add_entry"' in top

    def test_overview_cards(self):
        overview = HTML[HTML.index('id="view-overview"'):HTML.index('id="view-entries"')]
        for element in ('db-flex-value', 'db-flex-pill', 'db-sparkline', 'db-ring', 'db-quota-room', 'db-weeks',
                        'db-calendar', 'db-open-list', 'db-recent'):
            assert f'id="{element}"' in overview, element
        ring = re.search(r'<div [^>]*id="db-ring"[^>]*>', overview).group(0)
        assert 'role="progressbar"' in ring and 'aria-valuemin="0"' in ring and 'aria-valuemax="100"' in ring
        assert "showView('entries')" in overview                       # "Alle anzeigen"

    def test_the_entry_form_is_a_dialog_with_the_known_fields(self):
        form = HTML[HTML.index('<dialog id="entry-modal"'):]
        form = form[:form.index('</dialog>')]
        for element in ('input-date', 'input-start', 'input-end', 'input-pause', 'input-location', 'input-remote',
                        'submit-btn', 'flex-preview'):
            assert f'id="{element}"' in form, element

    def test_no_feature_was_dropped(self):
        for needle in ('id="flex-monitor"', 'id="daily-record-list"', 'id="history-list"', 'handleFinalReport()',
                       'handleMonthSwitch()', 'handleDeleteAllEntries()', 'handleClearAllHistory()', 'handleShutdown()',
                       'toggleLanguage()', 'toggleDarkMode()', '/api/export/daily_csv', '/api/report/monthly_pdf',
                       '/api/backup', 'id="restore-file"', 'handleQuoteUpdate()', 'handleSollstundenUpdate()',
                       'id="remote-chart"', 'id="final-report-modal"'):
            assert needle in HTML, needle

    def test_every_function_the_page_calls_exists(self):
        for name in set(re.findall(r'on(?:click|change|close)="(\w+)\(', HTML)):
            assert re.search(rf'(?:async )?function {name}\(', JS), name


class TestScript:
    def test_charts_are_inline_svg_without_a_library(self):
        for name in ('sparklineSvg', 'ringSvg', 'weekBarsSvg', 'calendarHtml', 'renderDashboard', 'renderOpenItems'):
            assert f'function {name}(' in JS, name
        assert 'data-ring-marker' in JS and 'data-sparkline' in JS and 'data-week-bars' in JS
        assert not re.search(r'<script[^>]+src="(?!/static/)', HTML)
        assert 'new Chart(' not in JS and 'd3.' not in JS

    def test_the_ring_marker_uses_the_users_quota_not_a_fixed_40(self):
        body = JS[JS.index('function renderDashboard'):]
        body = body[:body.index('\n}\n')]
        assert 'ringSvg(pct, Number(q.quota) || 0, q.status)' in body
        assert not re.search(r'\b40\b', body)

    def test_update_draws_the_dashboard(self):
        update = JS[JS.index('function updateUI() {'):]
        update = update[:update.index('\n}\n')]
        assert 'renderDashboard();' in update and 'renderOpenItems();' in update

    def test_no_external_addresses_in_the_script(self):
        assert not re.findall(r'https?://', JS)

    def test_no_external_addresses_in_the_page_except_the_about_links(self):
        html = re.sub(r'<a\b[^>]*\bhref="https://github\.com/ViMu475[^"]*"', '<a', HTML)
        assert not re.findall(r'https?://', html)

    def test_dark_mode_still_follows_the_system_unless_chosen(self):
        assert "matchMedia('(prefers-color-scheme: dark)')" in JS and 'rw-theme-chosen' in JS


class TestTexts:
    KEYS = sorted(k for k in DE if k.startswith(('nav_', 'db_', 'cal_', 'pill_', 'col_'))) + [
        'add_entry', 'more_menu', 'prev_month', 'next_month', 'export_desc', 'backup_desc', 'legend_office',
        'level_red', 'level_yellow', 'open_checked', 'skip_to_content']

    def test_there_are_dashboard_texts(self):
        assert len(self.KEYS) > 50

    @pytest.mark.parametrize('key', KEYS)
    def test_in_both_languages_with_the_same_placeholders(self, key):
        assert DE.get(key) and EN.get(key), key
        assert set(re.findall(r'\{\w+\}', DE[key])) == set(re.findall(r'\{\w+\}', EN[key]))

    def test_the_same_dashboard_keys_in_both_languages(self):
        prefixes = ('nav_', 'db_', 'cal_', 'pill_', 'col_')
        assert {k for k in DE if k.startswith(prefixes)} == {k for k in EN if k.startswith(prefixes)}

    def test_every_key_the_script_uses_for_the_dashboard_exists(self):
        used = set(re.findall(r"tp?\('((?:db|cal|pill|nav|col)_\w+)'", JS))
        used |= {k for pair in re.findall(r"\['pill-\w+', '(pill_\w+)'\]", JS) for k in [pair]}
        used |= {f'cal_{k}' for k in re.findall(r"'(\w+)'", JS[JS.index('const CAL_LEGEND'):JS.index('\n', JS.index('const CAL_LEGEND'))])}
        used.add('cal_today')
        for key in used:
            assert key in DE and key in EN, key

    def test_texts_from_the_mockup(self):
        assert DE['pill_ok'] == 'Grün · im Rahmen' and DE['pill_warn'] == 'Gelb · knapp'
        assert DE['add_entry'] == 'Eintrag hinzufügen' and DE['db_open_title'] == 'Offene Punkte im Nachweis'
        assert DE['nav_local'] == 'Daten nur lokal' and EN['add_entry'] == 'Add entry'


class TestStylesheet:
    def test_layout_classes_are_built(self):
        for cls in ('.shell', '.side', '.nav-badge', '.dash-grid', '.card', '.quota-ring', '.cal-day', '.op-red', '.op-yellow',
                    '.pill-ok', '.pill-warn', '.pill-err', '.d-remote', '.d-office', '.d-red', '.d-yellow', '.d-flex_day',
                    '.tag-remote', '.sr-only', '.skip-link'):
            assert cls in CSS, cls

    def test_sidebar_collapses_below_900px(self):
        assert '@media (max-width:899px)' in CSS
        block = CSS[CSS.index('@media (max-width:899px)'):]
        assert '.side.open .side-nav{display:flex}' in block

    @pytest.mark.parametrize('token', ['line', 'faint', 'primary-soft', 'on-primary-soft', 'warn-row', 'err-row', 'remote', 'office'])
    def test_new_tokens_exist_in_light_and_both_dark_blocks(self, token):
        for selector in (':root{', '.dark-mode{', ':root:not(.light-mode){'):
            start = CSS.index(selector)
            assert f'--{token}:' in CSS[start:CSS.index('}', start)], (selector, token)
