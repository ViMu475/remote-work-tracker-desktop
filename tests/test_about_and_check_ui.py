"""The "About" dialog (author, version, links, QR code), the privacy exception for its contact address, and the
page texts of the statement check in both languages."""
import os
import re
import shutil
import subprocess
import sys

import pytest

from config import Config

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import check_privacy  # noqa: E402

JS = open(os.path.join(ROOT, 'static', 'js', 'app.js'), encoding='utf-8').read()
HTML = open(os.path.join(ROOT, 'templates', 'index.html'), encoding='utf-8').read()
QR = os.path.join(ROOT, 'static', 'img', 'qr-github.svg')
GITHUB = 'https://github.com/ViMu475'
PRIVACY = 'https://github.com/ViMu475/remote-work-tracker-android/blob/main/PRIVACY.md'
CONTACT = 'IllyriaSupport' + '@' + 'gmail.com'      # split: the guard scans this file too


def language_block(name):
    start = JS.index(f'    {name}: {{') + len(f'    {name}: {{')
    return JS[start:JS.index('\n    }', start)]


def texts(block):
    return dict(re.findall(r"(\w+): '((?:[^'\\]|\\.)*)'", block))


DE, EN = texts(language_block('de')), texts(language_block('en'))


# ── About dialog ───────────────────────────────────────────────────────────────────────────────────────

def test_about_dialog_shows_version_author_license_and_links(client):
    html = client.get('/').get_data(as_text=True)
    dialog = html[html.index('<dialog id="about-modal"'):]
    dialog = dialog[:dialog.index('</dialog>')]
    assert 'Remote Work Tracker' in dialog
    assert f'>{Config.VERSION}<' in dialog and Config.VERSION == '1.3.1'
    assert '>ViMu475<' in dialog and '>MIT<' in dialog
    assert f'href="{GITHUB}"' in dialog and f'href="{PRIVACY}"' in dialog and f'href="mailto:{CONTACT}"' in dialog
    assert 'src="/static/img/qr-github.svg"' in dialog
    assert "openDialog('about-modal')" in html


def test_about_dialog_loads_nothing_from_outside():
    dialog = HTML[HTML.index('<dialog id="about-modal"'):]
    dialog = dialog[:dialog.index('</dialog>')]
    assert not re.search(r'\bsrc="https?://', dialog)
    assert all('rel="noopener noreferrer"' in a for a in re.findall(r'<a [^>]*target="_blank"[^>]*>', dialog))


def test_the_qr_code_file_exists_and_is_plain_svg():
    svg = open(QR, encoding='utf-8').read()
    assert svg.startswith('<svg') and 'viewBox="0 0 37 37"' in svg          # version 3 (29 modules) + quiet zone
    assert '<script' not in svg and 'href' not in svg and GITHUB in svg


def _qr_png(tmp_path):
    from PIL import Image, ImageDraw
    svg = open(QR, encoding='utf-8').read()
    scale = 8
    img = Image.new('L', (37 * scale, 37 * scale), 255)
    draw = ImageDraw.Draw(img)
    for x, y, w, h in re.findall(r'<rect x="(\d+)" y="(\d+)" width="(\d+)" height="(\d+)"/>', svg):
        x, y, w, h = int(x), int(y), int(w), int(h)
        draw.rectangle([x * scale, y * scale, (x + w) * scale - 1, (y + h) * scale - 1], fill=0)
    path = tmp_path / 'qr.png'
    img.save(path)
    return path


@pytest.mark.skipif(not shutil.which('zbarimg'), reason='zbarimg (zbar-tools) not installed')
def test_the_qr_code_decodes_to_the_github_page(tmp_path):
    out = subprocess.run(['zbarimg', '--raw', '-q', str(_qr_png(tmp_path))], capture_output=True, text=True, timeout=30)
    assert out.stdout.strip() == GITHUB


# ── privacy guard: one public contact address, in one file only ───────────────────────────────────────

def test_the_contact_address_is_allowed_only_in_the_about_dialog(tmp_path):
    (tmp_path / 'templates').mkdir()
    (tmp_path / 'templates' / 'index.html').write_text(f'<a href="mailto:{CONTACT}">{CONTACT}</a>', encoding='utf-8')
    assert check_privacy.scan(str(tmp_path)) == []


@pytest.mark.parametrize('rel, text', [
    ('static/js/app.js', f"const mail = '{CONTACT}';"),                       # same address, other file
    ('README.md', CONTACT),
    ('templates/index.html', 'someone.else' + '@' + 'gmail.com'),                      # same file, other address
    ('templates/index.html', 'illyriasupport' + '@' + 'gmail.de'),
])
def test_other_addresses_and_files_still_fail(tmp_path, rel, text):
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
    assert [f[2] for f in check_privacy.scan(str(tmp_path))] == ['e-mail address']


def test_the_contact_address_appears_nowhere_else_in_the_repository():
    files = check_privacy.publishable_files(ROOT)
    if files is None:
        pytest.skip('not a Git checkout')
    hits = []
    for path in files:
        rel = os.path.relpath(path, ROOT).replace(os.sep, '/')
        if rel.startswith('tests/') or rel == 'tools/check_privacy.py' or not os.path.isfile(path):
            continue
        try:
            if CONTACT.lower() in open(path, encoding='utf-8').read().lower():
                hits.append(rel)
        except (UnicodeDecodeError, OSError):
            continue
    assert hits == ['templates/index.html']


# ── page texts ─────────────────────────────────────────────────────────────────────────────────────────

CHECK_KEYS = ('chk_incomplete_days', 'chk_hints', 'chk_only_warning', 'chk_ack', 'chk_unack', 'chk_acked',
              'chk_no_entry', 'chk_ack_aria', 'chk_err', 'fmon_statement_incomplete', 'about_btn', 'about_title',
              'about_version', 'about_author', 'about_project', 'about_license', 'about_privacy', 'about_contact',
              'about_qr')


@pytest.mark.parametrize('key', CHECK_KEYS)
def test_every_new_text_exists_in_both_languages_with_the_same_placeholders(key):
    assert DE.get(key) and EN.get(key)
    assert set(re.findall(r'\{\w+\}', DE[key])) == set(re.findall(r'\{\w+\}', EN[key]))


def test_the_texts_the_user_asked_for():
    assert DE['chk_incomplete_days'] == '{n} Tage unvollständig' and DE['chk_ack'] == 'Geprüft'
    assert DE['fmon_statement_incomplete'] == 'Nachweis unvollständig: {n} Tage – Gleitzeit kann abweichen'
    assert DE['fmon_statement_incomplete_one'] == 'Nachweis unvollständig: 1 Tag – Gleitzeit kann abweichen'   # singular, not '1 Tage'
    assert DE['about_title'] == 'Über die App' and EN['about_btn'] == 'About'


def test_every_i18n_key_in_the_page_has_a_text():
    for key in re.findall(r'data-i18n(?:-aria|-title|-alt)?="(\w+)"', HTML):
        assert key in DE and key in EN, key


def test_the_page_has_what_the_script_uses_for_the_check():
    assert 'id="pdf-checks"' in HTML
    for name in ('checkListHtml', 'dayCheckHtml', 'handleCheckAck', 'openRedDays', 'monthFindings'):
        assert f'function {name}' in JS
    assert '/api/statement_check/ack' in JS and '/api/statement_check/unack' in JS
    # the single and the batch import send what the server needs to check the statement again
    single = JS.split('async function handlePdfImport')[1].split('\nfunction ')[0]
    assert 'extractedStatementCheck' in single
    batch = JS.split('async function handleBatchImport')[1]
    for field in ('day_info', 'messages', 'key_date'):
        assert field in batch and field in JS.split('async function handlePdfUpload')[1]


def test_the_border_classes_are_in_the_stylesheet():
    css = open(os.path.join(ROOT, 'static', 'css', 'app.css'), encoding='utf-8').read()
    for cls in ('.chk-day', '.chk-red', '.chk-yellow', '.chk-acked', '.chk-done', '.chk-box', '.about-qr'):
        assert cls in css, cls
