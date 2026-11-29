"""Tests for services/report_service.py"""
import pytest
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from services.report_service import ReportService


def _make_month_data(**overrides):
    data = {
        "monat": "Januar",
        "jahr": 2026,
        "soll_stunden_gesamt": 168.0,
        "ist_arbeitszeit_laufend": 80.0,
        "ist_remote_stunden_laufend": 32.0,
        "max_remote_stunden": 67.2,
        "individuelle_quote": 40,
    }
    data.update(overrides)
    return data


def _make_day_record(day=1, **overrides):
    rec = {
        "datum": f"2026-01-{day:02d}",
        "startTime": "08:00",
        "endTime": "16:30",
        "pauseMinutes": 30,
        "remoteStundenHeute": 4.0,
        "totalStundenHeute": 8.0,
    }
    rec.update(overrides)
    return rec


class TestReportService:
    def setup_method(self):
        self.svc = ReportService()

    def test_generates_valid_pdf_bytes(self):
        """Normal month data + 2 records -> returns bytes starting with %PDF."""
        month = _make_month_data()
        records = [_make_day_record(day=5), _make_day_record(day=6)]

        result = self.svc.generate_monthly_pdf(month, records)

        assert isinstance(result, bytes)
        assert result[:5] == b"%PDF-"
        assert len(result) > 0

    def test_empty_records(self):
        """Month data + empty list -> still generates valid PDF."""
        month = _make_month_data()

        result = self.svc.generate_monthly_pdf(month, [])

        assert isinstance(result, bytes)
        assert result[:5] == b"%PDF-"

    def test_many_records_pagination(self):
        """22 records -> generates larger PDF (pagination works)."""
        month = _make_month_data()
        records = [_make_day_record(day=d) for d in range(1, 23)]

        result_many = self.svc.generate_monthly_pdf(month, records)
        result_few = self.svc.generate_monthly_pdf(month, [_make_day_record()])

        assert isinstance(result_many, bytes)
        assert result_many[:5] == b"%PDF-"
        assert len(result_many) > len(result_few)


def test_the_german_monthly_report_uses_comma_and_german_dates():
    import re
    from services.report_service import _de, _de_date
    assert (_de(8.25), _de(40.0, 0), _de_date('2030-11-04'), _de_date('kaputt')) == ('8,25', '40', '04.11.2030', 'kaputt')


def test_the_day_list_shows_the_warning_in_the_page_language():
    import os
    js = open(os.path.join(os.path.dirname(__file__), '..', 'static', 'js', 'app.js'), encoding='utf-8').read()
    body = js[js.index('function pauseWarningText'):]
    assert "currentLang() === 'en' ? rec.pauseWarningEn : rec.pauseWarningDe" in body[:body.index('\n}\n')]
    assert 'escapeHtml(r.pauseWarning)' not in js


def _pdf_text(data):
    import io
    import pdfplumber
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return '\n'.join(page.extract_text() or '' for page in pdf.pages)


MONTH = {'monat': 'November', 'jahr': 2030, 'soll_stunden_gesamt': 160.0, 'ist_arbeitszeit_laufend': 82.5,
         'ist_remote_stunden_laufend': 24.25, 'individuelle_quote': 40.0, 'max_remote_stunden': 64.0}
DAY = {'datum': '2030-11-04', 'startTime': '08:00', 'endTime': '16:45', 'pauseMinutes': 30,
       'remoteStundenHeute': 8.25, 'totalStundenHeute': 8.25}


def test_the_monthly_report_in_german():
    text = _pdf_text(ReportService().generate_monthly_pdf(MONTH, [DAY], 'de'))
    assert 'Monatsbericht November 2030' in text and 'Ist Remote: 24,25' in text
    assert '04.11.2030: 08:00-16:45 Pause 30 min | Remote 8,25h | Gesamt 8,25h' in text


def test_the_monthly_report_in_english():
    text = _pdf_text(ReportService().generate_monthly_pdf(dict(MONTH, monat='März'), [DAY], 'en'))
    assert 'Monthly report March 2030' in text and 'Actual remote: 24.25' in text and 'Individual quota: 40%' in text
    assert '04/11/2030: 08:00-16:45 break 30 min | remote 8.25h | total 8.25h' in text
    assert 'Monatsbericht' not in text and 'Tägliche' not in text


def test_the_file_name_follows_the_language():
    from services.report_service import report_filename
    assert report_filename('März', 2030, 'de') == 'Monatsbericht_März_2030.pdf'
    assert report_filename('März', 2030, 'en') == 'Monthly_report_March_2030.pdf'


def test_the_route_uses_the_language_of_the_app(client):
    client.post('/api/language', json={'language': 'en'})
    resp = client.get('/api/report/monthly_pdf')
    assert resp.status_code == 200 and 'Monthly_report_March_2026.pdf' in resp.headers['Content-Disposition']
    assert 'Monthly report March 2026' in _pdf_text(resp.data)
    client.post('/api/language', json={'language': 'de'})
    resp = client.get('/api/report/monthly_pdf')
    assert 'Monatsbericht_März_2026.pdf' in resp.headers['Content-Disposition']
