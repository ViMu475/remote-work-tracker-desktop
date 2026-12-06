"""Time statements are confidential: they are read on this computer only and never uploaded.

Guards against the return of an external (AI) PDF fallback: no source file may mention such a service or
its key, no requirements file may pull in a Google AI package, and reading an unreadable PDF must not open
any network connection.
"""
import os
import re
import socket
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, ROOT)

SKIP_DIRS = {'.git', 'venv', '.venv', '.venv-build', 'build', 'dist', 'node_modules', '__pycache__',
             '.pytest_cache', 'real_statements', '.idea'}
SOURCE_SUFFIXES = {'.py', '.js', '.html', '.spec', '.sh', '.bat', '.yml', '.yaml', '.txt'}
SELF = os.path.abspath(__file__)
# assembled from pieces so that this file does not match itself
FORBIDDEN = re.compile('|'.join(['gem' + 'ini', 'gen' + 'ai', 'GOOGLE_' + 'API_KEY', 'generative' + 'ai']), re.I)
FORBIDDEN_PACKAGES = re.compile(r'^\s*(google[-_.](generative|genai|ai|cloud)[\w.-]*|vertexai)\b', re.I | re.M)


def source_files():
    for folder, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            path = os.path.join(folder, name)
            if os.path.splitext(name)[1].lower() in SOURCE_SUFFIXES and os.path.abspath(path) != SELF:
                yield path


def test_no_source_file_mentions_an_external_pdf_service():
    hits = []
    for path in source_files():
        try:
            with open(path, encoding='utf-8') as fh:
                for number, line in enumerate(fh, 1):
                    if FORBIDDEN.search(line):
                        hits.append(f'{os.path.relpath(path, ROOT)}:{number}')
        except (UnicodeDecodeError, OSError):
            continue
    assert hits == []


def test_requirements_contain_no_google_ai_package():
    names = [n for n in os.listdir(ROOT) if n.startswith('requirements') and n.endswith('.txt')]
    assert 'requirements.txt' in names
    for name in names:
        with open(os.path.join(ROOT, name), encoding='utf-8') as fh:
            assert not FORBIDDEN_PACKAGES.search(fh.read()), name


def test_the_guard_patterns_work():
    assert FORBIDDEN.search('import google.' + 'generative' + 'ai as x')
    assert FORBIDDEN_PACKAGES.search('flask\ngoogle-' + 'generativeai\n')
    assert not FORBIDDEN_PACKAGES.search('flask\npdfplumber\n')


@pytest.fixture
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        pytest.fail(f'network connection attempted: {args[1:]!r}')
    monkeypatch.setattr(socket.socket, 'connect', refuse)
    monkeypatch.setattr(socket.socket, 'connect_ex', refuse)
    monkeypatch.setattr(socket, 'create_connection', refuse)
    monkeypatch.setattr(socket, 'getaddrinfo', refuse)


@pytest.mark.parametrize('content', [b'%PDF-1.4 this is not a real pdf', b'plain text, no pdf at all'])
def test_unreadable_pdf_opens_no_connection_and_is_not_readable(tmp_path, no_network, content):
    from services.pdf_service import PDFService
    path = tmp_path / 'unreadable.pdf'
    path.write_bytes(content)
    result = PDFService().analyze_pdf(str(path))
    assert result == {'success': False, 'message': 'Could not extract sessions from PDF.', 'sessions': []}


def test_statement_without_bookings_opens_no_connection(tmp_path, no_network):
    """A real, readable PDF without bookings: nothing found locally, still nothing goes out."""
    reportlab = pytest.importorskip('reportlab.pdfgen.canvas')
    from services.pdf_service import PDFService
    path = tmp_path / 'empty_statement.pdf'
    c = reportlab.Canvas(str(path))
    c.drawString(72, 750, 'from 01.07.2031 to 31.07.2031')
    c.drawString(72, 730, 'nothing booked in this invented month')
    c.save()
    result = PDFService().analyze_pdf(str(path))
    assert result['success'] is False and result['sessions'] == []
    assert result['message'] == 'Could not extract sessions from PDF.'


def test_analyze_route_reports_not_readable_without_network(client, no_network):
    import io
    response = client.post('/api/pdf/analyze', data={'file': (io.BytesIO(b'%PDF-1.4 broken'), 'broken.pdf')},
                           content_type='multipart/form-data')
    body = response.get_json()
    assert response.status_code == 200
    assert body['success'] is False and body['sessions'] == []
    assert body['message'] == 'Could not extract sessions from PDF.'
