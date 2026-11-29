"""Writes a FICTIONAL SAP time statement PDF for the import screenshot (November 2030 of the demo data).

    venv/bin/python tools/screenshots/make_statement.py <output.pdf>
"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from make_demo import november_flex, november_sessions   # noqa: E402

WEEKDAYS = ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU']


def fmt(hours):
    return f'{abs(hours):.2f}'.replace('.', ',') + ('-' if hours < 0 else '')


def lines():
    from datetime import date
    out = ['TimeStatement', 'from 01.11.2030 to 22.11.2030', 'Individual Results for Each Day',
           'Day  from  to  Hrs  Plnd  Skel. Time  Flex  OT']
    for s in november_sessions():
        d = date.fromisoformat(s['date'])
        net = 8.5 if s['end_time'] == '17:00' else 8.0
        kind = 'Remote Work' if s['is_remote'] else 'At work'
        out.append(f"{d.day:02d} {WEEKDAYS[d.weekday()]}  Time Postings : {kind}  {s['start_time']}  {s['end_time']}  "
                   f"{fmt(net + 0.5)}  8,00  {fmt(net)}  {fmt(net - 8)}  0,00 ZA01")
    flex = november_flex()
    out += ['Monthly Overview for Key Date 22.11.2030',
            f"Flex. Bal. Prev. Period  {fmt(flex['previous'])}",
            f"Flextime Bal. Curr. Period  {fmt(flex['current'])}",
            f"Flextime Balance Total  {fmt(flex['total'])}"]
    return out


def write(path):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(path)
    y = 800
    for line in lines():
        c.setFont('Helvetica', 8)
        c.drawString(30, y, line)
        y -= 13
    c.save()


if __name__ == '__main__':
    write(os.path.abspath(sys.argv[1]))
