"""Statement check through the routes: analyse, import, acknowledge, edit, delete, batch, monthly report.

The statements are INVENTED (round times, February/March 2026 next to the frozen test date 15.03.2026).
"""
import io
import json

import pdfplumber
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from services.report_service import ReportService

HEAD = 'Day from to Hrs Plnd Skel. Flex OT DWS'


def pdf_bytes(lines):
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    y = 800
    for line in lines:
        c.drawString(40, y, line)
        y -= 16
        if y < 40:
            c.showPage()
            y = 800
    c.save()
    return buffer.getvalue()


def february(fixed=False, messages=True):
    """February 2026: 02 clean, 03 clock-out missing (fixed: complete), 04 no booking, 05 only morning, 06 auto-closed."""
    lines = ['Time Statement', 'from 01.02.2026 to 28.02.2026', 'Month: February - 2026', HEAD,
             '02 MO Time Postings : Remote Work 08:00 16:00 8,00 8,00 7,50 0,00 0,00 ZA01',
             '03 TU Time Postings : At work 08:00 16:00 8,00 8,00 7,50 0,00 0,00 ZA01' if fixed else
             '03 TU Time Postings : At work 08:00 : 0,00 8,00 0,00 8,00- 0,00 ZA01',
             '04 WE 0,00 8,00 0,00 8,00- 0,00 ZA01',
             '05 TH Time Postings : Remote Work 08:00 12:00 4,00 8,00 4,00 4,00- 0,00 ZA01',
             '06 FR Time Postings : Remote Work 08:00 16:00 8,00 8,00 7,50 0,00 0,00 ZA01',
             'Monthly Overview for Key Date 27.02.2026']
    if messages:
        lines += ['Messages', 'Date Message Hours Type', '06.02.2026 Pair automatically delimited Note']
    return pdf_bytes(lines)


def january():
    return pdf_bytes(['Time Statement', 'from 01.01.2026 to 31.01.2026', 'Month: January - 2026', HEAD,
                      '05 MO Time Postings : Remote Work 08:00 16:00 8,00 8,00 7,50 0,00 0,00 ZA01',
                      '30 FR Time Postings : At work 08:00 : 0,00 8,00 0,00 8,00- 0,00 ZA01'])


def march():
    return pdf_bytes(['Time Statement', 'from 01.03.2026 to 31.03.2026', 'Month: March - 2026', HEAD,
                      '02 MO Time Postings : Remote Work 08:00 16:00 8,00 8,00 7,50 0,00 0,00 ZA01',
                      '04 WE Time Postings : At work 08:00 : 0,00 8,00 0,00 8,00- 0,00 ZA01'])


def analyze(client, content, name='TimeStatement.pdf'):
    res = client.post('/api/pdf/analyze', data={'file': (io.BytesIO(content), name)}, content_type='multipart/form-data')
    assert res.status_code == 200
    return res.get_json()


def import_like_the_page(client, result):
    """What static/js/app.js sends to /api/pdf/import after the analysis."""
    st = result.get('structure') or {}
    body = {'sessions': result['sessions'], 'flex_balance': result.get('flex_balance'),
            'day_info': result.get('day_info') or [], 'messages': result.get('messages') or [],
            'year': st.get('year'), 'month': st.get('month'), 'key_date': result.get('key_date')}
    return client.post('/api/pdf/import', json=body).get_json()


def codes(findings):
    return [(f['date'], f['code']) for f in findings]


FEB = [('2026-02-03', 'INCOMPLETE_BOOKING'), ('2026-02-04', 'NO_BOOKING'), ('2026-02-05', 'ONLY_MORNING'),
       ('2026-02-06', 'AUTO_DELIMITED')]


def test_analyze_returns_the_findings_before_anything_is_saved(client):
    result = analyze(client, february())
    assert result['success'] and codes(result['checks']) == FEB
    assert [f['level'] for f in result['checks']] == ['red', 'red', 'red', 'yellow']
    state = client.get('/api/state').get_json()
    assert not state.get('statement_checks')


def test_import_stores_the_findings_of_the_month_and_never_blocks(client):
    body = import_like_the_page(client, analyze(client, february()))
    assert body['success'] and body['imported_count'] == 3           # 02, 05, 06: the import itself is unchanged
    assert codes(body['checks']) == FEB
    month = body['state']['statement_checks']['2026-02']
    assert codes(month['findings']) == FEB and month['acknowledged'] == [] and month['key_date'] == '2026-02-27'


def test_import_without_check_data_keeps_working(client):
    result = analyze(client, february())
    body = client.post('/api/pdf/import', json={'sessions': result['sessions']}).get_json()
    assert body['success'] and body['checks'] == [] and not body['state'].get('statement_checks')


def test_acknowledge_and_undo(client):
    import_like_the_page(client, analyze(client, february()))
    res = client.post('/api/statement_check/ack', json={'date': '2026-02-04', 'code': 'NO_BOOKING'})
    assert res.status_code == 200
    assert res.get_json()['state']['statement_checks']['2026-02']['acknowledged'] == ['2026-02-04|NO_BOOKING']
    res = client.post('/api/statement_check/unack', json={'date': '2026-02-04', 'code': 'NO_BOOKING'})
    assert res.get_json()['state']['statement_checks']['2026-02']['acknowledged'] == []
    # ack with acknowledged=false is the same as unack
    client.post('/api/statement_check/ack', json={'date': '2026-02-04', 'code': 'NO_BOOKING'})
    res = client.post('/api/statement_check/ack', json={'date': '2026-02-04', 'code': 'NO_BOOKING', 'acknowledged': False})
    assert res.get_json()['state']['statement_checks']['2026-02']['acknowledged'] == []


def test_acknowledging_something_that_is_not_there_is_refused(client):
    import_like_the_page(client, analyze(client, february()))
    for body in ({'date': '2026-02-02', 'code': 'NO_BOOKING'}, {'date': '2026-02-04', 'code': 'BOGUS'},
                 {'date': 'x', 'code': 'NO_BOOKING'}, {}, None):
        res = client.post('/api/statement_check/ack', json=body)
        assert res.status_code == 404 and res.get_json()['success'] is False


def test_acknowledgement_is_kept_when_the_same_statement_is_imported_again(client):
    import_like_the_page(client, analyze(client, february()))
    client.post('/api/statement_check/ack', json={'date': '2026-02-06', 'code': 'AUTO_DELIMITED'})
    body = import_like_the_page(client, analyze(client, february()))
    month = body['state']['statement_checks']['2026-02']
    assert codes(month['findings']) == FEB and month['acknowledged'] == ['2026-02-06|AUTO_DELIMITED']


def test_a_newer_statement_fixes_a_day_and_its_acknowledgement_is_cleaned(client):
    import_like_the_page(client, analyze(client, february()))
    client.post('/api/statement_check/ack', json={'date': '2026-02-03', 'code': 'INCOMPLETE_BOOKING'})
    client.post('/api/statement_check/ack', json={'date': '2026-02-05', 'code': 'ONLY_MORNING'})
    body = import_like_the_page(client, analyze(client, february(fixed=True, messages=False)))
    month = body['state']['statement_checks']['2026-02']
    assert codes(month['findings']) == [('2026-02-04', 'NO_BOOKING'), ('2026-02-05', 'ONLY_MORNING')]
    assert month['acknowledged'] == ['2026-02-05|ONLY_MORNING']


def test_adding_an_entry_on_a_red_day_acknowledges_its_booking_findings(client):
    import_like_the_page(client, analyze(client, february()))
    res = client.post('/api/protokoll', json={'datum': '2026-02-04', 'start': '08:00', 'end': '16:30', 'pause': 30,
                                              'location': 'remote'})
    assert res.status_code == 200
    month = res.get_json()['state']['statement_checks']['2026-02']
    assert month['acknowledged'] == ['2026-02-04|NO_BOOKING']


def test_editing_an_entry_on_a_red_day_acknowledges_its_booking_findings(client):
    state = import_like_the_page(client, analyze(client, february()))['state']
    entry = state['daily_records']['2026-02-05'][0]
    res = client.put(f"/api/update/{entry['id']}", json={'datum': '2026-02-05', 'start': '08:00', 'end': '16:30',
                                                          'pause': 30, 'location': 'remote'})
    assert res.status_code == 200
    month = res.get_json()['state']['statement_checks']['2026-02']
    assert month['acknowledged'] == ['2026-02-05|ONLY_MORNING']
    # the yellow finding of another day and the other red days stay open
    open_codes = {f['code'] for f in month['findings']} - {a.split('|')[1] for a in month['acknowledged']}
    assert open_codes == {'INCOMPLETE_BOOKING', 'NO_BOOKING', 'AUTO_DELIMITED'}


def test_an_entry_on_another_day_acknowledges_nothing(client):
    import_like_the_page(client, analyze(client, february()))
    res = client.post('/api/protokoll', json={'datum': '2026-02-09', 'start': '08:00', 'end': '16:30', 'pause': 30})
    assert res.get_json()['state']['statement_checks']['2026-02']['acknowledged'] == []


def test_delete_all_entries_resets_the_checks(client):
    import_like_the_page(client, analyze(client, february()))
    state = client.post('/api/delete_all_entries').get_json()['state']
    assert state['statement_checks'] == {}


def test_clear_all_history_resets_the_checks(client):
    import_like_the_page(client, analyze(client, february()))
    state = client.post('/api/clear_all_history').get_json()['state']
    assert state['statement_checks'] == {}


def test_batch_import_stores_the_checks_per_month(client):
    files = [('jan.pdf', january()), ('feb.pdf', february())]
    data = {'files': [(io.BytesIO(content), name) for name, content in files]}
    reports = client.post('/api/pdf/batch/analyze', data=data, content_type='multipart/form-data').get_json()['reports']
    assert [r['key'] for r in reports] == ['2026-01', '2026-02']
    assert codes(reports[0]['checks']) == [('2026-01-30', 'INCOMPLETE_BOOKING')]
    assert codes(reports[1]['checks']) == FEB
    assert all(r['status'] != 'error' for r in reports)               # findings only warn
    months = [{'year': r['year'], 'month': r['month'], 'filename': r['filename'], 'sessions': r['sessions'],
               'flex_balance': r['flex_balance'], 'confirmed': True, 'day_info': r['day_info'],
               'messages': r['messages'], 'key_date': r['key_date']} for r in reports]
    body = client.post('/api/pdf/batch/import', json={'months': months}).get_json()
    assert body['imported_count'] == 2
    checks = body['state']['statement_checks']
    assert sorted(checks) == ['2026-01', '2026-02']
    assert codes(checks['2026-01']['findings']) == [('2026-01-30', 'INCOMPLETE_BOOKING')]
    assert codes(checks['2026-02']['findings']) == FEB
    assert [codes(r['checks']) for r in body['results']] == [[('2026-01-30', 'INCOMPLETE_BOOKING')], FEB]


def test_batch_import_without_check_data_stores_nothing(client):
    data = {'files': [(io.BytesIO(january()), 'jan.pdf')]}
    r = client.post('/api/pdf/batch/analyze', data=data, content_type='multipart/form-data').get_json()['reports'][0]
    month = {'year': r['year'], 'month': r['month'], 'filename': r['filename'], 'sessions': r['sessions'],
             'flex_balance': r['flex_balance'], 'confirmed': True}
    body = client.post('/api/pdf/batch/import', json={'months': [month]}).get_json()
    assert body['imported_count'] == 1 and not body['state'].get('statement_checks')


def _report_text(client):
    res = client.get('/api/report/monthly_pdf')
    assert res.status_code == 200
    with pdfplumber.open(io.BytesIO(res.data)) as pdf:
        return '\n'.join(p.extract_text() or '' for p in pdf.pages)


def test_the_monthly_report_lists_open_items_until_they_are_checked(client):
    import_like_the_page(client, analyze(client, march()))
    text = _report_text(client)
    assert 'Offene Punkte im Nachweis' in text and '04.03.2026: Gehen fehlt' in text
    client.post('/api/statement_check/ack', json={'date': '2026-03-04', 'code': 'INCOMPLETE_BOOKING'})
    assert 'Offene Punkte' not in _report_text(client)


def test_the_monthly_report_in_english_and_without_findings():
    month = {'monat': 'März', 'jahr': 2031, 'soll_stunden_gesamt': 160.0, 'ist_arbeitszeit_laufend': 80.0,
             'ist_remote_stunden_laufend': 40.0, 'individuelle_quote': 40.0, 'max_remote_stunden': 64.0}
    item = {'date': '2031-03-04', 'level': 'red', 'code': 'NO_BOOKING', 'text_de': 'keine Arbeitszeit gebucht',
            'text_en': 'no working time booked'}

    def text(pdf):
        with pdfplumber.open(io.BytesIO(pdf)) as doc:
            return '\n'.join(p.extract_text() or '' for p in doc.pages)
    en = text(ReportService().generate_monthly_pdf(month, [], 'en', open_items=[item]))
    assert 'Open items in the statement' in en and '04/03/2031: no working time booked' in en
    assert 'Open items' not in text(ReportService().generate_monthly_pdf(month, [], 'en', open_items=[]))
    assert 'Offene Punkte' not in text(ReportService().generate_monthly_pdf(month, [], 'de'))


def test_restore_cleans_damaged_checks(client):
    state = client.get('/api/state').get_json()
    state['statement_checks'] = {'2026-02': {'findings': [{'date': '2026-02-04', 'code': 'NO_BOOKING'},
                                                          {'date': '2026-02-04', 'code': 'BOGUS'}],
                                             'acknowledged': ['2026-02-04|NO_BOOKING', 'junk']},
                                 'nonsense': 1}
    res = client.post('/api/restore', data=json.dumps(state), content_type='application/json')
    checks = res.get_json()['state']['statement_checks']
    assert list(checks) == ['2026-02']
    assert codes(checks['2026-02']['findings']) == [('2026-02-04', 'NO_BOOKING')]
    assert checks['2026-02']['acknowledged'] == ['2026-02-04|NO_BOOKING']
