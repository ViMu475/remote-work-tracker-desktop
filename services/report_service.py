import io

from config import Config
from services.timeexact import entry_net_seconds, entry_remote_seconds, hours, hours_to_seconds, minutes_to_seconds
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.pdfgen import canvas as pdf_canvas

MONTHS_EN = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
             'November', 'December']
TEXTS = {
    'de': {'title': 'Monatsbericht {month} {year}', 'soll': 'Soll-Stunden gesamt', 'ist': 'Ist Arbeitszeit',
           'remote': 'Ist Remote', 'quote': 'Individuelle Quote', 'max': 'Max Remote', 'days': 'Tägliche Einträge:',
           'line': '{date}: {start}-{end} Pause {pause} min | Remote {remote}h | Gesamt {total}h',
           'file': 'Monatsbericht_{month}_{year}.pdf',
           'open_items': 'Offene Punkte im Nachweis', 'open_item': '{date}: {text}'},
    'en': {'title': 'Monthly report {month} {year}', 'soll': 'Target hours', 'ist': 'Actual working time',
           'remote': 'Actual remote', 'quote': 'Individual quota', 'max': 'Max remote', 'days': 'Daily entries:',
           'line': '{date}: {start}-{end} break {pause} min | remote {remote}h | total {total}h',
           'file': 'Monthly_report_{month}_{year}.pdf',
           'open_items': 'Open items in the statement', 'open_item': '{date}: {text}'},
}


def _de(value, digits=2):
    """A number in German format ("8,25")."""
    return f'{value:.{digits}f}'.replace('.', ',')


def _de_date(iso):
    """An ISO date in German format ("04.11.2030"); anything else unchanged."""
    parts = str(iso).split('-')
    return f'{parts[2]}.{parts[1]}.{parts[0]}' if len(parts) == 3 else str(iso)


def _number(value, language, digits=2):
    return _de(value, digits) if language == 'de' else f'{value:.{digits}f}'


def _hours_text(value, language):
    """Hours of the summary with 2 decimals, decided on the exact seconds like everywhere else (16,955 h -> 16,96;
    formatting the float would give 16,95)."""
    return _number(float(hours(hours_to_seconds(value))), language)


def _pause(minutes, language):
    """The break as entered: whole minutes '45', with seconds 'M:SS' ('45:30')."""
    seconds = minutes_to_seconds(float(minutes))
    if seconds % 60 == 0:
        return _number(float(minutes), language, 0)
    return f'{seconds // 60}:{seconds % 60:02d}'


def _date(iso, language):
    """04.11.2030 in German, 04/11/2030 in English."""
    german = _de_date(iso)
    return german if language == 'de' else german.replace('.', '/')


def month_label(month_name, language):
    """The month (stored with its German name) in the report language."""
    if language == 'en' and month_name in Config.MONATS_NUMMERN:
        return MONTHS_EN[Config.MONATS_NUMMERN[month_name] - 1]
    return month_name


def report_filename(month_name, year, language='de'):
    language = language if language in TEXTS else 'de'
    return TEXTS[language]['file'].format(month=month_label(month_name, language), year=year)


class ReportService:
    def generate_monthly_pdf(self, month_data, day_records, language='de', open_items=None):
        """The monthly report as PDF bytes, in German (comma, 04.11.2030) or English (point, 04/11/2030).

        `open_items`: findings of the statement check that were not acknowledged (services/statement_check.py);
        they get their own section, which is left out when there are none.
        """
        language = language if language in TEXTS else 'de'
        tx = TEXTS[language]
        buffer = io.BytesIO()
        c = pdf_canvas.Canvas(buffer, pagesize=A4)
        width, height = A4

        y = height - 2*cm
        c.setFont("Helvetica-Bold", 16)
        c.drawString(2*cm, y, tx['title'].format(month=month_label(month_data['monat'], language), year=month_data['jahr']))
        y -= 1*cm

        c.setFont("Helvetica", 11)
        lines = [
            f"{tx['soll']}: {_hours_text(month_data['soll_stunden_gesamt'], language)}",
            f"{tx['ist']}: {_hours_text(month_data['ist_arbeitszeit_laufend'], language)}",
            f"{tx['remote']}: {_hours_text(month_data['ist_remote_stunden_laufend'], language)}",
            f"{tx['quote']}: {_number(month_data['individuelle_quote'], language, 0)}%",
            f"{tx['max']}: {_hours_text(month_data['max_remote_stunden'], language)}",
        ]
        for line in lines:
            c.drawString(2*cm, y, line)
            y -= 0.7*cm

        if day_records:
            y -= 0.5*cm
            c.setFont("Helvetica-Bold", 12)
            c.drawString(2*cm, y, tx['days'])
            y -= 0.6*cm
            c.setFont("Helvetica", 9)
            for r in day_records:
                line = tx['line'].format(date=_date(r['datum'], language), start=r['startTime'], end=r['endTime'],
                                         pause=_pause(r['pauseMinutes'], language),
                                         # 2 decimals decided on the exact seconds (services/timeexact.py)
                                         remote=_number(float(hours(entry_remote_seconds(r, allow_str=True))), language),
                                         total=_number(float(hours(entry_net_seconds(r, allow_str=True))), language))
                c.drawString(2*cm, y, line[:120])
                y -= 0.5*cm
                if y < 2*cm:
                    c.showPage()
                    y = height - 2*cm

        items = [f for f in open_items or [] if isinstance(f, dict) and f.get('date')]
        if items:
            if y < 4*cm:
                c.showPage()
                y = height - 2*cm
            y -= 0.5*cm
            c.setFont("Helvetica-Bold", 12)
            c.drawString(2*cm, y, tx['open_items'] + ':')
            y -= 0.6*cm
            c.setFont("Helvetica", 9)
            for f in items:
                marker = '!' if f.get('level') == 'red' else '?'
                text = f.get('text_en' if language == 'en' else 'text_de') or f.get('code', '')
                c.drawString(2*cm, y, (f"{marker} " + tx['open_item'].format(date=_date(f['date'], language), text=text))[:120])
                y -= 0.5*cm
                if y < 2*cm:
                    c.showPage()
                    y = height - 2*cm

        c.showPage()
        c.save()
        pdf = buffer.getvalue()
        buffer.close()
        return pdf
