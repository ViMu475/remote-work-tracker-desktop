import os
import re
import json
from datetime import datetime
from config import Config
from services.timeexact import hours_exact, statement_hours_to_seconds

# Try to import pdfplumber for local parsing
try:
    import pdfplumber
    PDFPLUMBER_AVAILABLE = True
except ImportError:
    PDFPLUMBER_AVAILABLE = False
    print("WARNING: pdfplumber not installed. Install with: pip install pdfplumber")

# Try to import google.generativeai for AI-based parsing
try:
    import google.generativeai as genai
    GEMINI_AVAILABLE = True
except ImportError:
    GEMINI_AVAILABLE = False
    genai = None


_NUM = r'(\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2})(-)?'
_FLEX_PATTERNS = {
    'previous': r'(?:GLZ-Saldo\s+Vorperiode|Flex\.?\s*Bal\.?\s*Prev\.?\s*Period)\s+' + _NUM,
    'current': r'(?:GLZ-Saldo\s+akt\.?\s*Periode|Flextime\s+Bal\.?\s*Curr\.?\s*Period)\s*' + _NUM,
    'total': r'(?:GLZ-Saldo\s+Gesamt|Flextime\s+Balance\s+Total)\s+' + _NUM,
}


def parse_flex_balance(text):
    """Flextime balance (hours) from the summary of a statement, or None when it has none.

    Keys: previous period, current period, total. A trailing minus sign ("12,50-") means negative.
    Only the first match counts: the same labels appear again in the overtime table on the right.
    """
    result = {}
    for key, pattern in _FLEX_PATTERNS.items():
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            value = float(m.group(1).replace('.', '').replace(',', '.'))
            result[key] = -value if m.group(2) else value
    return result or None


_KEY_DATE_PATTERNS = (
    r'(?:Key\s+Date|Stichtag)\s+(\d{2})\.(\d{2})\.(\d{4})',
    r'(?:up\s+to\s+and\s+including|bis\s+einschlie(?:ß|ss)lich)\s+(\d{2})\.(\d{2})\.(\d{4})',
)
_DAY_NUMBER = re.compile(r'(\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2})(-)?')


def parse_key_date(text):
    """ISO date up to which the time system evaluated the statement ("Key Date 25.11.2026"), or None."""
    for pattern in _KEY_DATE_PATTERNS:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            try:
                return datetime(int(m.group(3)), int(m.group(2)), int(m.group(1))).date().isoformat()
            except ValueError:
                continue
    return None


def credited_hours(line):
    """Hours the time system credited on a day line ("Skel. Time"), or None.

    A day line ends with the columns hours, planned, credited, flex, overtime: the credited time is the
    third number from the end. Lines with fewer than four numbers (days off, continuation bookings) have none.
    """
    numbers = _DAY_NUMBER.findall(line)
    if len(numbers) < 4:
        return None
    value, minus = numbers[-3]
    hours = float(value.replace('.', '').replace(',', '.'))
    return -hours if minus else hours


_TIME = r'\d{1,2}:\d{2}'
_POSTING = re.compile(r'(?:Time Postings|Zeitbuchungen)', re.IGNORECASE)
# a booking with only one time: "Time Postings : At work 07:30 :" (clock-out missing) or
# "Time Postings : At work : 16:00" (clock-in missing); the ":" stands for the empty column
_INCOMPLETE_END = re.compile(r'(?:Time Postings|Zeitbuchungen)\s*:\s*(.+?)\s+(' + _TIME + r')\s+:(?!\d)', re.IGNORECASE)
_INCOMPLETE_START = re.compile(r'(?:Time Postings|Zeitbuchungen)\s*:\s*(.+?)\s+:\s+(' + _TIME + r')', re.IGNORECASE)
# the type of a day line ("Time Postings : At work", "Leave", "Flexitime Compensation", a holiday name):
# everything up to the first time or number
_DAY_TYPE = re.compile(r'^(.*?)(?:(?:^|\s+)(?::\s*)?' + _TIME + r'|(?:^|\s+)\d+,\d{2}|\s*$)')
# an absence on a continuation line: "Leave 12:00 16:00 4,00"
_ABSENCE_CONTINUATION = re.compile(r'^\s*([A-Za-zÄÖÜäöüß][^:]*?)\s+' + _TIME + r'\s+' + _TIME)
_MESSAGES_END = re.compile(r'^\s*(?:Overview for the period|Absence Entitlements|Appendix|Übersicht für den Zeitraum|'
                           r'Abwesenheitskontingente|Anhang)', re.IGNORECASE)
_NOT_ABSENCE = ('off', 'frei', 'arbeitsfrei')
_MESSAGES_HEADER = re.compile(r'^\s*(?:Messages|Meldungen|Nachrichten)\s*$', re.IGNORECASE)
_MESSAGE_LINE = re.compile(r'^\s*(\d{2})\.(\d{2})\.(\d{4})\s+([A-Za-zÄÖÜäöüß].*?)\s*$')
_MESSAGE_TYPE = re.compile(r'\s+(?:Note|Notiz|Hinweis|Information|Info|Error|Fehler|Warning|Warnung)$', re.IGNORECASE)
_MESSAGE_HOURS = re.compile(r'\s+\d{1,3}(?:\.\d{3})*,\d{2}-?$')


def _hours(value, minus):
    hours = float(value.replace('.', '').replace(',', '.'))
    return -hours if minus else hours


def parse_message(line):
    """(ISO date, text) of a line in the "Messages" section ("05.03.2031 Pair automatically delimited Note"), or None.

    The type column (Note, ...) and the hours column are not part of the text.
    """
    m = _MESSAGE_LINE.match(line)
    if not m:
        return None
    text = m.group(4)
    if re.match(r'(?:Page|Seite)\b', text, re.IGNORECASE):
        return None
    try:
        date = datetime(int(m.group(3)), int(m.group(2)), int(m.group(1))).date().isoformat()
    except ValueError:
        return None
    text = _MESSAGE_TYPE.sub('', text)
    text = _MESSAGE_HOURS.sub('', text).strip()
    return (date, text) if text else None


def day_line_numbers(line):
    """(hours, planned, credited) of a day line; columns Hrs, Plnd, Skel., Flex, OT from the end of the line.

    A day line without numbers (public holiday, "off") has no target: planned 0, the others None.
    """
    numbers = _DAY_NUMBER.findall(line)
    if len(numbers) < 4:
        return None, 0.0, None
    hours = _hours(*numbers[-5]) if len(numbers) >= 5 else None
    return hours, _hours(*numbers[-4]), _hours(*numbers[-3])


class PDFService:
    def __init__(self):
        self.model = None
        if GEMINI_AVAILABLE and Config.GOOGLE_API_KEY:
            genai.configure(api_key=Config.GOOGLE_API_KEY)
            self.model = genai.GenerativeModel('gemini-2.0-flash')
        else:
            print("INFO: Gemini not configured. Using local PDF parsing (pdfplumber).")

    def analyze_pdf(self, pdf_path, allow_ai=True):
        """
        Analyze PDF and extract work sessions.
        First tries local pdfplumber parsing for SAP TimeStatements.
        Falls back to Gemini AI if local parsing fails or finds no sessions.
        `allow_ai=False` keeps the document on this computer: the batch import never sends statements out.
        """
        # Try local parsing first (faster, no API needed)
        if PDFPLUMBER_AVAILABLE:
            result = self._parse_sap_timestatement(pdf_path)
            # also a statement whose bookings are all incomplete: the statement check reports them
            if result['success'] and (result['sessions'] or any(
                    d['incomplete'] or d['unread_lines'] for d in result.get('day_info') or [])):
                return result
            print(f"Local parsing found no sessions, trying Gemini...")

        # Fall back to Gemini if available
        if self.model and allow_ai:
            return self._analyze_with_gemini(pdf_path)

        # No method available
        if not PDFPLUMBER_AVAILABLE and not (self.model and allow_ai):
            return {
                "success": False,
                "message": "No PDF parsing method available. Install pdfplumber or configure Google API Key.",
                "sessions": []
            }

        return {
            "success": False,
            "message": "Could not extract sessions from PDF.",
            "sessions": []
        }

    def _parse_sap_timestatement(self, pdf_path):
        """
        Parse SAP TimeStatement PDF format locally using pdfplumber.

        Expected format:
        - Header: "from DD.MM.YYYY to DD.MM.YYYY" or "vom DD.MM.YYYY bis DD.MM.YYYY"
        - Entries: "DD WD  Time Postings/Zeitbuchungen : At work/Remote Work/anwesend  HH:MM  HH:MM  ..."
        """
        try:
            sessions = []
            year = None
            month = None
            period_source = None     # 'header' | 'filename' | 'unrecognized' | 'fallback_now': how reliable year/month are
            period_end = None        # ISO date of the header range end, when the header has one

            print(f"DEBUG: Opening PDF file: {pdf_path}")
            with pdfplumber.open(pdf_path) as pdf:
                full_text = ""
                for page in pdf.pages:
                    text = page.extract_text() or ""
                    full_text += text + "\n"

            print(f"DEBUG: Extracted {len(full_text)} characters from PDF")

            # Extract date range from header (e.g., "from 01.07.2025 to 31.07.2025")
            date_range_match = re.search(r'from\s+(\d{2})\.(\d{2})\.(\d{4})\s+to\s+(\d{2})\.(\d{2})\.(\d{4})', full_text)
            if date_range_match:
                month = int(date_range_match.group(2))
                year = int(date_range_match.group(3))
                period_source = 'header'
                period_end = f"{date_range_match.group(6)}-{date_range_match.group(5)}-{date_range_match.group(4)}"

            # Also try German format "vom DD.MM.YYYY bis DD.MM.YYYY"
            date_range_match_de = re.search(r'vom\s+(\d{2})\.(\d{2})\.(\d{4})\s+bis\s+(\d{2})\.(\d{2})\.(\d{4})', full_text, re.IGNORECASE)
            if date_range_match_de and not year:
                month = int(date_range_match_de.group(2))
                year = int(date_range_match_de.group(3))
                period_source = 'header'
                period_end = f"{date_range_match_de.group(6)}-{date_range_match_de.group(5)}-{date_range_match_de.group(4)}"

            # Also try "Month: July - 2025" format (English)
            month_year_match = re.search(r'Month:\s+(\w+)\s+-\s+(\d{4})', full_text)
            if month_year_match and not year:
                month_names = {
                    'January': 1, 'February': 2, 'March': 3, 'April': 4,
                    'May': 5, 'June': 6, 'July': 7, 'August': 8,
                    'September': 9, 'October': 10, 'November': 11, 'December': 12
                }
                month_name = month_year_match.group(1)
                month = month_names.get(month_name, 1)
                year = int(month_year_match.group(2))
                # an unknown month name still counts as January here (single import); the batch import
                # does not trust it
                period_source = 'header' if month_name in month_names else 'unrecognized'

            # Also try German format "Monat: Juli - 2025"
            month_year_match_de = re.search(r'Monat:\s+(\w+)\s+-\s+(\d{4})', full_text, re.IGNORECASE)
            if month_year_match_de and not year:
                month_names_de = {
                    'Januar': 1, 'Februar': 2, 'März': 3, 'April': 4,
                    'Mai': 5, 'Juni': 6, 'Juli': 7, 'August': 8,
                    'September': 9, 'Oktober': 10, 'November': 11, 'Dezember': 12
                }
                month_name = month_year_match_de.group(1)
                month = month_names_de.get(month_name, 1)
                year = int(month_year_match_de.group(2))
                period_source = 'header' if month_name in month_names_de else 'unrecognized'

            if not year or not month:
                # Try to extract from filename (e.g., TimeStatement_20310701_20310731.pdf)
                filename_match = re.search(r'(\d{4})(\d{2})(\d{2})', os.path.basename(pdf_path))
                if filename_match and 1 <= int(filename_match.group(2)) <= 12:
                    year = int(filename_match.group(1))
                    month = int(filename_match.group(2))
                    period_source = 'filename'

            if not year or not month:
                period_source = 'fallback_now'   # nothing in the document: the batch import rejects this
            if not year:
                year = datetime.now().year
            if not month:
                month = datetime.now().month

            # Pattern for time entries:
            # English: "01 TU  Time Postings : At work  07:30  17:00  9,50 ..."
            # English: "03 TH  Time Postings : Remote Work  08:00  17:15  9,25 ..."
            # German:  "01 DI  Zeitbuchungen : Anwesend  07:30  17:00  9,50 ..."
            # German:  "03 DO  Zeitbuchungen : Remote Work  08:00  17:15  9,25 ..."
            # Also handles split entries

            # Weekday patterns (English + German)
            weekdays = r'(?:MO|TU|WE|TH|FR|SA|SU|DI|MI|DO|SO)'

            # Work type patterns (English + German)
            # English: "Time Postings : At work" / "Time Postings : Remote Work"
            # German: "Zeitbuchungen : anwesend" / "Zeitbuchungen : Remote Work" / "Zeitbuchungen : Telearbeit" / "Zeitbuchungen : Home Office"
            work_type_pattern = r'(?:Time Postings|Zeitbuchungen)\s*:\s*(At work|Remote Work|[Aa]nwesend|Telearbeit|Home Office|Homeoffice|Im Büro|Büro)'

            # First pattern: day + weekday + type + times
            pattern1 = re.compile(
                r'(\d{2})\s+' + weekdays + r'\s+' +
                work_type_pattern + r'\s+' +
                r'(\d{1,2}:\d{2})\s+(\d{1,2}:\d{2})',
                re.IGNORECASE
            )

            # Second pattern: continuation entries (no day, just type + times)
            pattern2 = re.compile(
                work_type_pattern + r'\s+' +
                r'(\d{1,2}:\d{2})\s+(\d{1,2}:\d{2})',
                re.IGNORECASE
            )

            # Helper function to determine if work type is remote
            def is_remote_work(work_type):
                remote_keywords = ['remote work', 'remote', 'telearbeit', 'home office', 'homeoffice']
                office_keywords = ['at work', 'anwesend', 'im büro', 'büro']
                work_type_lower = work_type.lower().strip()
                # Check remote keywords first
                for kw in remote_keywords:
                    if kw in work_type_lower:
                        return True
                # Check office keywords
                for kw in office_keywords:
                    if kw in work_type_lower:
                        return False
                return False  # Default to office if unknown

            lines = full_text.split('\n')
            current_day = None
            credited = {}       # ISO date -> hours the time system credited that day
            day_info = {}       # ISO date -> what the statement says about that day (see statement_check.py)
            messages = []       # [{date, text}] from the "Messages" section
            in_messages = False

            day_start = re.compile(r'^\s*(\d{2})\s+' + weekdays + r'\b', re.IGNORECASE)

            def iso_day(day):
                try:
                    return datetime(year, month, day).date().isoformat()
                except (ValueError, TypeError):
                    return None

            def info_for(day):
                iso = iso_day(day) if day else None
                if iso is None:
                    return None
                return day_info.setdefault(iso, {'date': iso, 'planned': None, 'credited': None, 'hours': None,
                                                 'absences': [], 'incomplete': [], 'unread_lines': 0})

            def add_hours(info, line, after):
                """The Hrs column of a booking line: the first number after its times."""
                if info is None:
                    return
                numbers = _DAY_NUMBER.findall(line[after:])
                if numbers:
                    total = statement_hours_to_seconds(info['hours'] or 0) + statement_hours_to_seconds(_hours(*numbers[0]))
                    info['hours'] = hours_exact(total)          # 2 decimals each, added exactly

            for line in lines:
                if _MESSAGES_HEADER.match(line):
                    in_messages = True
                    continue
                if in_messages and _MESSAGES_END.match(line):
                    in_messages = False
                    continue
                if in_messages:
                    message = parse_message(line)
                    if message:
                        messages.append({'date': message[0], 'text': message[1]})
                    continue

                # Every day line starts a new day, also lines without a booking of their own
                # (flextime compensation, holiday): a following continuation line belongs to THAT day.
                day_line = day_start.match(line)
                if day_line:
                    current_day = int(day_line.group(1))
                    hours = credited_hours(line)
                    if hours is not None:
                        try:
                            credited[datetime(year, month, current_day).date().isoformat()] = hours
                        except ValueError:
                            pass
                    info = info_for(current_day)
                    if info is not None:
                        _, planned, skel = day_line_numbers(line)
                        info['planned'], info['credited'] = planned, skel
                        kind = _DAY_TYPE.match(line[day_line.end():].strip()).group(1).strip()
                        if kind and not _POSTING.match(kind) and kind.lower() not in _NOT_ABSENCE \
                                and kind not in info['absences']:
                            info['absences'].append(kind)
                elif current_day and not _POSTING.search(line):
                    absence = _ABSENCE_CONTINUATION.match(line)
                    info = info_for(current_day) if absence else None
                    if info is not None and absence.group(1).strip() not in info['absences']:
                        info['absences'].append(absence.group(1).strip())

                # Try first pattern (with day number)
                match1 = pattern1.search(line)
                if match1:
                    day = int(match1.group(1))
                    current_day = day
                    work_type = match1.group(2)
                    start_time = match1.group(3)
                    end_time = match1.group(4)
                    is_remote = is_remote_work(work_type)

                    try:
                        date_str = f"{year}-{month:02d}-{day:02d}"
                        # Validate date
                        datetime.strptime(date_str, '%Y-%m-%d')

                        sessions.append({
                            'date': date_str,
                            'start_time': start_time,
                            'end_time': end_time,
                            'is_remote': is_remote,
                            'type': work_type
                        })
                        add_hours(info_for(day), line, match1.end())
                    except ValueError:
                        continue
                    continue

                # Try second pattern (continuation without day)
                match2 = pattern2.search(line)
                # Check for both English and German headers
                if match2 and current_day and ('Time Postings' in line or 'Zeitbuchungen' in line):
                    # Check this isn't a duplicate from pattern1
                    if not pattern1.search(line):
                        work_type = match2.group(1)
                        start_time = match2.group(2)
                        end_time = match2.group(3)
                        is_remote = is_remote_work(work_type)

                        try:
                            date_str = f"{year}-{month:02d}-{current_day:02d}"
                            datetime.strptime(date_str, '%Y-%m-%d')

                            sessions.append({
                                'date': date_str,
                                'start_time': start_time,
                                'end_time': end_time,
                                'is_remote': is_remote,
                                'type': work_type
                            })
                            add_hours(info_for(current_day), line, match2.end())
                        except ValueError:
                            continue
                    continue

                # A booking line that is not a pair of times: only one time (clock-in or clock-out
                # missing), or a format this parser does not know. Both are reported, never dropped silently.
                if _POSTING.search(line):
                    info = info_for(current_day)
                    if info is None:
                        continue
                    end_missing = _INCOMPLETE_END.search(line)
                    start_missing = None if end_missing else _INCOMPLETE_START.search(line)
                    if len(re.findall(_TIME, line)) == 1 and (end_missing or start_missing):
                        found = end_missing or start_missing
                        info['incomplete'].append({
                            'missing': 'end' if end_missing else 'start',
                            'start': found.group(2) if end_missing else None,
                            'end': found.group(2) if start_missing else None,
                            'type': found.group(1).strip(),
                            'is_remote': is_remote_work(found.group(1)),
                        })
                    else:
                        info['unread_lines'] += 1

            # Sort by date and time
            sessions.sort(key=lambda x: (x['date'], x['start_time']))

            print(f"DEBUG: Found {len(sessions)} sessions total")

            # Count remote vs office
            remote_count = sum(1 for s in sessions if s['is_remote'])
            office_count = len(sessions) - remote_count

            flex_balance = parse_flex_balance(full_text)
            if flex_balance:
                flex_balance.update({'year': year, 'month': month})
                key_date = parse_key_date(full_text)
                if key_date:
                    flex_balance['key_date'] = key_date
                if credited:
                    flex_balance['credited'] = credited

            return {
                "success": True,
                "day_info": [day_info[d] for d in sorted(day_info)],
                "messages": messages,
                "key_date": parse_key_date(full_text),
                "message": f"Parsed SAP TimeStatement. Found {len(sessions)} sessions ({remote_count} remote, {office_count} office).",
                "sessions": sessions,
                "flex_balance": flex_balance,
                "structure": {
                    "format": "SAP TimeStatement",
                    "year": year,
                    "month": month,
                    "period_source": period_source,
                    "period_end": period_end,
                    "total_sessions": len(sessions),
                    "remote_sessions": remote_count,
                    "office_sessions": office_count
                }
            }

        except Exception as e:
            print(f"Local PDF parsing error: {e}")
            import traceback
            traceback.print_exc()
            return {
                "success": False,
                "message": f"Error parsing PDF locally: {str(e)}",
                "sessions": []
            }

    def _analyze_with_gemini(self, pdf_path):
        """Analyze PDF using Gemini AI (fallback method)."""
        if not self.model:
            return {
                "success": False,
                "message": "Google API Key not configured.",
                "sessions": []
            }

        try:
            # Upload the file to Gemini
            sample_file = genai.upload_file(path=pdf_path, display_name="Work Log PDF")

            # Prompt for extraction
            prompt = """
            Analyze this PDF and extract work sessions.
            Return a JSON object with a key 'sessions' which is a list of objects.
            Each object should have:
            - 'date': YYYY-MM-DD
            - 'start_time': HH:MM
            - 'end_time': HH:MM
            - 'is_remote': boolean (true if text suggests remote/home office, else false)

            Look for patterns like "HH:MM - HH:MM" or tables with dates and times.
            Look for "Time Postings : Remote Work" or "Time Postings : At work" to determine remote status.
            Ignore breaks if possible, just get start and end of the main shift or segments.
            If there are multiple segments per day, list them separately.
            """

            response = self.model.generate_content([sample_file, prompt])

            # Clean up response text to get JSON
            text = response.text
            # Remove markdown code blocks if present
            if text.startswith("```json"):
                text = text[7:]
            if text.startswith("```"):
                text = text[3:]
            if text.endswith("```"):
                text = text[:-3]
            text = text.strip()

            data = json.loads(text)
            sessions = data.get('sessions', [])

            return {
                "success": True,
                "message": f"Analyzed PDF with Gemini AI. Found {len(sessions)} sessions.",
                "sessions": sessions,
                "structure": {"method": "gemini"}
            }

        except Exception as e:
            print(f"Gemini Error: {e}")
            return {
                "success": False,
                "message": f"Error analyzing PDF with Gemini: {str(e)}",
                "sessions": []
            }
