"""MCP server (mcp_server.py): every API route has a tool, the tool schemas take the same formats as the
API (seconds, MM:SS breaks, H:MM:SS remote hours, location) and an end-to-end run of all tools against a
temporary app (own process, own port, RW_DATA_FILE in a temp folder). Invented values only.

Needs the optional packages of requirements-mcp.txt (mcp 1.x or 2.x, httpx); skipped without them.
"""
import asyncio
import json
import os
import socket
import subprocess
import sys
import time
from urllib.parse import unquote, urlsplit

import pytest

pytest.importorskip("httpx")
pytest.importorskip("mcp")

import mcp_server  # noqa: E402
from app import app as flask_app  # noqa: E402

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IGNORED_METHODS = {"HEAD", "OPTIONS"}


@pytest.fixture(autouse=True)
def frozen_date():
    """The app runs in its own process with the real clock; the tool calls need real timers (asyncio)."""
    yield


@pytest.fixture(autouse=True)
def mcp_env(tmp_path, monkeypatch):
    for name in ("TRACKER_API_URL", "TRACKER_TIMEOUT", "TRACKER_PDF_TIMEOUT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TRACKER_OUTPUT_DIR", str(tmp_path / "out"))


def api_routes():
    """{(method, rule)} of all /api routes of the Flask app."""
    return {(method, rule.rule) for rule in flask_app.url_map.iter_rules() if rule.rule.startswith("/api/")
            for method in rule.methods - IGNORED_METHODS}


def tool_list():
    return {tool.name: tool for tool in asyncio.run(mcp_server.mcp.list_tools())}


def _text(result):
    if hasattr(result, "content"):          # SDK 2.x: CallToolResult
        blocks = result.content
    elif isinstance(result, tuple):         # SDK 1.x with structured output: (content, structured)
        blocks = result[0]
    else:                                   # SDK 1.x: list of content blocks
        blocks = result
    return "".join(getattr(block, "text", "") for block in blocks)


def call(name, **arguments):
    """Call a tool through the MCP server (argument validation included); JSON answers are decoded."""
    text = _text(asyncio.run(mcp_server.mcp.call_tool(name, arguments)))
    try:
        return json.loads(text)
    except ValueError:
        return text


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


# --- coverage of the API ---

class TestEveryRouteHasATool:
    def test_the_app_has_28_api_routes(self):
        assert len(api_routes()) == 28

    def test_tool_routes_match_the_url_map_exactly(self):
        mapped = set(mcp_server.TOOL_ROUTES.values())
        assert len(mapped) == len(mcp_server.TOOL_ROUTES), "two tools for one route"
        assert api_routes() - mapped == set(), "route(s) without an MCP tool - add one to mcp_server.py"
        assert mapped - api_routes() == set(), "tool for a route the app does not have"

    def test_every_mapped_tool_is_registered(self):
        assert set(tool_list()) == set(mcp_server.TOOL_ROUTES)

    def test_the_module_docstring_names_the_route_count(self):
        assert "all 28 routes" in mcp_server.__doc__
        assert "19" not in mcp_server.__doc__


class TestDescriptions:
    DESTRUCTIVE = {"close_month", "delete_month", "delete_all_entries", "import_pdf_batch", "restore_backup",
                   "clear_all_history", "shutdown_server"}
    READ_ONLY = {"get_state", "analyze_pdf", "analyze_pdf_batch", "get_flex_month", "get_final_report",
                 "export_csv", "generate_report", "download_backup"}

    def test_destructive_tools_are_marked(self):
        tools = tool_list()
        for name, tool in tools.items():
            hints = tool.annotations.model_dump(by_alias=True)     # camelCase in SDK 1.x and 2.x
            if name in self.DESTRUCTIVE:
                assert tool.description.startswith("DESTRUCTIVE: ask the user first and call download_backup before")
                assert hints["destructiveHint"] is True and hints["readOnlyHint"] is False
            else:
                assert "DESTRUCTIVE" not in tool.description, name
                assert hints["destructiveHint"] is False, name
            assert hints["readOnlyHint"] is (name in self.READ_ONLY), name

    def test_delete_all_entries_says_all_months(self):
        text = " ".join(tool_list()["delete_all_entries"].description.split())
        assert "ALL months" in text and "statement check" in text and "flextime balance" in text
        assert "current month" not in text

    def test_close_month_says_viewed_month(self):
        assert "VIEWED month" in tool_list()["close_month"].description

    def test_entry_tools_document_the_seconds_formats(self):
        tools = tool_list()
        for name in ("log_work", "update_entry"):
            text = " ".join(tools[name].description.split())
            for needle in ("HH:MM:SS", '"30:20"', '"0:30" is 30 SECONDS', '"4:15:18"', '"mixed"'):
                assert needle in text, (name, needle)

    def test_analyze_pdf_is_described_neutrally(self):
        text = " ".join(tool_list()["analyze_pdf"].description.split())
        assert "time statement (PDF of the time recording system)" in text
        # 1.3.5: the statement is read only locally (no external service, no API key)
        assert "read only on this computer and never uploaded" in text and "TimeStatement" not in text
        assert "external" not in text.lower() and "api_key" not in text.lower()


# --- schemas ---

class TestSchemas:
    def props(self, name):
        tool = tool_list()[name]
        schema = getattr(tool, "inputSchema", None) or tool.model_dump(by_alias=True)["inputSchema"]
        return schema["properties"]

    @pytest.mark.parametrize("name", ["log_work", "update_entry"])
    def test_pause_and_remote_take_numbers_and_text(self, name):
        props = self.props(name)
        for field in ("pause", "remote"):
            types = {variant.get("type") for variant in props[field]["anyOf"]}
            assert {"number", "string"} <= types, field
        location = props["location"]
        enums = [v.get("enum") for v in location.get("anyOf", [location]) if v.get("enum")]
        assert sorted(enums[0]) == ["mixed", "office", "remote"]

    @pytest.mark.parametrize("pause, remote", [
        ("30:20", "4:15:18"), (30, 4.25), ("30", "4,25"), ("1:00:30", "4:15"), (".5", None), (None, None)])
    def test_seconds_formats_pass_the_schema_unchanged(self, monkeypatch, pause, remote):
        sent = []

        async def fake_request(method, path, pdf=False, **kwargs):
            sent.append((method, path, kwargs.get("json")))
            return json.dumps({"success": True})

        monkeypatch.setattr(mcp_server, "_request", fake_request)
        args = {"datum": "2026-12-01", "start": "08:00:15", "end": "16:45:40", "location": "mixed"}
        if pause is not None:
            args["pause"] = pause
        if remote is not None:
            args["remote"] = remote
        assert call("log_work", **args) == {"success": True}
        assert call("update_entry", entry_id="2026-12-01|08:00:15|16:45:40|1", **args) == {"success": True}
        for method, path, body in sent:
            assert body["start"] == "08:00:15" and body["location"] == "mixed"
            for field, value in (("pause", pause), ("remote", remote)):
                if value is None:
                    assert field not in body
                elif isinstance(value, str):
                    assert body[field] == value          # text goes to the API unchanged (the API parses it)
                else:
                    assert body[field] == pytest.approx(value)
        assert sent[1][:2] == ("PUT", "/api/update/2026-12-01%7C08%3A00%3A15%7C16%3A45%3A40%7C1")

    def test_an_unknown_location_is_rejected_by_the_schema(self):
        with pytest.raises(Exception):
            result = asyncio.run(mcp_server.mcp.call_tool(
                "log_work", {"datum": "2026-12-01", "start": "08:00", "end": "16:00", "location": "home"}))
            if getattr(result, "isError", False) or getattr(result, "is_error", False):
                raise ValueError(_text(result))


# --- configuration and request bodies (no app needed) ---

class TestConfiguration:
    def test_default_base_url_is_loopback_5000(self):
        assert mcp_server.base_url() == "http://127.0.0.1:5000"

    @pytest.mark.parametrize("value, expected", [("http://127.0.0.1:5098/", "http://127.0.0.1:5098"),
                                                 ("http://127.0.0.1:5098/api", "http://127.0.0.1:5098")])
    def test_base_url_from_env(self, monkeypatch, value, expected):
        monkeypatch.setenv("TRACKER_API_URL", value)
        assert mcp_server.base_url() == expected

    def test_timeouts(self, monkeypatch):
        assert mcp_server.timeout() == 30.0 and mcp_server.timeout(pdf=True) == 180.0
        monkeypatch.setenv("TRACKER_TIMEOUT", "7")
        monkeypatch.setenv("TRACKER_PDF_TIMEOUT", "-1")
        assert mcp_server.timeout() == 7.0 and mcp_server.timeout(pdf=True) == 180.0

    def test_output_dir_from_env_and_default(self, monkeypatch, tmp_path):
        assert mcp_server.output_dir() == str(tmp_path / "out")
        assert oct(os.stat(tmp_path / "out").st_mode & 0o777) == "0o700"
        monkeypatch.delenv("TRACKER_OUTPUT_DIR")
        assert os.path.basename(mcp_server.output_dir()) == "remote-work-tracker-mcp"

    def test_unreachable_app_gives_a_clear_error(self, monkeypatch):
        monkeypatch.setenv("TRACKER_API_URL", f"http://127.0.0.1:{free_port()}")
        result = call("get_state")
        assert result["success"] is False and "not reachable" in result["error"]

    @pytest.mark.parametrize("header, expected", [
        ("attachment; filename=Monatsbericht_Dezember_2026.pdf", "Monatsbericht_Dezember_2026.pdf"),
        ("attachment; filename=Monatsbericht_Marz_2026.pdf; filename*=UTF-8''Monatsbericht_M%C3%A4rz_2026.pdf",
         "Monatsbericht_März_2026.pdf"),
        ('attachment; filename="../../x/evil.pdf"', "evil.pdf"),
        ("attachment; filename=daily_records_November_2026.csv", "daily_records_November_2026.csv"),
        ("", "report.pdf")])
    def test_file_names_from_the_response_stay_in_the_output_dir(self, header, expected):
        import httpx
        resp = httpx.Response(200, headers={"content-disposition": header} if header else {})
        assert mcp_server._filename(resp, "report.pdf") == expected


class TestImportBody:
    ANALYSIS = {
        "success": True,
        "sessions": [{"date": "2026-11-02", "start_time": "08:00", "end_time": "16:30", "is_remote": True,
                      "type": "Remote Work"}],
        "flex_balance": {"previous": 20.0, "current": 1.5, "total": 21.5, "year": 2026, "month": 11,
                         "key_date": "2026-11-30"},
        "day_info": [{"date": "2026-11-02", "planned": 8.0}],
        "messages": [{"date": "2026-11-05", "text": "Pair automatically delimited"}],
        "key_date": "2026-11-30",
        "structure": {"year": 2026, "month": 11},
        "checks": [],
    }

    def capture(self, monkeypatch):
        sent = []

        async def fake_request(method, path, pdf=False, **kwargs):
            sent.append((method, path, pdf, kwargs.get("json")))
            return json.dumps({"success": True})

        monkeypatch.setattr(mcp_server, "_request", fake_request)
        return sent

    def test_the_whole_analysis_is_sent_like_the_ui(self, monkeypatch):
        sent = self.capture(monkeypatch)
        call("import_pdf_sessions", analysis=self.ANALYSIS)
        a = self.ANALYSIS
        assert sent == [("POST", "/api/pdf/import", True, {
            "sessions": a["sessions"], "flex_balance": a["flex_balance"], "day_info": a["day_info"],
            "messages": a["messages"], "year": 2026, "month": 11, "key_date": "2026-11-30"})]

    def test_only_sessions(self, monkeypatch):
        sent = self.capture(monkeypatch)
        call("import_pdf_sessions", sessions=self.ANALYSIS["sessions"])
        assert sent[0][3] == {"sessions": self.ANALYSIS["sessions"], "flex_balance": None}

    def test_nothing_to_import(self, monkeypatch):
        sent = self.capture(monkeypatch)
        assert call("import_pdf_sessions")["success"] is False and sent == []

    def test_batch_items_are_reduced_and_confirmed_only_on_request(self, monkeypatch):
        sent = self.capture(monkeypatch)
        report = dict(self.ANALYSIS, year=2026, month=10, filename="statement-10.pdf", status="warning",
                      warnings=[{"code": "replaces_history"}], quote=45)
        call("import_pdf_batch", months=[report])
        call("import_pdf_batch", months=[report], confirmed=True)
        first, second = sent[0][3]["months"][0], sent[1][3]["months"][0]
        assert set(first) == {"year", "month", "filename", "sessions", "flex_balance", "day_info", "messages",
                              "key_date", "quote"}
        assert "confirmed" not in first and second["confirmed"] is True

    def test_restore_needs_exactly_one_source(self, monkeypatch):
        sent = self.capture(monkeypatch)
        assert call("restore_backup")["success"] is False
        assert call("restore_backup", backup_path="/x.json", backup_json="{}")["success"] is False
        assert call("restore_backup", backup_json="{not json")["success"] is False
        assert sent == []
        call("restore_backup", backup_json='{"daily_records": {}}')    # SDK 1.x hands JSON text over as an object
        assert sent == [("POST", "/api/restore", False, None)]


# --- end to end against a temporary app ---

@pytest.fixture
def temp_app(tmp_path, monkeypatch):
    """The real app in its own process on a free port with a temporary state file (RW_DATA_FILE)."""
    port = free_port()
    env = dict(os.environ, RW_DATA_FILE=str(tmp_path / "state.json"), PORT=str(port), HOST="127.0.0.1",
               RW_NO_BROWSER="1")
    env.pop("RW_DEBUG", None)
    log = open(tmp_path / "app.log", "wb")
    proc = subprocess.Popen([sys.executable, "app.py"], cwd=APP_DIR, env=env, stdout=log, stderr=subprocess.STDOUT)
    url = f"http://127.0.0.1:{port}"
    import httpx
    deadline = time.time() + 30
    while True:
        try:
            if httpx.get(url + "/", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            pass
        if proc.poll() is not None or time.time() > deadline:
            proc.kill()
            log.close()
            pytest.fail("temporary app did not start: " + (tmp_path / "app.log").read_text(errors="replace"))
        time.sleep(0.2)
    monkeypatch.setenv("TRACKER_API_URL", url)
    try:
        yield proc
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=10)
        log.close()


@pytest.fixture
def requests_seen(monkeypatch):
    """(method, path) of every HTTP request the tools send."""
    seen = []
    original = mcp_server._send

    async def recording_send(method, path, pdf=False, **kwargs):
        seen.append((method, path))
        return await original(method, path, pdf=pdf, **kwargs)

    monkeypatch.setattr(mcp_server, "_send", recording_send)
    return seen


def entries(state, day):
    return state["daily_records"].get(day, [])


def statement_with_balance(year, month, bookings, key_date, balance, messages=()):
    """A time statement PDF (fictional layout and data) with day lines, a flextime summary and messages."""
    from datetime import date
    import io
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    weekdays = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]
    y_, m_, d_ = key_date.split("-")
    lines = [f"Time statement from 01.{month:02d}.{year} to {d_}.{month:02d}.{year}"]
    for iso, start, end, kind in bookings:
        day = date.fromisoformat(iso)
        lines.append(f"{day.day:02d} {weekdays[day.weekday()]} Time Postings : {kind} {start} {end} 8,00")
    lines += [f"Monthly Overview for Key Date {d_}.{m_}.{y_}",
              "Flex. Bal. Prev. Period  " + f"{balance[0]:.2f}".replace(".", ","),
              "Flextime Bal. Curr. Period  " + f"{balance[1]:.2f}".replace(".", ","),
              "Flextime Balance Total  " + f"{balance[2]:.2f}".replace(".", ",")]
    if messages:
        lines += ["Messages"] + [f"{iso[8:10]}.{iso[5:7]}.{iso[:4]} {text} Note" for iso, text in messages]
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    y = 800
    for line in lines:
        pdf.drawString(40, y, line)
        y -= 16
    pdf.save()
    return buffer.getvalue()


def test_all_tools_end_to_end(temp_app, requests_seen, tmp_path):
    out_dir = tmp_path / "out"

    # settings
    assert call("set_language", language="de")["success"]
    assert call("toggle_dark_mode", enabled=True)["state"]["dark_mode"] is True
    assert call("toggle_dark_mode", enabled=False)["state"]["dark_mode"] is False
    assert call("set_target_hours", hours=8)["state"]["soll_stunden_pro_tag"] == 8.0
    assert call("set_quota", quote=45)["state"]["individuelle_quote_prozent"] == 45.0
    assert set(call("get_state", fields=["view_month", "view_year"])) == {"view_month", "view_year"}

    # time statements: October through the batch import (history), November through the single import
    october = tmp_path / "statement-2026-10.pdf"
    october.write_bytes(statement_with_balance(
        2026, 10, [(d, "08:00", "16:30", "Remote Work") for d in ("2026-10-01", "2026-10-02", "2026-10-05")],
        "2026-10-31", (20.0, 1.0, 21.0)))
    batch = call("analyze_pdf_batch", pdf_paths=[str(october)])
    assert batch["success"] and len(batch["reports"]) == 1
    report = batch["reports"][0]
    assert report["key"] == "2026-10" and report["status"] != "error" and report["target"] == "history"
    imported = call("import_pdf_batch", months=batch["reports"], confirmed=True)
    assert imported["imported_count"] == 1, imported.get("results")
    assert any(m["monat"] == "Oktober" and m["jahr"] == 2026 for m in imported["state"]["monatliche_historie"])

    november = tmp_path / "statement-2026-11.pdf"
    november.write_bytes(statement_with_balance(
        2026, 11, [(d, "08:00", "16:30", "Remote Work") for d in ("2026-11-02", "2026-11-03", "2026-11-05")],
        "2026-11-30", (21.0, 2.5, 23.5), messages=[("2026-11-05", "Pair automatically delimited")]))
    analysis = call("analyze_pdf", pdf_path=str(november))
    assert analysis["success"] and len(analysis["sessions"]) == 3
    assert analysis["flex_balance"]["total"] == 23.5
    result = call("import_pdf_sessions", analysis=analysis)
    assert result["imported_count"] == 3 and result["errors"] == []
    state = result["state"]
    assert state["gleitzeit_saldo"]["total"] == 23.5            # flextime balance saved
    findings = state["statement_checks"]["2026-11"]["findings"]   # statement check saved
    assert {"date": "2026-11-05", "code": "AUTO_DELIMITED"}.items() <= next(
        f for f in findings if f["code"] == "AUTO_DELIMITED").items()
    assert state["view_month"] == "November"

    # open items
    acked = call("ack_statement_check", date="2026-11-05", code="AUTO_DELIMITED")
    assert "2026-11-05|AUTO_DELIMITED" in acked["state"]["statement_checks"]["2026-11"]["acknowledged"]
    unacked = call("unack_statement_check", date="2026-11-05", code="AUTO_DELIMITED")
    assert "2026-11-05|AUTO_DELIMITED" not in unacked["state"]["statement_checks"]["2026-11"]["acknowledged"]
    assert call("ack_statement_check", date="2026-11-06", code="NOPE")["http_status"] == 404

    # entries with seconds, MM:SS break and mixed location
    added = call("log_work", datum="2026-12-01", start="08:00:15", end="16:45:40", pause="30:20",
                 location="mixed", remote="4:15:18")
    assert added["success"], added
    (e1,) = entries(added["state"], "2026-12-01")
    assert (e1["startTime"], e1["endTime"], e1["location"]) == ("08:00:15", "16:45:40", "mixed")
    assert e1["pauseMinutes"] == pytest.approx(30 + 20 / 60)
    assert e1["remoteStundenHeute"] == pytest.approx(15318 / 3600)
    assert e1["totalStundenHeute"] == pytest.approx(29705 / 3600)

    second = call("log_work", datum="2026-12-02", start="07:45", end="13:30", pause=0, location="office")
    (e2,) = entries(second["state"], "2026-12-02")
    assert e2["remoteStundenHeute"] == 0
    updated = call("update_entry", entry_id=e2["id"], datum="2026-12-02", start="07:45:30", end="14:00",
                   pause="30:00", location="remote")
    assert updated["success"], updated
    (e2u,) = entries(updated["state"], "2026-12-02")
    assert (e2u["id"], e2u["startTime"], e2u["pauseMinutes"]) == (e2["id"], "07:45:30", 30.0)
    assert e2u["remoteStundenHeute"] == pytest.approx(e2u["totalStundenHeute"])

    third = call("log_work", datum="2026-12-03", start="08:00", end="12:00", pause="0:30", location="office")
    (e3,) = entries(third["state"], "2026-12-03")
    assert e3["pauseMinutes"] == pytest.approx(0.5)              # "0:30" = 30 seconds
    deleted = call("delete_entry", entry_id=e3["id"])
    assert deleted["success"] and entries(deleted["state"], "2026-12-03") == []
    assert call("delete_entry", entry_id=e3["id"])["http_status"] == 404
    assert call("log_work", datum="2026-12-01", start="09:00", end="10:00")["http_status"] == 400   # overlap

    # flextime
    planned = call("set_free_day", datum="2026-12-07", kind="flex_day")
    assert planned["state"]["flex_free_days"] == {"2026-12-07": "flex_day"}
    assert "2026-12-07" not in call("set_free_day", datum="2026-12-07")["state"]["flex_free_days"]
    assert call("set_free_day", datum="2026-12-06", kind="leave")["http_status"] == 400        # Sunday
    flex = call("get_flex_month", year=2026, month=11)
    assert flex["success"] and flex["analysis"]["monat_name"] == "November"
    assert flex["analysis"]["flex"]["gesamt"] == 23.5
    monitor = call("get_state", fields=["flex_monitor"])["flex_monitor"]
    assert monitor["available"] is True

    # view, CSV, PDF report, final report
    viewed = call("view_month", month="Dezember", year=2026)
    assert (viewed["state"]["view_month"], viewed["state"]["view_year"]) == ("Dezember", 2026)
    csv_text = call("export_csv")
    assert "2026-12-01,08:00:15,16:45:40,30:20,4.26,8.25," in csv_text
    saved_csv = call("export_csv", save=True)
    assert saved_csv["file"].startswith(str(out_dir)) and os.path.isfile(saved_csv["file"])
    pdf = call("generate_report", year=2026, month="Dezember")
    assert pdf["success"] and pdf["file"] == str(out_dir / "Monatsbericht_Dezember_2026.pdf")
    with open(pdf["file"], "rb") as fh:
        assert fh.read(4) == b"%PDF"
    october_pdf = call("generate_report", year=2026, month="Oktober")
    assert os.path.isfile(october_pdf["file"])
    assert call("generate_report", year=2019, month="Mai")["http_status"] == 404
    final = call("get_final_report")
    assert final["success"] and final["report"]["overall"]["months"] >= 1
    assert any(q["quartal"] == "Q4/2026" for q in final["report"]["quarters"])

    # backup, destructive tools, restore
    backup = call("download_backup")
    assert backup["success"] and backup["file"].startswith(str(out_dir))
    assert oct(os.stat(backup["file"]).st_mode & 0o777) == "0o600"
    with open(backup["file"], encoding="utf-8") as fh:
        assert len(json.load(fh)["daily_records"]["2026-12-01"]) == 1
    wiped = call("delete_all_entries")
    assert wiped["state"]["daily_records"] == {} and wiped["state"]["statement_checks"] == {}
    restored = call("restore_backup", backup_path=backup["file"])
    assert restored["success"] and len(restored["state"]["daily_records"]["2026-12-01"]) == 1
    assert restored["state"]["statement_checks"]["2026-11"]["findings"]

    # month close and history
    call("view_month", month="November", year=2026)
    closed = call("close_month")
    assert closed["success"]
    assert any(m["monat"] == "November" for m in closed["state"]["monatliche_historie"])
    assert "2026-11-02" not in closed["state"]["daily_records"]
    removed = call("delete_month", month_name="November", year=2026)
    assert not any(m["monat"] == "November" and m["jahr"] == 2026 for m in removed["state"]["monatliche_historie"])
    assert call("delete_month", month_name="März", year=2019)["http_status"] == 404
    cleared = call("clear_all_history")
    assert cleared["state"]["monatliche_historie"] == [] and cleared["state"]["individuelle_quote_prozent"] == 40.0
    assert call("view_current_month")["success"]
    assert call("set_language", language="en")["state"]["language"] == "en"

    # stop the temporary app through the tool
    assert call("shutdown_server")["success"]
    temp_app.wait(timeout=15)
    assert call("get_state")["success"] is False

    # every API route was reached through a tool
    adapter = flask_app.url_map.bind("127.0.0.1")
    reached = set()
    for method, url in requests_seen:
        path = unquote(urlsplit(url).path)
        if path.startswith("/api/"):
            rule, _ = adapter.match(path, method=method, return_rule=True)
            reached.add((method, rule.rule))
    assert api_routes() - reached == set()


def test_pdf_calls_use_the_longer_pdf_timeout(monkeypatch, tmp_path):
    seen = []

    class FakeClient:
        def __init__(self, base_url, timeout):
            seen.append(timeout)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def request(self, method, path, **kwargs):
            import httpx
            return httpx.Response(200, json={"success": True})

    monkeypatch.setattr(mcp_server.httpx, "AsyncClient", FakeClient)
    monkeypatch.setenv("TRACKER_PDF_TIMEOUT", "240")
    statement = tmp_path / "statement.pdf"
    statement.write_bytes(b"%PDF-1.4 invented")
    assert call("analyze_pdf", pdf_path=str(statement)) == {"success": True}
    assert call("analyze_pdf_batch", pdf_paths=[str(statement)]) == {"success": True}
    assert call("get_final_report") == {"success": True}
    assert seen == [240.0, 240.0, 30.0]
    not_pdf = tmp_path / "notes.txt"
    not_pdf.write_text("x")
    assert call("analyze_pdf", pdf_path=str(not_pdf))["success"] is False and len(seen) == 3
