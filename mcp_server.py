#!/usr/bin/env python3
"""MCP server for the Remote Work Quote Tracker (desktop app).

Gives AI agents one tool per route of the app's HTTP API: all 28 routes of `routes/api.py`
(`TOOL_ROUTES` below lists which tool calls which route). The tools only call the HTTP API of a
running app; they never read or write the state file themselves.

Setup (separate venv, the app itself does not need these packages):

    python3 -m venv ~/.venvs/rw-mcp
    ~/.venvs/rw-mcp/bin/pip install -r requirements-mcp.txt
    claude mcp add remote-work-tracker -e TRACKER_API_URL=http://127.0.0.1:5000 \\
        -- ~/.venvs/rw-mcp/bin/python /path/to/mcp_server.py

Works with the MCP Python SDK 1.x (`mcp.server.fastmcp.FastMCP`) and 2.x
(`mcp.server.mcpserver.MCPServer`).

Environment
  TRACKER_API_URL      address of the app without /api        (default http://127.0.0.1:5000)
  TRACKER_TIMEOUT      seconds per call                        (default 30)
  TRACKER_PDF_TIMEOUT  seconds for PDF analysis/import calls   (default 180)
  TRACKER_OUTPUT_DIR   folder for PDF reports, backups, CSV    (default <temp>/remote-work-tracker-mcp)

The data is the user's personal working-time data. Destructive tools say so in their description
(and carry the MCP destructiveHint): ask the user first and call download_backup before.
"""

import inspect
import json
import os
import re
import tempfile
import textwrap
from datetime import datetime
from typing import Any, Literal
from urllib.parse import quote, unquote

import httpx

try:  # MCP Python SDK 2.x
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # MCP Python SDK 1.x
    from mcp.server.fastmcp import FastMCP as _Server
from mcp.types import ToolAnnotations

DEFAULT_BASE_URL = "http://127.0.0.1:5000"
DEFAULT_TIMEOUT = 30.0
DEFAULT_PDF_TIMEOUT = 180.0
OUTPUT_DIR_NAME = "remote-work-tracker-mcp"

DESTRUCTIVE = ("DESTRUCTIVE: ask the user first and call download_backup before; "
               "the only undo is restore_backup with that backup. ")

INSTRUCTIONS = (
    "Tools for the Remote Work Quote Tracker, a local single-user app with the user's real working-time "
    "data. Read with get_state (use `fields` to keep the answer small). Before any change call "
    "download_backup. Tools marked DESTRUCTIVE need the user's explicit consent. Month names are "
    "German (Januar ... Dezember). Do not copy the data into external services."
)

mcp = _Server("remote-work-tracker", instructions=INSTRUCTIONS)

# tool name -> (HTTP method, Flask rule). tests/test_mcp_server.py compares this with the app's url_map,
# so a new route without a tool fails the test suite.
TOOL_ROUTES = {
    "get_state": ("GET", "/api/state"),
    "log_work": ("POST", "/api/protokoll"),
    "analyze_pdf": ("POST", "/api/pdf/analyze"),
    "import_pdf_sessions": ("POST", "/api/pdf/import"),
    "analyze_pdf_batch": ("POST", "/api/pdf/batch/analyze"),
    "import_pdf_batch": ("POST", "/api/pdf/batch/import"),
    "ack_statement_check": ("POST", "/api/statement_check/ack"),
    "unack_statement_check": ("POST", "/api/statement_check/unack"),
    "delete_entry": ("DELETE", "/api/delete/<entry_id>"),
    "update_entry": ("PUT", "/api/update/<entry_id>"),
    "set_quota": ("POST", "/api/quote"),
    "set_target_hours": ("POST", "/api/sollstunden"),
    "toggle_dark_mode": ("POST", "/api/darkmode"),
    "set_language": ("POST", "/api/language"),
    "close_month": ("POST", "/api/month/switch"),
    "view_current_month": ("POST", "/api/view/current_month"),
    "view_month": ("POST", "/api/view/month"),
    "get_final_report": ("GET", "/api/report/final"),
    "get_flex_month": ("GET", "/api/flex/month/<int:year>/<int:month>"),
    "set_free_day": ("POST", "/api/flex/free_day"),
    "export_csv": ("GET", "/api/export/daily_csv"),
    "generate_report": ("GET", "/api/report/monthly_pdf"),
    "download_backup": ("GET", "/api/backup"),
    "restore_backup": ("POST", "/api/restore"),
    "delete_all_entries": ("POST", "/api/delete_all_entries"),
    "delete_month": ("DELETE", "/api/delete_month/<string:month_name>/<int:year>"),
    "clear_all_history": ("POST", "/api/clear_all_history"),
    "shutdown_server": ("POST", "/api/shutdown"),
}


def _hints(read_only=False, destructive=False, idempotent=False):
    # camelCase keys work with the ToolAnnotations model of SDK 1.x and 2.x
    return ToolAnnotations.model_validate({"readOnlyHint": read_only, "destructiveHint": destructive,
                                           "idempotentHint": idempotent, "openWorldHint": False})


READ = _hints(read_only=True, idempotent=True)
CHANGE = _hints()
SETTING = _hints(idempotent=True)
DESTROY = _hints(destructive=True)


# --- configuration (read on every call, so a test or a restarted client sees the current values) ---

def base_url() -> str:
    url = (os.environ.get("TRACKER_API_URL") or DEFAULT_BASE_URL).strip().rstrip("/")
    return url[:-4] if url.endswith("/api") else url


def _seconds(name, default):
    try:
        value = float(os.environ.get(name, ""))
        return value if value > 0 else default
    except ValueError:
        return default


def timeout(pdf=False) -> float:
    return _seconds("TRACKER_PDF_TIMEOUT", DEFAULT_PDF_TIMEOUT) if pdf else _seconds("TRACKER_TIMEOUT", DEFAULT_TIMEOUT)


def output_dir() -> str:
    folder = (os.environ.get("TRACKER_OUTPUT_DIR") or "").strip() or os.path.join(tempfile.gettempdir(), OUTPUT_DIR_NAME)
    folder = os.path.abspath(os.path.expanduser(folder))
    os.makedirs(folder, mode=0o700, exist_ok=True)
    return folder


def _save(name: str, content: bytes) -> str:
    path = os.path.join(output_dir(), name)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)   # personal data: owner only
    with os.fdopen(fd, "wb") as fh:
        fh.write(content)
    return path


def _safe_name(name: str, fallback: str) -> str:
    name = os.path.basename((name or "").replace("\\", "/"))
    name = re.sub(r"[^\w.\- ]", "_", name).strip(" .")
    return name or fallback


def _filename(resp: httpx.Response, fallback: str) -> str:
    """File name from Content-Disposition (RFC 5987 filename* first), reduced to a plain name."""
    header = resp.headers.get("content-disposition", "")
    extended = re.search(r"filename\*\s*=\s*([\w-]+)''([^;]+)", header, re.IGNORECASE)
    if extended:
        name = unquote(extended.group(2).strip(), encoding=extended.group(1) or "utf-8", errors="replace")
    else:
        plain = re.search(r'filename\s*=\s*("([^"]*)"|[^;]+)', header, re.IGNORECASE)
        name = (plain.group(2) if plain and plain.group(2) is not None else plain.group(1) if plain else "").strip()
    return _safe_name(name, fallback)


def _stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def _dump(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)


def _error(message: str, **extra) -> str:
    return _dump(dict({"success": False, "error": message}, **extra))


# --- HTTP ---

async def _send(method: str, path: str, pdf=False, **kwargs) -> httpx.Response | str:
    """The response, or an error text (JSON) when the app cannot be reached."""
    url = base_url()
    try:
        async with httpx.AsyncClient(base_url=url, timeout=timeout(pdf)) as client:
            return await client.request(method, path, **kwargs)
    except httpx.ConnectError:
        return _error(f"The app is not reachable at {url}",
                      fix="Start it (RW_NO_BROWSER=1 python app.py) or set TRACKER_API_URL.")
    except httpx.TimeoutException:
        name = "TRACKER_PDF_TIMEOUT" if pdf else "TRACKER_TIMEOUT"
        return _error(f"No answer within {timeout(pdf):g} s", fix=f"Raise {name}.")
    except httpx.HTTPError as e:
        return _error(f"HTTP error: {e}")


def _body(resp: httpx.Response) -> Any:
    """The JSON body, or for Flask's HTML error pages (unknown path, wrong method) a short JSON error."""
    if "application/json" in resp.headers.get("content-type", ""):
        try:
            data = resp.json()
        except ValueError:
            data = {"success": False, "error": resp.text[:500]}
    else:
        data = {"success": False, "error": f"HTTP {resp.status_code}", "body": resp.text[:500]}
    if resp.status_code >= 400 and isinstance(data, dict):
        data.setdefault("http_status", resp.status_code)
    return data


async def _request(method: str, path: str, pdf=False, **kwargs) -> str:
    resp = await _send(method, path, pdf=pdf, **kwargs)
    if isinstance(resp, str):
        return resp
    return _dump(_body(resp))


async def _download(path: str, fallback: str, params=None) -> str:
    """GET a file, save it in the output folder and return its path."""
    resp = await _send("GET", path, pdf=True, params=params)
    if isinstance(resp, str):
        return resp
    if resp.status_code >= 400 or "application/json" in resp.headers.get("content-type", ""):
        return _dump(_body(resp))
    out = _save(_filename(resp, fallback), resp.content)
    return _dump({"success": True, "file": out, "bytes": len(resp.content),
                  "content_type": resp.headers.get("content-type", "")})


def _seg(value: Any) -> str:
    return quote(str(value), safe="")


def _entry_body(datum, start, end, pause, location, remote):
    body = {"datum": datum, "start": start, "end": end}
    if pause is not None:
        body["pause"] = pause
    if location is not None:
        body["location"] = location
    if remote is not None:
        body["remote"] = remote
    return body


ENTRY_ARGS = """
datum: date YYYY-MM-DD (strict). Earlier months are allowed; future months, weekends and
    Bavarian public holidays are rejected.
start: HH:MM or HH:MM:SS, two digits each (08:00, 16:45:40). End before start = across midnight.
end: HH:MM or HH:MM:SS.
pause: break. Minutes as number or text (30, "45,5"), or "MMM:SS" (minutes:seconds, "30:20",
    "90:00"), or "H:MM:SS" ("1:00:30"). Careful: "0:30" is 30 SECONDS; 30 minutes are 30, "30"
    or "30:00". Default 0.
location: "remote", "office" or "mixed". Without it the older rule applies: no `remote` = whole
    day remote, otherwise the given remote hours.
remote: remote hours, decimal (4.25, "4,25") or "H:MM" / "H:MM:SS" ("4:15:18"). Required for
    location "mixed", ignored for "remote"/"office". At most the net time.
"""


def tool(annotations, args_doc=""):
    """Register a tool; destructive tools get the DESTRUCTIVE prefix, `args_doc` is added to the Args."""
    def register(fn):
        doc = inspect.cleandoc(fn.__doc__ or "")
        if args_doc:
            if "Args:" not in doc:
                doc += "\n\nArgs:"
            doc += "\n" + textwrap.indent(args_doc.strip("\n"), "    ")
        if annotations is DESTROY:
            doc = DESTRUCTIVE + doc
        fn.__doc__ = doc
        return mcp.tool(annotations=annotations, description=doc)(fn)
    return register


# --- state and months ---

@tool(READ)
async def get_state(fields: list[str] | None = None) -> str:
    """Read the tracker state of the viewed month: totals, quota, entries (daily_records), history,
    flextime balance and monitor (flex_monitor: balance today, "leave by" plan), open statement check
    items and the dashboard. The whole state is 20-60 KB.

    Args:
        fields: optional top-level keys to return only those, e.g. ["dashboard", "flex_monitor"],
            ["daily_records"], ["current_month_data", "statement_checks"].
    """
    if not fields:
        return await _request("GET", "/api/state")
    resp = await _send("GET", "/api/state")
    if isinstance(resp, str):
        return resp
    data = _body(resp)
    if not isinstance(data, dict) or resp.status_code >= 400:
        return _dump(data)
    return _dump({key: data.get(key) for key in fields})


@tool(SETTING)
async def view_month(month: str, year: int) -> str:
    """Show any month (its entries and totals become the viewed month). Changes only the view.

    Args:
        month: German month name (Januar, Februar, März, April, Mai, Juni, Juli, August, September,
            Oktober, November, Dezember)
        year: year as integer (1990-2100)
    """
    return await _request("POST", "/api/view/month", json={"month": month, "year": year})


@tool(SETTING)
async def view_current_month() -> str:
    """Set the view back to the current system month. Changes only the view."""
    return await _request("POST", "/api/view/current_month")


@tool(DESTROY)
async def close_month() -> str:
    """Close the VIEWED month (not necessarily the current one; check view_month/view_year in get_state
    first): archive it into the history, remove all of its entries, move the view to the next month.
    At a quarter end with all three months in the history the quota is adjusted (+/-10, 40-60 %)."""
    return await _request("POST", "/api/month/switch")



@tool(DESTROY)
async def delete_month(month_name: str, year: int) -> str:
    """Delete one month from the history archive and its point of the flextime trend. Entries stay.

    Args:
        month_name: German month name, e.g. 'Oktober'
        year: year, e.g. 2026
    """
    return await _request("DELETE", f"/api/delete_month/{_seg(month_name)}/{int(year)}")


# --- entries ---

@tool(CHANGE, ENTRY_ARGS)
async def log_work(datum: str, start: str, end: str, pause: float | str | None = None,
                   location: Literal["remote", "office", "mixed"] | None = None,
                   remote: float | str | None = None) -> str:
    """Add a working-time entry (POST /api/protokoll), exactly like the app's form. Checks dates,
    public holidays, weekends, overlaps; a too short statutory break only gives a warning. The answer
    contains the new state; the new entry's `id` is in state.daily_records[datum].
    """
    return await _request("POST", "/api/protokoll", json=_entry_body(datum, start, end, pause, location, remote))



@tool(CHANGE, ENTRY_ARGS)
async def update_entry(entry_id: str, datum: str, start: str, end: str, pause: float | str | None = None,
                       location: Literal["remote", "office", "mixed"] | None = None,
                       remote: float | str | None = None) -> str:
    """Replace an existing entry (all fields, same rules as log_work). Read the old values first if the
    user may want them back.

    Args:
        entry_id: the entry's `id` from state.daily_records (opaque, contains | and :)
    """
    return await _request("PUT", f"/api/update/{_seg(entry_id)}",
                          json=_entry_body(datum, start, end, pause, location, remote))


@tool(CHANGE)
async def delete_entry(entry_id: str) -> str:
    """Delete one entry. No undo other than log_work with the old values or a backup.

    Args:
        entry_id: the entry's `id` from state.daily_records
    """
    return await _request("DELETE", f"/api/delete/{_seg(entry_id)}")


@tool(DESTROY)
async def delete_all_entries() -> str:
    """Delete the entries of ALL months (daily_records), ALL statement check items and the flextime
    balance with the planned free days. History, flextime trend and settings stay."""
    return await _request("POST", "/api/delete_all_entries")



# --- time statement (PDF) ---

def _read_pdf(path: str):
    path = os.path.abspath(os.path.expanduser(path))
    if not os.path.isfile(path):
        return None, _error(f"File not found: {path}")
    if not path.lower().endswith(".pdf"):
        return None, _error(f"Not a .pdf file: {path}")
    with open(path, "rb") as fh:
        return (os.path.basename(path), fh.read(), "application/pdf"), None


@tool(READ)
async def analyze_pdf(pdf_path: str) -> str:
    """Read one monthly time statement (PDF of the time recording system). Saves nothing. Check
    `success` (an unreadable PDF still answers HTTP 200 with success false) and `checks`, then pass the
    whole answer to import_pdf_sessions(analysis=...). Note: if the app has GOOGLE_API_KEY set and its
    local parser finds nothing, the app sends the PDF to an external AI service; analyze_pdf_batch never
    does that.

    Args:
        pdf_path: absolute path of the PDF on this computer
    """
    upload, error = _read_pdf(pdf_path)
    if error:
        return error
    return await _request("POST", "/api/pdf/analyze", pdf=True, files={"file": upload})


@tool(CHANGE)
async def import_pdf_sessions(analysis: dict | None = None, sessions: list | None = None,
                              flex_balance: dict | None = None, day_info: list | None = None,
                              messages: list | None = None, key_date: str | None = None,
                              year: int | None = None, month: int | None = None) -> str:
    """Take over an analysed time statement: sessions, flextime balance and statement check (open items),
    with the same request body as the app's import button. The statement is the authority: earlier
    imports are corrected; own entries with other times stay and are listed in `errors`. Back up first.

    Args:
        analysis: the complete answer of analyze_pdf (preferred). Explicit arguments below override it.
        sessions: [{date, start_time, end_time, is_remote, type}], times HH:MM
        flex_balance: flextime balance from the statement ({previous, current, total, year, month, key_date, credited})
        day_info: day lines from analyze_pdf (needed for the statement check)
        messages: system messages from analyze_pdf (needed for the statement check)
        key_date: key date YYYY-MM-DD of the statement
        year: year of the statement (default analysis.structure.year)
        month: month 1-12 of the statement (default analysis.structure.month)
    """
    src = analysis if isinstance(analysis, dict) else {}
    structure = src.get("structure") if isinstance(src.get("structure"), dict) else {}
    sessions = sessions if sessions is not None else src.get("sessions")
    if sessions is None:
        return _error("Give `analysis` (the answer of analyze_pdf) or `sessions`.")
    flex_balance = flex_balance if flex_balance is not None else src.get("flex_balance")
    day_info = day_info if day_info is not None else src.get("day_info")
    messages = messages if messages is not None else src.get("messages")
    body = {"sessions": sessions, "flex_balance": flex_balance}
    if day_info or messages:   # the same rule as static/js/app.js
        body.update({"day_info": day_info or [], "messages": messages or [],
                     "year": year if year is not None else structure.get("year"),
                     "month": month if month is not None else structure.get("month"),
                     "key_date": key_date if key_date is not None else src.get("key_date")})
    else:
        if year is not None or structure.get("year") is not None:
            body["year"] = year if year is not None else structure.get("year")
        if month is not None or structure.get("month") is not None:
            body["month"] = month if month is not None else structure.get("month")
    return await _request("POST", "/api/pdf/import", pdf=True, json=body)


@tool(READ)
async def analyze_pdf_batch(pdf_paths: list[str]) -> str:
    """Analyse and review several monthly time statements (at most 36 PDFs, 10 MB each). Saves nothing and
    never sends anything to an external service. Each report has `status` (ok / warning = needs the
    user's confirmation / error = will be rejected), `errors`, `warnings`, `summary`, `target`
    (history or daily) and the data for import_pdf_batch.

    Args:
        pdf_paths: absolute paths of the PDFs
    """
    if not pdf_paths:
        return _error("No files given.")
    files = []
    for path in pdf_paths:
        upload, error = _read_pdf(path)
        if error:
            return error
        files.append(("files", upload))
    return await _request("POST", "/api/pdf/batch/analyze", pdf=True, files=files)


BATCH_KEYS = ("year", "month", "filename", "sessions", "flex_balance", "day_info", "messages", "key_date",
              "confirmed", "quote")


@tool(DESTROY)
async def import_pdf_batch(months: list[dict], confirmed: bool = False) -> str:
    """Import confirmed months from analyze_pdf_batch, each completely or not at all. Past months go into
    the history (an existing month is REPLACED), the open month only gets entries; earlier imported
    entries of a month are replaced. The newest flextime balance is taken over.

    Args:
        months: reports of analyze_pdf_batch (status ok/warning), unchanged or reduced to year, month,
            filename, sessions, flex_balance, day_info, messages, key_date; optional `quote` (40-60) sets
            the quota of that month in the history
        confirmed: True only after the user confirmed the warnings of these months (a month with
            warnings is rejected without it)
    """
    items = []
    for report in months:
        if not isinstance(report, dict):
            return _error("Every month must be an object (a report of analyze_pdf_batch).")
        item = {key: report[key] for key in BATCH_KEYS if key in report}
        item.setdefault("day_info", [])
        item.setdefault("messages", [])
        item.setdefault("key_date", None)
        if confirmed:
            item["confirmed"] = True
        items.append(item)
    return await _request("POST", "/api/pdf/batch/import", pdf=True, json={"months": items})



@tool(SETTING)
async def ack_statement_check(date: str, code: str) -> str:
    """Mark an open item of the statement check as checked (it stays documented, shown grey).
    Open items: state.statement_checks["YYYY-MM"].findings whose "date|code" is not in `acknowledged`.

    Args:
        date: day of the finding, YYYY-MM-DD
        code: finding code, e.g. INCOMPLETE_BOOKING, NO_BOOKING, AUTO_DELIMITED, LONG_GAP
    """
    return await _request("POST", "/api/statement_check/ack", json={"date": date, "code": code})


@tool(SETTING)
async def unack_statement_check(date: str, code: str) -> str:
    """Take back "checked" for an item of the statement check (it is open again).

    Args:
        date: day of the finding, YYYY-MM-DD
        code: finding code
    """
    return await _request("POST", "/api/statement_check/unack", json={"date": date, "code": code})


# --- flextime ---

@tool(READ)
async def get_flex_month(year: int, month: int) -> str:
    """Flextime analysis of one month from its entries: days, weeks, totals, missing days and the
    statement's numbers. Read only. (The balance today and the "leave by" plan are in
    get_state(fields=["flex_monitor"]).)

    Args:
        year: e.g. 2026
        month: 1-12
    """
    return await _request("GET", f"/api/flex/month/{int(year)}/{int(month)}")


@tool(SETTING)
async def set_free_day(datum: str, kind: Literal["flex_day", "leave"] | None = None) -> str:
    """Plan a working day as flextime day ("flex_day", costs the target hours) or leave ("leave",
    neutral), or remove the plan (kind omitted/null).

    Args:
        datum: working day YYYY-MM-DD (no weekend, public holiday or 24 Dec)
        kind: "flex_day", "leave" or null to remove
    """
    return await _request("POST", "/api/flex/free_day", json={"datum": datum, "kind": kind})


# --- quota, reports, exports ---

@tool(SETTING)
async def set_quota(quote: float) -> str:
    """Set the individual remote work quota in percent (40-60). History months keep their quota.

    Args:
        quote: percent, 40.0 to 60.0
    """
    return await _request("POST", "/api/quote", json={"quote": quote})


@tool(SETTING)
async def set_target_hours(hours: float) -> str:
    """Set the target working hours per working day (1-10).

    Args:
        hours: hours per day, e.g. 8 or 7.8
    """
    return await _request("POST", "/api/sollstunden", json={"sollStunden": hours})


@tool(READ)
async def get_final_report() -> str:
    """Quarterly final report over the history: per quarter and month remote hours, limit, rating
    (good/tight/exceeded), flextime trend and advice codes. Read only."""
    return await _request("GET", "/api/report/final")


@tool(READ)
async def export_csv(save: bool = False) -> str:
    """CSV of the entries of the VIEWED month (columns datum, startTime, endTime, pauseMinutes,
    remoteStundenHeute, totalStundenHeute, pauseWarning). Returns the CSV text, or with save=True
    saves the file in the output folder (TRACKER_OUTPUT_DIR) and returns its path.

    Args:
        save: True to save the file instead of returning the text
    """
    resp = await _send("GET", "/api/export/daily_csv")
    if isinstance(resp, str):
        return resp
    if resp.status_code >= 400 or "text/csv" not in resp.headers.get("content-type", ""):
        return _dump(_body(resp))
    if not save:
        return resp.text
    out = _save(_filename(resp, "daily_records.csv"), resp.content)
    return _dump({"success": True, "file": out, "bytes": len(resp.content)})


@tool(READ)
async def generate_report(year: int | None = None, month: str | None = None) -> str:
    """Monthly report as PDF, saved in the output folder (TRACKER_OUTPUT_DIR, default a temp folder);
    returns {"file": path}. Default is the viewed month (built from its entries); another month comes
    from the history.

    Args:
        year: year, e.g. 2026
        month: German month name, e.g. 'Oktober'
    """
    params = {}
    if year is not None:
        params["year"] = year
    if month is not None:
        params["month"] = month
    return await _download("/api/report/monthly_pdf", "report.pdf", params=params)


# --- backup, restore, reset ---

@tool(READ)
async def download_backup(include_content: bool = False) -> str:
    """Save the complete state as a JSON backup file in the output folder (TRACKER_OUTPUT_DIR) and return
    its path. Call it before every change; restore_backup(backup_path=...) brings it back.

    Args:
        include_content: also return the backup JSON itself (20-60 KB)
    """
    resp = await _send("GET", "/api/backup")
    if isinstance(resp, str):
        return resp
    if resp.status_code >= 400:
        return _dump(_body(resp))
    out = _save(f"remote_work_backup_{_stamp()}.json", resp.content)
    result = {"success": True, "file": out, "bytes": len(resp.content)}
    if include_content:
        result["content"] = resp.json()
    return _dump(result)


@tool(DESTROY)
async def restore_backup(backup_path: str | None = None, backup_json: str | dict | None = None) -> str:
    """Replace the WHOLE state with a backup (from download_backup). Take a fresh backup first.

    Args:
        backup_path: path of a backup file (preferred)
        backup_json: the backup as JSON text or object (instead of backup_path)
    """
    if (backup_path is None) == (backup_json is None):
        return _error("Give exactly one of backup_path or backup_json.")
    if backup_path is not None:
        path = os.path.abspath(os.path.expanduser(backup_path))
        if not os.path.isfile(path):
            return _error(f"File not found: {path}")
        with open(path, "rb") as fh:
            content = fh.read()
    elif isinstance(backup_json, dict):
        content = json.dumps(backup_json, ensure_ascii=False).encode("utf-8")
    else:
        content = backup_json.encode("utf-8")
    try:
        json.loads(content)
    except ValueError as e:
        return _error(f"Invalid JSON: {e}")
    return await _request("POST", "/api/restore", content=content, headers={"Content-Type": "application/json"})



@tool(DESTROY)
async def clear_all_history() -> str:
    """Reset all data: history, flextime trend and balance, planned free days, all entries and check items;
    view and current month go to the system month and the quota to 40 %. Language, dark mode and target
    hours stay."""
    return await _request("POST", "/api/clear_all_history")



# --- settings ---

@tool(SETTING)
async def toggle_dark_mode(enabled: bool) -> str:
    """Switch dark mode on or off.

    Args:
        enabled: True = dark mode on
    """
    return await _request("POST", "/api/darkmode", json={"darkMode": enabled})


@tool(SETTING)
async def set_language(language: Literal["de", "en"]) -> str:
    """Set the UI and report language.

    Args:
        language: "de" or "en"
    """
    return await _request("POST", "/api/language", json={"language": language})


# --- stopping the app ---

async def _fetch_shutdown_token():
    """The per-run shutdown token from the app's start page (the web UI gets it the same way), or None."""
    resp = await _send("GET", "/")
    if isinstance(resp, str):
        return None
    match = re.search(r'<meta name="rw-shutdown-token" content="([^"]+)"', resp.text)
    return match.group(1) if match else None


@tool(DESTROY)
async def shutdown_server() -> str:
    """Stop the app (the state is saved first). Only works on this computer. Never stop the user's app
    unless the user asks for it."""
    token = await _fetch_shutdown_token()
    if not token:
        return _error(f"Could not read the shutdown token from {base_url()}",
                      fix="Is the app running at TRACKER_API_URL? Only local requests may stop it.")
    return await _request("POST", "/api/shutdown", headers={"X-RW-Token": token})



if __name__ == "__main__":
    mcp.run()
