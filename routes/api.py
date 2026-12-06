from flask import Blueprint, request, jsonify, Response, g
import io
import csv
import json
import hmac
import math
import threading
import os
import secrets
import shutil
import tempfile
from datetime import datetime, timezone
from werkzeug.utils import secure_filename
from services.state_service import StateService
from services import timeexact
from services.calculation import (
    assign_statement_breaks,
    calculate_net_hours, 
    check_time_overlap, 
    is_working_day_valid,
    parse_hhmm,
    get_quartal_for_month
)
from services.pdf_service import PDFService
from services.report_service import ReportService, report_filename
from services import flex_analysis, flex_monitor, flex_service, statement_check
from services.final_report import build_final_report, normalize_history, sort_history
from services.statement_import import (
    annotate_with_state, apply_batch, clean_flex_balance, failed_report, review_batch, review_statement,
    store_statement_checks
)
from services.history_service import (
    build_month_record, month_has_entries, month_prefix, update_quarter_summary
)
from config import Config

api = Blueprint('api', __name__)
state_service = StateService()
pdf_service = PDFService()
report_service = ReportService()

# Every request reads the state file, changes it and writes it back. The development server is
# threaded (double click, two tabs), so two such cycles must never interleave or one change is lost.
_state_lock = threading.RLock()


@api.before_request
def _serialize_state_access():
    if request.endpoint in ('api.analyze_pdf', 'api.analyze_pdf_batch'):   # parsing may take a while
        return
    _state_lock.acquire()
    g._state_lock_held = True


@api.teardown_request
def _release_state_lock(exc=None):
    if g.pop('_state_lock_held', False):
        _state_lock.release()


def _json_body():
    """The JSON body as a dict; anything else (null, list, number, broken JSON, wrong type) counts as empty."""
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _safe_number(value, default=0.0):
    try:
        return _finite_number(value)
    except ValueError:
        return default


def _finite_number(value):
    """float(value) for numbers and numeric strings; ValueError for NaN/Infinity, bool, None, lists, huge ints."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError(f'not a number: {value!r}')
    try:
        number = float(value)
    except OverflowError:
        raise ValueError('number too large')
    if not math.isfinite(number):
        raise ValueError('not finite')
    return number


def de_num(value):
    """A number for German messages: decimal comma ("8,00")."""
    return f'{value:.2f}'.replace('.', ',')


def de_date(iso):
    """An ISO date for German messages ("24.11.2026"); anything else unchanged."""
    try:
        return datetime.strptime(iso, '%Y-%m-%d').strftime('%d.%m.%Y')
    except (TypeError, ValueError):
        return iso


LOCATIONS = ('remote', 'office', 'mixed')


def location_for(remote_hours, total_hours):
    """Where a day was worked, derived from its hours: all remote, none remote, or a mix."""
    if remote_hours <= 0.005:
        return 'office' if total_hours > 0.005 else 'remote'
    if abs(remote_hours - total_hours) <= 0.005:
        return 'remote'
    return 'mixed'


def _remote_hours(data, total):
    """(remote_hours, location, error) for an entry form.

    'location' is remote, office or mixed; only a mixed day reads the 'remote' hours. Without a
    location the older form is used: the 'remote' hours, empty meaning the whole day remote.
    """
    location = data.get('location')
    remote_raw = data.get('remote', '')
    if location not in (None, ''):
        if location not in LOCATIONS:
            return None, None, 'Ungültiger Arbeitsort'
        if location == 'remote':
            return total, 'remote', None
        if location == 'office':
            return 0.0, 'office', None
        if remote_raw in ('', None):
            return None, None, 'Remote-Stunden fehlen (gemischter Tag)'
    try:
        # decimal hours ('4,25') or 'H:MM[:SS]' ('4:15:18'), kept unrounded so no second is lost
        remote = timeexact.parse_hours_input(remote_raw) if remote_raw not in ('', None) else total
        if remote < 0:
            raise ValueError('negative remote hours')
    except ValueError:
        return None, None, 'Ungültige Remote-Stundenangabe'
    if remote > total:
        return None, None, f'Remote-Stunden ({de_num(remote)}h) > Netto ({de_num(total)}h)'
    return remote, location_for(remote, total), None

def _entry_clock(value):
    """A start/end time of the form in its stored form ('08:05:00' -> '08:05'); anything invalid unchanged,
    so the checks below reject it with their usual message."""
    return timeexact.canonical_clock(value) or value


@api.route('/state', methods=['GET'])
def get_state():
    state = state_service.load_state()
    state_service.recalc_monthly_totals(state)
    state_service.save_state(state)
    return jsonify(state)

@api.route('/protokoll', methods=['POST'])
def protokoll():
    data = _json_body()
    state = state_service.load_state()

    datum = data.get('datum', '')
    start = data.get('start', '')
    end = data.get('end', '')

    if not datum or not start or not end:
        return jsonify({'success': False, 'message': 'Fehlende Pflichtfelder'}), 400

    # times with or without seconds, stored as 'HH:MM' when the seconds are 0 (older data stays as it is)
    start, end = _entry_clock(start), _entry_clock(end)
    try:
        pause = timeexact.parse_break_minutes(data.get('pause') if data.get('pause') is not None else 0)
        if pause < 0:
            raise ValueError('negative break')
    except ValueError:
        return jsonify({'success': False, 'message': 'Ungültige Pausenangabe'}), 400

    validation_error = is_working_day_valid(datum, state)
    if validation_error:
        return jsonify({'success': False, 'message': validation_error}), 400

    overlap_error = check_time_overlap(datum, start, end, state)
    if overlap_error:
        return jsonify({'success': False, 'message': overlap_error}), 400

    if start == end:                       # same as the Kotlin apps: no zero-length (or 24 h) entries
        return jsonify({'success': False, 'message': 'Ungültige Zeitangabe!'}), 400

    time_result = calculate_net_hours(start, end, pause)
    total_stunden = time_result['net']

    if total_stunden < 0:
        return jsonify({'success': False, 'message': 'Ungültige Zeitangabe!'}), 400

    remote_stunden, location, remote_error = _remote_hours(data, total_stunden)
    if remote_error:
        return jsonify({'success': False, 'message': remote_error}), 400

    day_list = state['daily_records'].get(datum)
    if not isinstance(day_list, list):
        day_list = [] if day_list is None else ([day_list] if isinstance(day_list, dict) else [])

    entry_id = f"{datum}|{start}|{end}|{int(datetime.now(timezone.utc).timestamp() * 1000)}"
    new_entry = {
        'id': entry_id,
        'datum': datum,
        'startTime': start,
        'endTime': end,
        'pauseMinutes': pause,
        'remoteStundenHeute': remote_stunden,
        'totalStundenHeute': total_stunden,
        'location': location,
        'pauseWarning': time_result['pause_warning'],
        'pauseWarningDe': time_result['pause_warning_de'],
        'pauseWarningEn': time_result['pause_warning_en']
    }
    day_list.append(new_entry)
    state['daily_records'][datum] = day_list
    statement_check.auto_acknowledge(state, datum)      # the missing booking was entered

    state_service.recalc_monthly_totals(state)
    state_service.save_state(state)

    msg_de = f"Protokoll für {de_date(datum)} gespeichert. Netto: {de_num(total_stunden)}h"
    msg_en = f"Log for {datum} saved. Net: {total_stunden:.2f}h"
    warn_text = time_result['pause_warning_en'] if state.get('language', 'de') == 'en' else time_result['pause_warning_de']
    msg = msg_en if state.get('language', 'de') == 'en' else msg_de
    if warn_text:
        msg += f" | {warn_text}"

    return jsonify({'success': True, 'message': msg, 'state': state})

@api.route('/pdf/analyze', methods=['POST'])
def analyze_pdf():
    if 'file' not in request.files:
        return jsonify({'success': False, 'message': 'Keine Datei hochgeladen'}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({'success': False, 'message': 'Keine Datei ausgewählt'}), 400

    if not file.filename.lower().endswith('.pdf'):
        return jsonify({'success': False, 'message': 'Nur PDF-Dateien unterstützt'}), 400

    # Never use the client-supplied name as a path: it may contain "../" or be
    # absolute. Keep a sanitized version of the name (PDFService reads the date
    # range from it as a fallback) and save into a private scratch directory so
    # that concurrent uploads with the same name cannot collide.
    safe_name = secure_filename(file.filename) or 'upload.pdf'
    if not safe_name.lower().endswith('.pdf'):
        safe_name += '.pdf'

    scratch_dir = None
    try:
        # Use tempfile for cross-platform compatibility (Windows/Linux/Mac)
        scratch_dir = tempfile.mkdtemp(prefix='rw_upload_', dir=tempfile.gettempdir())
        temp_path = os.path.join(scratch_dir, safe_name)
        file.save(temp_path)

        result = pdf_service.analyze_pdf(temp_path)
        # statement check: the dialog shows incomplete days before the user takes the statement over
        if isinstance(result, dict):
            result['checks'] = _statement_findings(result)

        return jsonify(result)

    except Exception as e:
        print(f"CRITICAL ERROR in analyze_pdf: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': f'Fehler bei PDF-Analyse: {str(e)}'
        }), 500

    finally:
        if scratch_dir:
            shutil.rmtree(scratch_dir, ignore_errors=True)

_clean_flex_balance = clean_flex_balance


def _statement_month(data):
    """(year, month) of a statement: from its header, else from its first day line or session; or None."""
    structure = data.get('structure') if isinstance(data.get('structure'), dict) else {}
    year, month = data.get('year', structure.get('year')), data.get('month', structure.get('month'))
    if isinstance(year, int) and isinstance(month, int) and not isinstance(year, bool) \
            and not isinstance(month, bool) and 1990 <= year <= 2100 and 1 <= month <= 12:
        return year, month
    for item in (data.get('day_info') or []) + (data.get('sessions') or []):
        day = statement_check._iso(item.get('date')) if isinstance(item, dict) else None
        if day:
            return int(day[:4]), int(day[5:7])
    return None


def _statement_findings(result, settings=None):
    """Findings of an analysed statement, limited to its month."""
    period = _statement_month(result)
    if period is None:
        return []
    key = statement_check.month_key(*period)
    if settings is None:
        try:
            with _state_lock:
                settings = state_service.load_state().get('statement_check_settings')
        except Exception:
            settings = None
    return [f for f in statement_check.check_statement(result, settings) if f['date'][:7] == key]


@api.route('/pdf/import', methods=['POST'])
def import_pdf_sessions():
    data = _json_body()
    state = state_service.load_state()

    sessions = data.get('sessions', [])
    if not isinstance(sessions, list):
        return jsonify({'success': False, 'message': 'Ungültige Sessions'}), 400
    imported_count = 0
    updated_count = 0
    errors = []
    added_ids = set()
    confirmed_count = 0

    # The statement lists the booked time (from-to); its "Istz" column is that time minus the legal
    # break. The break of a day is derived from all of its sessions, then stored as the pause.
    pauses = [0.0] * len(sessions)
    by_day = {}
    for idx, item in enumerate(sessions):
        if isinstance(item, dict) and item.get('date') and item.get('start_time') and item.get('end_time'):
            by_day.setdefault(item.get('date'), []).append(idx)
    for idxs in by_day.values():
        try:
            for idx, pause in zip(idxs, assign_statement_breaks(
                    [(sessions[i].get('start_time'), sessions[i].get('end_time')) for i in idxs])):
                pauses[idx] = pause
        except (ValueError, AttributeError):
            pass   # an invalid time is reported below for that session

    for session_index, session in enumerate(sessions):
        try:
            datum = session.get('date')
            start = session.get('start_time')
            end = session.get('end_time')
            is_remote = session.get('is_remote', True)

            if not datum or not start or not end:
                errors.append(f"Ungültige Session: {session}")
                continue

            # Use allow_historical=True for PDF imports to accept past years/months
            validation_error = is_working_day_valid(datum, state, allow_historical=True)
            if validation_error:
                errors.append(f"{datum}: {validation_error}")
                continue
            try:                                   # the statement books whole minutes: 'HH:MM' only
                parse_hhmm(start), parse_hhmm(end)
            except ValueError:
                errors.append(f"{datum}: Ungültiges Zeitformat")
                continue

            day_list = state['daily_records'].get(datum, [])
            if not isinstance(day_list, list):
                day_list = [] if day_list is None else ([day_list] if isinstance(day_list, dict) else [])

            # The statement is the authority for its bookings:
            # - an earlier import of the same session (day, start, end) is corrected in place;
            # - an earlier import (edited by hand or not) that a session overlaps is replaced, e.g. after
            #   the time system corrected a booking; if several overlap, the earliest is replaced;
            # - an entry made by hand with exactly the same times is taken over (confirmed by the statement).
            # An entry made by hand with other times is never replaced: that stays an error to check.
            # Sessions added by this request are never replaced.
            def overlapping(entry):
                return bool(check_time_overlap(datum, start, end, {'daily_records': {datum: [entry]}}))
            same = next((e for e in day_list if isinstance(e, dict) and e.get('source') == 'pdf_import'
                         and e.get('startTime') == start and e.get('endTime') == end), None)
            if same is None:
                imported = [e for e in day_list if isinstance(e, dict) and e.get('source') == 'pdf_import'
                            and e.get('id') not in added_ids and overlapping(e)]
                same = min(imported, key=lambda e: str(e.get('startTime'))) if imported else None
            confirmed_manual = None
            if same is None:
                confirmed_manual = next((e for e in day_list if isinstance(e, dict) and e.get('source') != 'pdf_import'
                                         and e.get('startTime') == start and e.get('endTime') == end), None)
                same = confirmed_manual
            if same is not None:
                day_list.remove(same)
                state['daily_records'][datum] = day_list

            overlap_error = check_time_overlap(datum, start, end, state)
            if overlap_error:
                if same is not None:
                    day_list.append(same)
                    state['daily_records'][datum] = day_list
                own = [e for e in day_list if isinstance(e, dict) and e.get('source') != 'pdf_import' and overlapping(e)]
                if own:
                    times = ', '.join(f"{e.get('startTime')}-{e.get('endTime')}" for e in own)
                    errors.append(f"{datum}: Eigener Eintrag {times} weicht vom Nachweis {start}-{end} ab – bitte prüfen")
                else:
                    errors.append(f"{datum}: {overlap_error}")
                continue

            pause = pauses[session_index]
            time_result = calculate_net_hours(start, end, pause)
            total_stunden = time_result['net']
            remote_stunden = total_stunden if is_remote else 0

            entry_id = f"{datum}|{start}|{end}|{int(datetime.now(timezone.utc).timestamp() * 1000)}"
            new_entry = {
                'id': entry_id,
                'datum': datum,
                'startTime': start,
                'endTime': end,
                'pauseMinutes': pause,
                'remoteStundenHeute': remote_stunden,
                'totalStundenHeute': total_stunden,
                'location': 'remote' if is_remote else 'office',
                'source': 'pdf_import',
                # The pause is the break the time system deducted; a break warning would be wrong
                # for imported entries (the statement is the authority): none.
                'pauseWarning': None,
                'pauseWarningDe': None,
                'pauseWarningEn': None
            }

            day_list.append(new_entry)
            added_ids.add(entry_id)
            state['daily_records'][datum] = day_list
            if confirmed_manual is not None:
                confirmed_count += 1
            elif same is not None:
                updated_count += 1
            else:
                imported_count += 1

        except Exception as e:
            errors.append(f"Fehler bei Session {session}: {str(e)}")

    # Show the month of the statement that was just loaded, even if all of its sessions
    # were already present (duplicates): the user loaded that statement to look at it.
    for session in sessions:
        try:
            date_obj = datetime.strptime(session.get('date') or '', '%Y-%m-%d')
        except (ValueError, TypeError, AttributeError):
            continue
        month_names = list(Config.MONATS_NUMMERN.keys())
        state['view_month'] = month_names[date_obj.month - 1]
        state['view_year'] = date_obj.year
        break

    flex = _clean_flex_balance(data.get('flex_balance'))
    if flex:
        flex.pop('carried', None)            # a statement starts a fresh balance
        flex.pop('carried_until', None)
        # an older statement never replaces the balance of a newer one (it still gets its point in the trend)
        if flex_monitor.statement_order(flex) >= flex_monitor.statement_order(state.get('gleitzeit_saldo')):
            state['gleitzeit_saldo'] = flex
        flex_service.record_flex(state, flex)

    # statement check of the month (computed again on every import, acknowledgements kept)
    checks = []
    period = _statement_month(data)
    if period and (data.get('day_info') or data.get('messages')):
        checks = store_statement_checks(state, period[0], period[1], data)

    state_service.recalc_monthly_totals(state)
    state_service.save_state(state)

    msg = f"{imported_count} Sessions importiert"
    if updated_count:
        msg += f", {updated_count} bestehende korrigiert"
    if confirmed_count:
        msg += f", {confirmed_count} eigene Einträge bestätigt"
    if errors:
        msg += f" ({len(errors)} Fehler)"

    return jsonify({
        'success': True,
        'message': msg,
        'imported_count': imported_count,
        'updated_count': updated_count,
        'confirmed_count': confirmed_count,
        'errors': errors,
        'checks': checks,
        'state': state
    })

MAX_BATCH_FILES = 36                      # three years of monthly statements
MAX_BATCH_MONTHS = 120
MAX_STATEMENT_BYTES = 10 * 1024 * 1024


@api.route('/pdf/batch/analyze', methods=['POST'])
def analyze_pdf_batch():
    """Analyse and review several statements at once. Nothing is saved; the statements stay on this computer."""
    files = [f for f in request.files.getlist('files') if f.filename]
    if not files:
        return jsonify({'success': False, 'message': 'Keine Datei ausgewählt'}), 400
    if len(files) > MAX_BATCH_FILES:
        return jsonify({'success': False, 'message': f'Höchstens {MAX_BATCH_FILES} Dateien auf einmal'}), 400

    reports = []
    scratch_dir = tempfile.mkdtemp(prefix='rw_batch_', dir=tempfile.gettempdir())
    try:
        for index, file in enumerate(files):
            name = secure_filename(file.filename) or 'upload.pdf'
            if not file.filename.lower().endswith('.pdf'):
                reports.append(failed_report(file.filename, 'not_pdf'))
                continue
            try:
                # one folder per file: the parser reads the period from the file name as a fallback
                folder = os.path.join(scratch_dir, str(index))
                os.makedirs(folder)
                path = os.path.join(folder, name if name.lower().endswith('.pdf') else name + '.pdf')
                file.save(path)
                if os.path.getsize(path) > MAX_STATEMENT_BYTES:
                    reports.append(failed_report(file.filename, 'file_too_large'))
                    continue
                # allow_ai=False: a statement is never sent to an external service by the batch import
                reports.append(review_statement(pdf_service.analyze_pdf(path, allow_ai=False), file.filename))
            except Exception as e:
                print(f"ERROR in analyze_pdf_batch ({file.filename}): {e}")
                reports.append(failed_report(file.filename, 'parse_failed', str(e)[:200]))
    finally:
        shutil.rmtree(scratch_dir, ignore_errors=True)

    review_batch(reports)
    state = state_service.load_state()
    for report in reports:
        annotate_with_state(report, state)
    reports.sort(key=lambda r: (r['key'] is None, r['key'] or '', r['filename']))
    return jsonify({'success': True, 'reports': reports})


@api.route('/pdf/batch/import', methods=['POST'])
def import_pdf_batch():
    """Import the confirmed months. Each month is imported completely or not at all."""
    data = _json_body()
    months = data.get('months')
    if not isinstance(months, list) or not months:
        return jsonify({'success': False, 'message': 'Keine Monate zum Importieren'}), 400
    if len(months) > MAX_BATCH_MONTHS:
        return jsonify({'success': False, 'message': f'Höchstens {MAX_BATCH_MONTHS} Monate auf einmal'}), 400

    state = state_service.load_state()
    results = apply_batch(state, months)
    imported = sum(1 for r in results if r['status'] == 'imported')
    rejected = len(results) - imported
    if imported:
        state_service.recalc_monthly_totals(state)
        if not state_service.save_state(state):
            return jsonify({'success': False, 'message': 'Speichern fehlgeschlagen, nichts wurde übernommen'}), 500

    if state.get('language', 'de') == 'de':
        message = f"{imported} Monate importiert" + (f", {rejected} abgelehnt" if rejected else '')
    else:
        message = f"{imported} months imported" + (f", {rejected} rejected" if rejected else '')
    return jsonify({'success': True, 'message': message, 'imported_count': imported,
                    'rejected_count': rejected, 'results': results, 'state': state})


def _statement_ack(acknowledged):
    data = _json_body()
    state = state_service.load_state()
    if not statement_check.acknowledge(state, data.get('date'), data.get('code'), acknowledged):
        lang = state.get('language', 'de')
        return jsonify({'success': False,
                        'message': 'Prüfpunkt nicht gefunden' if lang == 'de' else 'Check item not found'}), 404
    state_service.recalc_monthly_totals(state)
    state_service.save_state(state)
    return jsonify({'success': True, 'state': state})


@api.route('/statement_check/ack', methods=['POST'])
def statement_check_ack():
    """Mark a finding of the statement check as checked ({date, code}); it stays documented, shown grey."""
    return _statement_ack(_json_body().get('acknowledged', True) is not False)


@api.route('/statement_check/unack', methods=['POST'])
def statement_check_unack():
    """Undo "checked" for a finding ({date, code})."""
    return _statement_ack(False)


@api.route('/delete/<entry_id>', methods=['DELETE'])
def delete_record(entry_id):
    state = state_service.load_state()
    found = False
    for datum, val in list(state.get('daily_records', {}).items()):
        lst = val if isinstance(val, list) else ([val] if isinstance(val, dict) else [])
        for idx, rec in enumerate(list(lst)):
            if isinstance(rec, dict) and rec.get('id') == entry_id:
                del lst[idx]
                found = True
                break
        if found:
            if lst:
                state['daily_records'][datum] = lst
            else:
                del state['daily_records'][datum]
            break

    if not found:
        return jsonify({'success': False, 'message': 'Eintrag nicht gefunden'}), 404

    state_service.recalc_monthly_totals(state)
    state_service.save_state(state)
    return jsonify({'success': True, 'message': 'Eintrag gelöscht', 'state': state})

@api.route('/update/<entry_id>', methods=['PUT'])
def update_record(entry_id):
    data = _json_body()
    state = state_service.load_state()

    datum = data.get('datum', '')
    start = data.get('start', '')
    end = data.get('end', '')

    if not datum or not start or not end:
        return jsonify({'success': False, 'message': 'Fehlende Pflichtfelder'}), 400

    # times with or without seconds, stored as 'HH:MM' when the seconds are 0 (older data stays as it is)
    start, end = _entry_clock(start), _entry_clock(end)
    try:
        pause = timeexact.parse_break_minutes(data.get('pause') if data.get('pause') is not None else 0)
        if pause < 0:
            raise ValueError('negative break')
    except ValueError:
        return jsonify({'success': False, 'message': 'Ungültige Pausenangabe'}), 400

    validation_error = is_working_day_valid(datum, state)
    if validation_error:
        return jsonify({'success': False, 'message': validation_error}), 400

    overlap_error = check_time_overlap(datum, start, end, state, exclude_id=entry_id)
    if overlap_error:
        return jsonify({'success': False, 'message': overlap_error}), 400

    if start == end:                       # same as the Kotlin apps: no zero-length (or 24 h) entries
        return jsonify({'success': False, 'message': 'Ungültige Zeitangabe!'}), 400

    time_result = calculate_net_hours(start, end, pause)
    total_stunden = time_result['net']
    if total_stunden < 0:
        return jsonify({'success': False, 'message': 'Ungültige Zeitangabe!'}), 400

    remote_stunden, location, remote_error = _remote_hours(data, total_stunden)
    if remote_error:
        return jsonify({'success': False, 'message': remote_error}), 400

    found = False
    for d, val in list(state.get('daily_records', {}).items()):
        lst = val if isinstance(val, list) else ([val] if isinstance(val, dict) else [])
        for i, rec in enumerate(list(lst)):
            if isinstance(rec, dict) and rec.get('id') == entry_id:
                found = rec
                del lst[i]
                if lst:
                    state['daily_records'][d] = lst
                else:
                    del state['daily_records'][d]
                break
        if found:
            break

    if not found:
        return jsonify({'success': False, 'message': 'Eintrag nicht gefunden'}), 404

    updated_entry = {
        'id': entry_id,
        'datum': datum,
        'startTime': start,
        'endTime': end,
        'pauseMinutes': pause,
        'remoteStundenHeute': remote_stunden,
        'totalStundenHeute': total_stunden,
        'location': location,
        'pauseWarning': time_result['pause_warning'],
        'pauseWarningDe': time_result['pause_warning_de'],
        'pauseWarningEn': time_result['pause_warning_en']
    }
    # Keep where the entry came from: an edited import stays an import (the list shows it as one
    # and a later statement for that day can still correct it), with the user's times.
    if found.get('source'):
        updated_entry['source'] = found['source']
        updated_entry['edited'] = True

    target_list = state['daily_records'].get(datum, [])
    if not isinstance(target_list, list):
        target_list = [] if target_list is None else ([target_list] if isinstance(target_list, dict) else [])
    target_list.append(updated_entry)
    state['daily_records'][datum] = target_list
    statement_check.auto_acknowledge(state, datum)      # the booking of that day was corrected

    state_service.recalc_monthly_totals(state)
    state_service.save_state(state)

    msg_de = f"Eintrag aktualisiert für {de_date(datum)}. Netto: {de_num(total_stunden)}h"
    msg_en = f"Entry updated for {datum}. Net: {total_stunden:.2f}h"
    warn_text = time_result['pause_warning_en'] if state.get('language', 'de') == 'en' else time_result['pause_warning_de']
    msg = msg_en if state.get('language', 'de') == 'en' else msg_de
    if warn_text:
        msg += f" | {warn_text}"

    return jsonify({'success': True, 'message': msg, 'state': state})

@api.route('/quote', methods=['POST'])
def update_quote():
    data = _json_body()
    try:
        new_quote = _finite_number(data['quote'])
    except (KeyError, ValueError):
        return jsonify({'success': False, 'message': 'Ungültige Quote'}), 400

    if not (Config.MIN_INDIVIDUELLE_QUOTE_PROZENT <= new_quote <= Config.MAX_INDIVIDUELLE_QUOTE_PROZENT):
        return jsonify({'success': False,
                        'message': f'Quote muss zwischen {Config.MIN_INDIVIDUELLE_QUOTE_PROZENT}% und {Config.MAX_INDIVIDUELLE_QUOTE_PROZENT}% liegen'}), 400

    state = state_service.load_state()
    state['individuelle_quote_prozent'] = new_quote
    # recalculate for the VIEWED month (initialisiere_monat would use the system month)
    state_service.recalc_monthly_totals(state)
    state_service.save_state(state)

    return jsonify({'success': True, 'message': f'Quote auf {new_quote}% gesetzt', 'state': state})

@api.route('/sollstunden', methods=['POST'])
def update_sollstunden():
    data = _json_body()
    try:
        new_stunden = _finite_number(data['sollStunden'])
    except (KeyError, ValueError):
        return jsonify({'success': False, 'message': 'Ungültige Stunden'}), 400

    if not (1.0 <= new_stunden <= 10.0):
        return jsonify({'success': False,
                        'message': 'Soll-Stunden müssen zwischen 1.0 und 10.0 liegen'}), 400

    state = state_service.load_state()
    state['soll_stunden_pro_tag'] = new_stunden
    # recalculate for the VIEWED month (initialisiere_monat would use the system month)
    state_service.recalc_monthly_totals(state)
    state_service.save_state(state)

    return jsonify({'success': True, 'message': f'Soll-Stunden auf {new_stunden}h/Tag gesetzt', 'state': state})

@api.route('/darkmode', methods=['POST'])
def toggle_darkmode():
    data = _json_body()
    dark_mode = bool(data.get('darkMode', False))

    state = state_service.load_state()
    state['dark_mode'] = dark_mode
    state_service.save_state(state)

    return jsonify(
        {'success': True, 'message': f'Dark Mode {"aktiviert" if dark_mode else "deaktiviert"}', 'state': state})

@api.route('/language', methods=['POST'])
def set_language():
    data = _json_body()
    lang = data.get('language', 'de')
    if not isinstance(lang, str) or lang not in ('de', 'en'):
        return jsonify({'success': False, 'message': 'Unsupported language'}), 400
    state = state_service.load_state()
    state['language'] = lang
    state_service.save_state(state)
    return jsonify(
        {'success': True, 'message': 'Sprache geändert' if lang == 'de' else 'Language changed', 'state': state})

@api.route('/month/switch', methods=['POST'])
def switch_month():
    state = state_service.load_state()

    closing_month = state.get('view_month', state['aktueller_monat'])
    closing_year = state.get('view_year', state['aktuelles_jahr'])

    month_names = list(Config.MONATS_NUMMERN.keys())
    closing_index = month_names.index(closing_month)

    if closing_index == 11:
        next_month = "Januar"
        next_year = closing_year + 1
    else:
        next_month = month_names[closing_index + 1]
        next_year = closing_year

    completed_month = build_month_record(state, closing_month, closing_year)

    # Close ONLY the viewed month: its entries leave the daily records, entries of every other
    # month stay. A month already in the history is not added twice: it is updated when it still
    # has entries (e.g. a statement was loaded again), otherwise the saved snapshot is kept.
    prefix = month_prefix(closing_month, closing_year)
    has_entries = month_has_entries(state, closing_month, closing_year)
    history = state['monatliche_historie']
    existing = next((i for i, m in enumerate(history)
                     if m.get('monat') == closing_month and m.get('jahr') == closing_year), None)
    history_changed = True
    if existing is None and has_entries:
        history.append(completed_month)
    elif existing is not None and has_entries:
        history[existing] = completed_month
    else:
        history_changed = False   # empty month or already closed without new entries: nothing is added
    state['monatliche_historie'] = normalize_history(history)
    # the month's entries leave: keep what they added to the flextime balance first, so it does not jump
    flex_monitor.fold_month(state, closing_year, closing_index + 1)
    state['daily_records'] = {k: v for k, v in state.get('daily_records', {}).items() if not k.startswith(prefix)}

    state['aktuelles_jahr'] = next_year
    state['current_quartal'] = get_quartal_for_month(next_month, next_year)

    quartal_monate = Config.QUARTALS_PLANUNG.get(completed_month['quartal'], [])
    quartal_msg = None

    if history_changed and (closing_month == quartal_monate[-1] if quartal_monate else False):
        abgeschlossenes_quartal = completed_month['quartal']
        summary = update_quarter_summary(state['monatliche_historie'], abgeschlossenes_quartal)

        if summary:
            # Over when the remote time of the quarter is above the sum of the months' own limits. Both sums are
            # exact (whole seconds); the decision compares them at statement resolution, 2 decimals (like
            # final_report.is_over_quota / rate): up to 17 s above the limit shows the limit and is kept. A quota
            # changed inside the quarter counts with the limit of each month. The adjustment starts from the
            # current quota.
            quartal_historie = summary['months']
            gesamt_ist_remote = sum(timeexact.hours_to_seconds(_safe_number(m.get('ist_remote_stunden_laufend'), 0.0))
                                    for m in quartal_historie)
            gesamt_max_remote = sum(timeexact.hours_to_seconds(_safe_number(m.get('max_remote_stunden'), 0.0))
                                    for m in quartal_historie)
            aktuelle_quote = _safe_number(state.get('individuelle_quote_prozent'), Config.BASIS_QUOTE_PROZENT)

            if timeexact.exceeds(gesamt_ist_remote, gesamt_max_remote):
                neue_quote = max(aktuelle_quote - Config.QUOTEN_ANPASSUNG_PROZENT, Config.MIN_INDIVIDUELLE_QUOTE_PROZENT)
                quartal_msg = f"KRITISCH: Quote überschritten. Neue Quote: {neue_quote:.0f}%"
            else:
                neue_quote = min(aktuelle_quote + Config.QUOTEN_ANPASSUNG_PROZENT, Config.MAX_INDIVIDUELLE_QUOTE_PROZENT)
                quartal_msg = f"EINGEHALTEN: Neue Quote: {neue_quote:.0f}%"

            state['individuelle_quote_prozent'] = neue_quote

    state['aktueller_monat'] = next_month

    state['view_month'] = next_month
    state['view_year'] = next_year

    state_service.recalc_monthly_totals(state)
    state_service.save_state(state)

    msg = f"Monatswechsel zu {next_month} abgeschlossen."
    if not has_entries:
        msg += (f" {closing_month} {closing_year} hat keine Einträge und wurde nicht in die Historie aufgenommen."
                if state.get('language', 'de') == 'de' else
                f" {closing_month} {closing_year} has no entries and was not added to the history.")
    if quartal_msg:
        msg += f" | {quartal_msg}"

    return jsonify({'success': True, 'message': msg, 'quartal_msg': quartal_msg, 'state': state})

@api.route('/view/current_month', methods=['POST'])
def set_view_to_current_month():
    state = state_service.load_state()
    state['view_month'] = state['aktueller_monat']
    state['view_year'] = state['aktuelles_jahr']
    state_service.recalc_monthly_totals(state)
    state_service.save_state(state)

    lang = state.get('language', 'de')
    msg = f"Ansicht auf aktuellen Monat gesetzt: {state['aktueller_monat']} {state['aktuelles_jahr']}" if lang == 'de' else f"View set to current month: {state['aktueller_monat']} {state['aktuelles_jahr']}"

    return jsonify({'success': True, 'message': msg, 'state': state})

@api.route('/view/month', methods=['POST'])
def set_view_month():
    """Show any month (entries and totals of that month); the system month stays untouched."""
    data = _json_body()
    month, year = data.get('month'), data.get('year')
    if not isinstance(month, str) or month not in Config.MONATS_NUMMERN or isinstance(year, bool) or not isinstance(year, int) or not 1990 <= year <= 2100:
        return jsonify({'success': False, 'message': 'Ungültiger Monat oder ungültiges Jahr'}), 400
    state = state_service.load_state()
    state['view_month'] = month
    state['view_year'] = year
    state_service.recalc_monthly_totals(state)
    state_service.save_state(state)
    return jsonify({'success': True, 'message': f'Ansicht: {month} {year}', 'state': state})

@api.route('/report/final', methods=['GET'])
def final_report():
    """Quarterly final report over the closed months (see services/final_report.py)."""
    state = state_service.load_state()
    entries = flex_service.series(state)
    report = build_final_report(state.get('monatliche_historie', []), entries)
    latest = next((e for e in reversed(entries) if 'gesamt' in e), None)
    latest_analysis = flex_analysis.analyze_month(state, latest['jahr'], latest['monat']) if latest else None
    report['flex']['advice'] = flex_analysis.advice(state, entries=entries, analysis=latest_analysis)
    report['flex']['limits'] = dict(flex_service.limits(), target=flex_analysis.TARGET_BUFFER)
    return jsonify({'success': True, 'report': report})


@api.route('/flex/month/<int:year>/<int:month>', methods=['GET'])
def flex_month_analysis(year, month):
    """Detailed analysis of one month: days, weeks, signs of overtime, statement numbers (services/flex_analysis.py)."""
    if not (1 <= month <= 12 and 1900 <= year <= 2200):
        return jsonify({'success': False, 'message': 'Ungültiger Monat'}), 400
    state = state_service.load_state()
    return jsonify({'success': True, 'analysis': flex_analysis.analyze_month(state, year, month)})

@api.route('/flex/free_day', methods=['POST'])
def flex_free_day():
    """Mark a working day as flextime day or leave for the plan ({datum, kind: flex_day|leave|null})."""
    data = _json_body()
    datum, kind = data.get('datum'), data.get('kind')
    day = flex_monitor._iso(datum)
    if day is None:
        return jsonify({'success': False, 'message': 'Ungültiges Datum'}), 400
    if kind not in flex_monitor.FREE_KINDS + (None, ''):
        return jsonify({'success': False, 'message': 'Ungültige Art (flex_day, leave)'}), 400
    state = state_service.load_state()
    per_day = _safe_number(state.get('soll_stunden_pro_tag'), 8.0) or 8.0
    if kind and flex_analysis.target_hours(day, per_day) <= 0:
        return jsonify({'success': False, 'message': 'Kein Arbeitstag'}), 400
    free = {d.isoformat(): k for d, k in flex_monitor.free_days(state).items()}
    if kind:
        free[day.isoformat()] = kind
    else:
        free.pop(day.isoformat(), None)
    state['flex_free_days'] = dict(sorted(free.items()))
    state_service.recalc_monthly_totals(state)
    state_service.save_state(state)
    return jsonify({'success': True, 'state': state})


@api.route('/export/daily_csv', methods=['GET'])
def export_daily_csv():
    state = state_service.load_state()
    
    # Helper to collect records
    dr = state.get('daily_records', {}) or {}
    flat = []
    if isinstance(dr, dict):
        for date_key, val in dr.items():
            if isinstance(val, list):
                flat.extend(r for r in val if isinstance(r, dict))
            elif isinstance(val, dict):
                flat.append(val)
    flat.sort(key=lambda r: (str(r.get('datum', '')), str(r.get('startTime', ''))))
    
    # Filter for current view month
    view_month = state.get('view_month', state.get('aktueller_monat'))
    view_year = state.get('view_year', state.get('aktuelles_jahr'))
    view_month_num = Config.MONATS_NUMMERN.get(view_month, 1)
    
    records = []
    for r in flat:
        try:
            d = datetime.strptime(r.get('datum'), '%Y-%m-%d')
            if d.year == view_year and d.month == view_month_num:
                records.append(r)
        except:
            pass

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        ['datum', 'startTime', 'endTime', 'pauseMinutes', 'remoteStundenHeute', 'totalStundenHeute', 'pauseWarning'])
    for r in records:
        writer.writerow([
            r.get('datum', ''), r.get('startTime', ''), r.get('endTime', ''), r.get('pauseMinutes', 0),
            # hours rounded to 2 decimals for the reader, decided on the exact seconds (services/timeexact.py)
            timeexact.hours(timeexact.entry_remote_seconds(r, allow_str=True)),
            timeexact.hours(timeexact.entry_net_seconds(r, allow_str=True)),
            '' if r.get('source') == 'pdf_import' else r.get('pauseWarning', '')
        ])
    csv_bytes = output.getvalue().encode('utf-8-sig')
    filename = f"daily_records_{view_month}_{view_year}.csv"
    return Response(csv_bytes, mimetype='text/csv', headers={'Content-Disposition': f'attachment; filename={filename}'})

@api.route('/report/monthly_pdf', methods=['GET'])
def monthly_pdf():
    year = request.args.get('year', type=int)
    month = request.args.get('month')

    state = state_service.load_state()
    target_month = month or state['current_month_data']['monat']
    target_year = year or state['current_month_data']['jahr']

    month_data = None
    is_current = (target_month == state['current_month_data']['monat'] and target_year == state['current_month_data']['jahr'])
    
    day_records = []
    if is_current:
        state_service.recalc_monthly_totals(state)
        month_data = state['current_month_data']
        
        # Collect records
        dr = state.get('daily_records', {}) or {}
        flat = []
        if isinstance(dr, dict):
            for date_key, val in dr.items():
                if isinstance(val, list):
                    flat.extend(r for r in val if isinstance(r, dict))
                elif isinstance(val, dict):
                    flat.append(val)
        flat.sort(key=lambda r: (str(r.get('datum', '')), str(r.get('startTime', ''))))
        
        # Filter
        view_month_num = Config.MONATS_NUMMERN.get(target_month, 1)
        for r in flat:
            try:
                d = datetime.strptime(r.get('datum'), '%Y-%m-%d')
                complete = all(k in r for k in ('startTime', 'endTime', 'pauseMinutes')) and all(
                    isinstance(r.get(k), (int, float)) for k in ('remoteStundenHeute', 'totalStundenHeute'))
                if complete and d.year == target_year and d.month == view_month_num:
                    day_records.append(r)
            except:
                pass
    else:
        for m in state.get('monatliche_historie', []):
            if isinstance(m, dict) and m.get('monat') == target_month and m.get('jahr') == target_year:
                month_data = m
                break

    if not month_data:
        return jsonify({'success': False, 'message': 'Monat/Jahr nicht gefunden'}), 404

    try:
        language = state.get('language', 'de')
        open_items = statement_check.open_findings(
            state, statement_check.month_key(target_year, Config.MONATS_NUMMERN.get(target_month, 1)))
        pdf = report_service.generate_monthly_pdf(month_data, day_records, language, open_items=open_items)
        filename = report_filename(target_month, target_year, language)
        return Response(pdf, mimetype='application/pdf', headers={'Content-Disposition': f'attachment; filename={filename}'})
    except Exception as e:
        return jsonify({'success': False, 'message': f'PDF generation failed: {str(e)}'}), 500

@api.route('/backup', methods=['GET'])
def backup_state():
    state = state_service.load_state()
    data = json.dumps(state, ensure_ascii=False, indent=2).encode('utf-8')
    return Response(data, mimetype='application/json',
                    headers={'Content-Disposition': 'attachment; filename=tracker_state_backup.json'})

def _restore_problem(st):
    """Why this backup cannot be used (the fields the rest of the app relies on), or None."""
    def is_int(v):
        return isinstance(v, int) and not isinstance(v, bool)

    def is_num(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)

    if not isinstance(st['daily_records'], dict):
        return 'daily_records'
    if not isinstance(st['current_month_data'], dict):
        return 'current_month_data'
    if not is_num(st['individuelle_quote_prozent']) or not (
            Config.MIN_INDIVIDUELLE_QUOTE_PROZENT <= st['individuelle_quote_prozent']
            <= Config.MAX_INDIVIDUELLE_QUOTE_PROZENT):
        return 'individuelle_quote_prozent'
    if not is_num(st['soll_stunden_pro_tag']) or not 1.0 <= st['soll_stunden_pro_tag'] <= 10.0:
        return 'soll_stunden_pro_tag'
    if not is_int(st['aktuelles_jahr']) or not 1990 <= st['aktuelles_jahr'] <= 2100:
        return 'aktuelles_jahr'
    if not isinstance(st['aktueller_monat'], str) or st['aktueller_monat'] not in Config.MONATS_NUMMERN:
        return 'aktueller_monat'
    if 'view_month' in st and (not isinstance(st['view_month'], str) or st['view_month'] not in Config.MONATS_NUMMERN):
        return 'view_month'
    if 'view_year' in st and (not is_int(st['view_year']) or not 1990 <= st['view_year'] <= 2100):
        return 'view_year'
    hist = st.get('monatliche_historie')
    if hist is not None and (not isinstance(hist, list) or not all(isinstance(m, dict) for m in hist)):
        return 'monatliche_historie'
    return None


@api.route('/restore', methods=['POST'])
def restore_state():
    if 'file' in request.files:
        file = request.files['file']
        content = file.read()
    else:
        content = request.get_data()
    try:
        new_state = json.loads(content)
    except Exception:       # broken JSON, invalid UTF-8, nesting too deep, ...
        return jsonify({'success': False, 'message': 'Ungültige JSON-Datei'}), 400

    required_keys = {'individuelle_quote_prozent', 'soll_stunden_pro_tag', 'aktuelles_jahr', 'aktueller_monat',
                     'daily_records', 'current_month_data'}
    if not isinstance(new_state, dict) or not required_keys.issubset(new_state.keys()):
        return jsonify({'success': False, 'message': 'JSON enthält nicht alle erforderlichen Felder'}), 400

    problem = _restore_problem(new_state)
    if problem:
        return jsonify({'success': False, 'message': f'Ungültige Sicherung: {problem}'}), 400

    # an older backup may predate these fields
    if not isinstance(new_state.get('monatliche_historie'), list):
        new_state['monatliche_historie'] = []
    new_state['monatliche_historie'] = normalize_history(new_state['monatliche_historie'])  # sorted, no duplicates
    if 'gleitzeit_saldo' in new_state:
        flex = _clean_flex_balance(new_state['gleitzeit_saldo'])
        if flex:
            new_state['gleitzeit_saldo'] = flex
        else:
            del new_state['gleitzeit_saldo']
    new_state['gleitzeit_verlauf'] = flex_service.normalize_series(new_state.get('gleitzeit_verlauf'))  # older backups: empty
    if 'statement_checks' in new_state:
        new_state['statement_checks'] = statement_check.normalize_checks(new_state['statement_checks'])
    try:
        state_service.recalc_monthly_totals(new_state)  # a backup may carry stale totals
    except Exception:
        pass

    if state_service.save_state(new_state):
        return jsonify({'success': True, 'message': 'Wiederherstellung erfolgreich', 'state': new_state})
    else:
        return jsonify({'success': False, 'message': 'Speichern fehlgeschlagen'}), 500

@api.route('/delete_all_entries', methods=['POST'])
def delete_all_entries():
    state = state_service.load_state()
    state['daily_records'] = {}
    state['statement_checks'] = {}              # the findings belong to the imported statements
    # without its entries the flextime monitor has nothing to stand on: start again from the next statement
    # (the month-end balances of earlier statements stay in the flextime trend)
    flex_monitor.reset(state)
    state_service.recalc_monthly_totals(state)
    state_service.save_state(state)

    lang = state.get('language', 'de')
    msg = 'Alle Einträge wurden gelöscht' if lang == 'de' else 'All entries have been deleted'

    return jsonify({'success': True, 'message': msg, 'state': state})

@api.route('/delete_month/<string:month_name>/<int:year>', methods=['DELETE'])
def delete_month_from_history(month_name: str, year: int):
    state = state_service.load_state()
    lang = state.get('language', 'de')

    historie = state.get('monatliche_historie', [])
    original_length = len(historie)

    state['monatliche_historie'] = [
        m for m in historie
        if not (m.get('jahr') == year and m.get('monat') == month_name)
    ]

    if len(state['monatliche_historie']) < original_length:
        flex_service.remove_month(state, year, month_name)      # its point leaves the flextime chart as well
        state_service.save_state(state)
        msg = f'Monat {month_name} {year} wurde gelöscht' if lang == 'de' else f'Month {month_name} {year} has been deleted'
        return jsonify({'success': True, 'message': msg, 'state': state})
    else:
        msg = 'Monat nicht gefunden' if lang == 'de' else 'Month not found'
        return jsonify({'success': False, 'message': msg}), 404

@api.route('/clear_all_history', methods=['POST'])
def clear_all_history():
    """Clear all monthly history and reset to current month."""
    state = state_service.load_state()
    lang = state.get('language', 'de')

    # Count before clearing
    history_count = len(state.get('monatliche_historie', []))

    # Clear history (and the flextime series that belongs to it)
    state['monatliche_historie'] = []
    state['gleitzeit_verlauf'] = []
    flex_monitor.reset(state)               # balance, free days, note (the balance would bring a chart point back)

    # Clear daily records and the statement checks
    state['daily_records'] = {}
    state['statement_checks'] = {}

    # Reset to current system month
    now = datetime.now()
    month_names = list(Config.MONATS_NUMMERN.keys())
    current_month = month_names[now.month - 1]
    current_year = now.year

    state['aktueller_monat'] = current_month
    state['aktuelles_jahr'] = current_year
    state['view_month'] = current_month
    state['view_year'] = current_year
    state['current_quartal'] = get_quartal_for_month(current_month, current_year)

    # Reset quote to default
    state['individuelle_quote_prozent'] = Config.MIN_INDIVIDUELLE_QUOTE_PROZENT

    # Recalculate
    state_service.recalc_monthly_totals(state)
    state_service.save_state(state)

    if lang == 'de':
        msg = f'Komplette Historie gelöscht ({history_count} Monate). Zurückgesetzt auf {current_month} {current_year}.'
    else:
        msg = f'Complete history cleared ({history_count} months). Reset to {current_month} {current_year}.'

    return jsonify({'success': True, 'message': msg, 'state': state})


# Stopping the program must not be possible for other computers, for other web
# pages open in the browser (a cross-site POST needs no body), or via DNS
# rebinding. The app's own page receives this per-run token in a <meta> tag and
# sends it in a custom header, which other sites cannot do without a CORS
# preflight that this server never grants.
SHUTDOWN_TOKEN = secrets.token_urlsafe(32)
_LOOPBACK_ADDRESSES = {'127.0.0.1', '::1', '::ffff:127.0.0.1'}
_LOCAL_HOST_NAMES = {'localhost', '127.0.0.1', '[::1]'}


def _shutdown_refusal():
    """Return the reason this request may not stop the server, or None."""
    if request.remote_addr not in _LOOPBACK_ADDRESSES:
        return 'client is not on this computer'

    host = request.host.lower()
    host_name = host[:host.index(']') + 1] if host.startswith('[') else host.split(':')[0]
    if host_name not in _LOCAL_HOST_NAMES:
        return f"unexpected Host header '{request.host}'"

    origin = request.headers.get('Origin')
    if origin is not None and origin != request.host_url.rstrip('/'):
        return f"cross-origin request from '{origin}'"

    fetch_site = request.headers.get('Sec-Fetch-Site')
    if fetch_site and fetch_site.lower() not in ('same-origin', 'none'):
        return f"Sec-Fetch-Site '{fetch_site}'"

    supplied = request.headers.get('X-RW-Token', '')
    if not hmac.compare_digest(supplied.encode('utf-8'), SHUTDOWN_TOKEN.encode('utf-8')):
        return 'missing or wrong token'
    return None


@api.route('/shutdown', methods=['POST'])
def shutdown_server():
    """Shutdown the Flask server gracefully (local, same-site, token required)."""
    refusal = _shutdown_refusal()
    if refusal:
        print(f"WARNING: /api/shutdown refused: {refusal}")
        return jsonify({'success': False, 'message': 'Shutdown nicht erlaubt'}), 403

    state = state_service.load_state()
    state_service.save_state(state)

    import threading
    def _shutdown():
        import time
        time.sleep(1)
        os._exit(0)
    threading.Thread(target=_shutdown, daemon=True).start()
    return jsonify({'success': True, 'message': 'Server wird heruntergefahren...'})
