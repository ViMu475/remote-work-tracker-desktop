"""Takes the German feature screenshots of the desktop app with the FICTIONAL demo data.

Needs Playwright with Firefox (any Python that has it) and the app's venv:

    venv/bin/python tools/screenshots/make_demo.py /tmp/demo/demo.json
    venv/bin/python tools/screenshots/make_statement.py /tmp/demo/TimeStatement_20301101_20301122.pdf
    python3 tools/screenshots/take_shots.py <app-dir> <venv-python> /tmp/demo <out-dir> [de|en]

The last argument is the language of the app and of the file names (default de; the README uses en).

The app runs on its own port with the clock frozen at 25.11.2030 (serve_demo.py) and a copy of the demo state.
"""
import os
import shutil
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

APP_DIR, APP_PY, DEMO_DIR, OUT = sys.argv[1:5]
LANG = sys.argv[5] if len(sys.argv) > 5 else 'de'
NAMES = {
    'de': {'overview': '01-uebersicht', 'flex': '02-gleitzeit', 'plan': '03-plan', 'entry': '04-eintrag',
           'import': '05-import', 'trend': '06-verlauf', 'history': '07-historie', 'report': '08-quartalsbericht',
           'dark': 'dunkel'},
    'en': {'overview': '01-overview', 'flex': '02-flextime', 'plan': '03-plan', 'entry': '04-new-entry',
           'import': '05-statement-import', 'trend': '06-flextime-trend', 'history': '07-day-history',
           'report': '08-quarter-report', 'dark': 'dark'},
}[LANG]
PORT = 5095
WIDTH = 1400                                                      # wide enough for the sidebar and three cards
BASE = f'http://127.0.0.1:{PORT}'
os.makedirs(OUT, exist_ok=True)
state = os.path.join(DEMO_DIR, 'run-state.json')
shutil.copyfile(os.path.join(DEMO_DIR, 'demo.json'), state)        # the demo file itself stays untouched

env = dict(os.environ, PORT=str(PORT), RW_DATA_FILE=state)
env.pop('PYTHONHOME', None)
env.pop('PYTHONPATH', None)
server = subprocess.Popen([APP_PY, os.path.join(APP_DIR, 'tools', 'screenshots', 'serve_demo.py')], cwd=APP_DIR, env=env,
                          stdout=open(os.path.join(DEMO_DIR, 'serve.log'), 'w'), stderr=subprocess.STDOUT)
shots = []


def save(page_or_locator, name, **kw):
    key, _, suffix = name[:-4].partition(':')                     # 'overview' or 'overview:dark'
    name = NAMES[key] + (f'-{NAMES[suffix]}' if suffix else '') + '.png'
    path = os.path.join(OUT, name)
    page_or_locator.screenshot(path=path, **kw)
    shots.append(name)


def to_top(page, selector, margin=60):
    """Scrolls so that `selector` is near the top of the window (clips are relative to the window)."""
    page.evaluate('([sel, m]) => { const el = document.querySelector(sel); window.scrollBy(0, el.getBoundingClientRect().top - m); }',
                  [selector, margin])
    page.wait_for_timeout(200)


def union(page, first, last, pad=12):
    """Clip from the top of `first` to the bottom of `last` (selectors), full section width."""
    to_top(page, first)
    a, b = page.locator(first).bounding_box(), page.locator(last).bounding_box()
    sec = page.locator('#flex-monitor-section').bounding_box()
    return {'x': sec['x'], 'y': a['y'] - pad, 'width': sec['width'], 'height': b['y'] + b['height'] - a['y'] + 2 * pad}


try:
    for _ in range(80):
        try:
            urllib.request.urlopen(BASE, timeout=1)
            break
        except Exception:
            time.sleep(0.25)
    with sync_playwright() as p:
        locale = {'de': 'de-DE', 'en': 'en-GB'}[LANG]                 # date/time fields in the matching format
        system = {'de': 'de_DE.UTF-8', 'en': 'en_GB.UTF-8'}[LANG]
        env_lang = dict(os.environ, LANG=system, LC_ALL=system, LANGUAGE=LANG)
        browser = p.firefox.launch(env=env_lang, firefox_user_prefs={'intl.accept_languages': f'{locale}, {LANG}',
                                                                     'intl.locale.requested': locale,
                                                                     'intl.regional_prefs.use_os_locales': True})
        page = browser.new_page(viewport={'width': WIDTH, 'height': 1300}, device_scale_factor=2, locale=locale,
                                timezone_id='Europe/Berlin')
        urllib.request.urlopen(urllib.request.Request(BASE + '/api/language', data=f'{{"language": "{LANG}"}}'.encode(),
                                                      headers={'Content-Type': 'application/json'}))
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(BASE + '/#overview')
        page.wait_for_function("document.querySelector('#db-recent') && document.querySelector('#db-recent').children.length > 0")
        page.wait_for_timeout(600)

        def overview_clip():
            """The whole window (sidebar and dashboard) down to the card "recent entries"."""
            page.evaluate('window.scrollTo(0, 0)')
            page.wait_for_timeout(200)
            recent = page.locator('#card-recent').bounding_box()
            return {'x': 0, 'y': 0, 'width': WIDTH, 'height': recent['y'] + recent['height'] + 24}

        # 1 overview: dashboard with flextime, quota, hours, calendar, open points and the recent entries
        save(page, 'overview.png', clip=overview_clip())

        # 7 entry list with the decimal hours (industrial time), the exact duration and the remote/office split
        page.evaluate("showView('entries')")
        page.wait_for_selector('#daily-record-list > li >> nth=4')
        page.wait_for_timeout(300)
        to_top(page, '#view-entries .section', margin=10)
        sec = page.locator('#view-entries .section').bounding_box()
        fifth = page.locator('#daily-record-list > li').nth(4).bounding_box()    # 22.11. (two), 21., 20., 19.11.
        save(page, 'history.png', clip={'x': sec['x'], 'y': sec['y'], 'width': sec['width'],
                                        'height': fifth['y'] + fifth['height'] - sec['y'] + 8})

        # 2 flextime monitor: tile, breakdown, notice
        page.evaluate("showView('flex')")
        page.wait_for_selector('[data-fmon="current"]')
        page.wait_for_selector('#flex-chart-body [data-flex-chart]')
        page.wait_for_timeout(500)
        if page.locator('[data-fmon="changes"]').count():
            page.locator('[data-fmon="changes"]').evaluate('d => d.open = false')
        save(page, 'flex.png', clip=union(page, '#flex-monitor-title', '[data-fmon="must-inform"]'))

        # 3 plan
        save(page, 'plan.png', clip=union(page, '#flex-monitor h3', '[data-fmon="flex-alt"]', pad=6))

        # 6 flextime trend with zones and advice (up to the month analysis)
        to_top(page, '#flex-chart-title', margin=30)
        top = page.locator('#flex-chart-title').bounding_box()
        month = page.locator('#flex-chart-body h3').nth(1).bounding_box()
        save(page, 'trend.png', clip={'x': sec['x'], 'y': top['y'] - 24, 'width': sec['width'],
                                      'height': month['y'] - top['y'] + 12})

        # 4 entry form with preview (not saved)
        page.evaluate("showView('overview')")
        page.evaluate("openEntryDialog('2030-11-25')")
        page.wait_for_selector('#entry-modal[open]')
        page.fill('#input-date', '2030-11-25')
        page.fill('#input-start', '08:00')
        page.fill('#input-end', '15:30')
        page.fill('#input-pause', '30')
        page.select_option('#input-location', 'mixed')
        page.fill('#input-remote', '3')
        page.dispatch_event('#input-end', 'input')
        page.wait_for_timeout(400)
        save(page.locator('#entry-modal'), 'entry.png')
        page.evaluate('closeEntryDialog()')

        # 5 statement import preview
        page.add_style_tag(content='#pdf-file-input::file-selector-button { display: none; }')   # browser's own label
        page.evaluate("openDialog('pdf-import-modal')")
        page.set_input_files('#pdf-file-input', os.path.join(DEMO_DIR, 'TimeStatement_20301101_20301122.pdf'))
        page.click('#pdf-analyze-btn')
        page.wait_for_selector('#pdf-import-btn', state='visible')
        page.wait_for_timeout(400)
        page.locator('.toast').evaluate_all('ts => ts.forEach(t => t.remove())')     # keep the dialog clean
        save(page.locator('#pdf-import-modal'), 'import.png')
        page.evaluate("document.getElementById('pdf-import-modal').close()")

        # 8 quarter report
        page.evaluate('handleFinalReport()')
        page.wait_for_selector('#final-report-modal[open]')
        page.wait_for_timeout(600)
        save(page.locator('#final-report-modal'), 'report.png')
        page.evaluate("document.getElementById('final-report-modal').close()")

        # 1 and 2 again in dark mode
        page.evaluate('toggleDarkMode()')
        page.wait_for_timeout(600)
        save(page, 'overview:dark.png', clip=overview_clip())
        page.evaluate("showView('flex')")
        page.wait_for_timeout(600)
        save(page.locator('#flex-monitor-section'), 'flex:dark.png')
        browser.close()
        if errors:
            print('JavaScript-Fehler:', errors)
finally:
    server.terminate()
    server.wait(timeout=10)
print('Bilder:', ', '.join(shots))
