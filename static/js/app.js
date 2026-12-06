let trackerState = null;
let editingEntryId = null;
let extractedPdfSessions = [];
let extractedFlexBalance = null;
let extractedStatementCheck = null;   // what the statement check needs at the import (day lines, messages, month)

const MONATS_NUMMERN = {
    "Januar": 1, "Februar": 2, "März": 3, "April": 4, "Mai": 5, "Juni": 6,
    "Juli": 7, "August": 8, "September": 9, "Oktober": 10, "November": 11, "Dezember": 12
};

const translations = {
    de: {
        app_title: 'Remote Work Quote Tracker',
        dark_mode: 'Dark Mode',
        switch_language: 'Sprache wechseln',
        export_menu: 'Export und Backup', csv_month: 'CSV (Monat)', pdf_month: 'PDF (Monat)', backup: 'Backup',
        pdf_file: 'PDF-Datei', found_periods: 'Gefundene Zeiträume:', year: 'Jahr',
        remote_placeholder: 'Leer = Vollständig', edit_mode_active: 'Bearbeitungsmodus aktiv',
        iz_unit: 'IZ', iz_day_unit: 'IZ Tag', iz_title: 'Industriezeit: Stunden mit 2 Nachkommastellen',
        iz_copy: 'Industriezeit {value} kopieren', iz_copy_remote: 'Industriezeit remote {value} kopieren',
        iz_copy_office: 'Industriezeit Büro {value} kopieren', iz_copied: '{value} kopiert',
        iz_copy_failed: 'Kopieren nicht möglich: {value}', iz_exact: 'Exakte Netto-Dauer',
        pause_placeholder: 'z. B. 30 oder 45:30', remote_hours_placeholder: 'z. B. 4,25 oder 4:15:18',
        soll_per_day: 'Soll-Stunden/Tag', please_confirm: 'Bitte bestätigen', confirm: 'Bestätigen',
        update_entry: 'Eintrag aktualisieren', over_limit: 'über Limit', pdf_import_badge: 'PDF Import',
        empty_entries_hint: 'Tragen Sie oben unter „Tägliches Protokoll“ Ihre erste Arbeitszeit ein oder importieren Sie eine PDF-Datei.',
        empty_history_hint: 'Schließen Sie einen Monat unter „Einstellungen“ ab, dann erscheint er hier.',
        no_history: 'Keine Monate abgeschlossen', no_periods: 'Keine Zeiträume gefunden',
        quarter_word: 'Quartal', month_quote: 'Monat-Quote', actual_short: 'Ist', pause_word: 'Pause', total_word: 'Gesamt',
        quarter_quote: 'Quartals-Quote', quote_word: 'Quote', remote_word: 'Remote',
        toast_close: 'Meldung schließen', backup_running: 'Backup wird erstellt …', working: 'Bitte warten …',
        err_toggle: 'Fehler beim Umschalten', err_pdf_pick: 'Bitte wählen Sie eine PDF-Datei aus', err_pdf_upload: 'Fehler bei PDF-Upload: ',
        err_no_sessions: 'Keine Sessions zum Importieren', err_import: 'Fehler beim Import: ', err_save: 'Fehler beim Speichern',
        err_delete: 'Fehler beim Löschen', err_not_found: 'Eintrag nicht gefunden', editing: 'Eintrag wird bearbeitet', err_generic: 'Fehler',
        err_month_switch: 'Fehler beim Monatswechsel', err_delete_all: 'Fehler beim Löschen: ', err_delete_month: 'Fehler beim Löschen des Monats: ',
        err_clear_history: 'Fehler beim Löschen der Historie: ', err_shutdown: 'Server konnte nicht beendet werden (Status ',
        err_current_month: 'Fehler beim Wechsel zum aktuellen Monat', err_report: 'Fehler beim Laden des Abschlussberichts: ',
        err_view_month: 'Fehler beim Wechsel des Monats: ', err_restore: 'Fehler bei der Wiederherstellung: ',
        server_stopped: 'Server beendet', server_stopped_hint: 'Sie können dieses Fenster schließen.',
        monthly_overview: 'Aktuelle Monatsübersicht',
        rq_progress: 'Remote-Quote Fortschritt',
        soll_arbeitszeit: 'Soll-Arbeitszeit',
        max_remote: 'Max. Remote',
        flex_balance: 'GLZ-Saldo (Nachweis)',
        ist_remote: 'Ist-Remote',
        remaining_remote_hours: 'Verbleibende Remote Stunden',
        current_usage_rate: 'Aktuelle Nutzungsquote:',
        daily_log: 'Tägliches Protokoll',
        date: 'Datum',
        start: 'Start',
        end: 'Ende',
        pause_min: 'Pause (min / MM:SS)',
        remote_h: 'Davon remote (h / H:MM:SS)',
        log_worktime: 'Arbeitszeit protokollieren',
        location: 'Arbeitsort', loc_remote: 'Remote Work', loc_office: 'Büro (At work)', loc_mixed: 'Gemischt',
        badge_office: 'Büro', badge_mixed: 'Gemischt', edited_badge: 'bearbeitet',
        fmon_title: 'Gleitzeit-Überwachung', fmon_none: 'Noch kein Gleitzeit-Saldo. Lade einen Zeitnachweis, dann überwacht die App die Grenze von 40 h am Monatsende.',
        fmon_today: 'Gleitzeit heute',
        fmon_statement: 'Nachweis (Stichtag {date})', fmon_since: 'seitdem erfasst', fmon_carried: 'aus abgeschlossenen Monaten (bis {date})', fmon_corrections: 'Korrekturen', fmon_flex_taken: 'Gleittage',
        fmon_limit_line: 'Grenze am Monatsende: höchstens {limit} h', fmon_over_now: '{over} h über der Grenze',
        fmon_must: 'Deine Gleitzeit liegt {over} h über der Grenze von {limit} h. Du musst deinen Vorgesetzten (Teamleiter oder Abteilungsleiter) informieren.',
        fmon_previous_over: 'Ende {month} lag der Saldo bei {balance}, über der Grenze von {limit} h.',
        fmon_unrecorded: 'Noch nicht erfasst ({days}): Trage diese Tage ein oder markiere sie als Gleittag oder Urlaub, sonst stimmt der Saldo nicht.',
        fmon_plan_title: 'So bleibst du am Monatsende bei höchstens {limit} h', fmon_plan_none: 'Keine offenen Arbeitstage mehr in diesem Monat.',
        fmon_col_day: 'Tag', fmon_col_max: 'max. netto', fmon_col_delta: 'Gleitzeit', fmon_col_leave: 'spätestens gehen', fmon_col_plan: 'Planen',
        fmon_kind_work: 'Arbeiten', fmon_kind_flex_day: 'Gleittag', fmon_kind_leave: 'Urlaub', fmon_leave_at: '{end} (Beginn {start})',
        fmon_plan_end: 'Mit diesem Plan endet der Monat bei {balance}.',
        fmon_plan_unreachable: 'Mit den offenen Arbeitstagen nicht mehr erreichbar: Der Monat endet bei mindestens {balance}.',
        fmon_flex_alt: 'Alternative: {days} Gleittag(e) nehmen, dann endet der Monat bei {balance}.',
        fmon_preview: 'Gleitzeit nach diesem Eintrag: {balance}', fmon_preview_over: 'über der Grenze von {limit} h, bis Monatsende abbauen',
        fmon_confirm_over: 'Mit diesem Eintrag liegt deine Gleitzeit bei {balance}, über der Grenze von {limit} h. Dann musst du deinen Vorgesetzten (Teamleiter oder Abteilungsleiter) informieren. Trotzdem speichern?',
        fmon_err: 'Fehler beim Speichern: ',
        fmon_saved: 'Gleitzeit {change} → {balance}', fmon_changes_title: 'Seit dem Nachweis berücksichtigt', fmon_entered: 'eingetragen',
        fmon_basis_soll: 'Soll {h} h', fmon_basis_credited: 'im Nachweis angerechnet {h} h',
        fmon_reason_soll: '{net} h eingetragen, Soll {basis} h', fmon_reason_credited: '{net} h am Tag, im Nachweis angerechnet {basis} h',
        fmon_reason_not_counted: 'Tag liegt im Nachweis, zählt nicht extra',
        fmon_old_statement: 'Dein letzter Nachweis reicht nur bis {date} ({days} Tage her). Lade einen aktuellen Zeitnachweis, damit die Gleitzeit stimmt.',
        fmon_and_more: 'und {n} weitere',
        fmon_cap_now: 'Deine Gleitzeit liegt {over} h über {cap} h. Was am Monatsende über {cap} h liegt, wird gekappt und verfällt.',
        fmon_negative: 'Dein Saldo liegt mit {balance} unter −40 h (gelb). Prüfe fehlende Buchungen (vergessenes Stempeln, Urlaub, Gleittage).',
        fmon_negative_red: 'Dein Saldo liegt mit {balance} unter −60 h (rot). Prüfe fehlende Buchungen (vergessenes Stempeln, Urlaub, Gleittage).',
        fmon_negative_need: 'Um am Monatsende über −40 h zu liegen, fehlen {need} h, also {per_day} h pro offenem Arbeitstag mehr.',
        fmon_negative_unreachable: 'Bis zum Monatsende kommst du nicht mehr über −40 h (es fehlen {need} h).',
        day_history: 'Tageshistorie',
        no_entries: 'Noch keine Einträge',
        settings: 'Einstellungen',
        set: 'Setzen',
        indiv_quote: 'Individuelle Quote (%)',
        month_switch: 'Monat abschließen',
        history: 'Historie',
        delete: 'Löschen',
        edit: 'Ändern',
        confirm_delete: 'Wirklich löschen?',
        confirm_month_switch: 'Monat wirklich abschließen?',
        fill_required: 'Bitte alle Pflichtfelder ausfüllen',
        invalid_remote: 'Ungültige Remote-Stundenangabe',
        export_label: 'Export:',
        pdf_import: 'PDF Import',
        pdf_import_desc: 'Laden Sie eine PDF-Datei mit Zeitstempeln hoch. Die Arbeitszeiten werden automatisch extrahiert und zur Tageshistorie hinzugefügt.',
        analyze: 'Analysieren',
        cancel: 'Abbrechen',
        import_sessions: 'Importieren',
        batch_import_btn: 'Mehrere Nachweise',
        batch_import: 'Mehrere Zeitnachweise importieren',
        batch_import_desc: 'Laden Sie mehrere Zeitnachweise (PDF) auf einmal. Jeder Nachweis wird geprüft. Nur fehlerfreie Monate werden übernommen; ist der Monat vorbei, kommt er sortiert in die Historie. Die Tage bleiben in der Tageshistorie, Ihre Quote wird nicht verändert. Die Dokumente verlassen diesen Rechner nicht.',
        batch_files: 'PDF-Dateien',
        batch_analyze: 'Prüfen',
        batch_close: 'Schließen',
        batch_pick: 'Bitte wählen Sie mindestens eine PDF-Datei aus',
        batch_do_import: 'Ausgewählte Monate importieren',
        batch_nothing_selected: 'Kein Monat ausgewählt',
        batch_status_ok: 'In Ordnung',
        batch_status_warning: 'Bitte prüfen',
        batch_status_error: 'Fehler: wird nicht importiert',
        batch_target_history: 'Kommt in die Historie',
        batch_target_daily: 'Monat ist noch offen: nur Tageshistorie',
        batch_summary: '{days} Tage, {net} h netto, {remote} h remote',
        batch_quote: 'Quote dieses Monats (%)',
        batch_select: 'Importieren',
        batch_select_warning: 'Trotz Warnung importieren',
        batch_result_imported: 'Importiert',
        batch_result_rejected: 'Abgelehnt',
        chk_incomplete_days: '{n} Tage unvollständig', chk_hints: '{n} Hinweise zum Nachweis',
        chk_only_warning: 'Nur ein Hinweis: Übernehmen bleibt möglich. Fehlende Zeiten können Sie danach in der Tageshistorie nachtragen oder als geprüft markieren.',
        chk_ack: 'Geprüft', chk_unack: 'Rückgängig', chk_acked: 'geprüft', chk_no_entry: 'Kein Eintrag für diesen Tag',
        chk_ack_aria: 'Als geprüft markieren', chk_err: 'Fehler beim Speichern der Prüfung: ',
        fmon_statement_incomplete: 'Nachweis unvollständig: {n} Tage – Gleitzeit kann abweichen',
        fmon_statement_incomplete_one: 'Nachweis unvollständig: 1 Tag – Gleitzeit kann abweichen',
        // 1.3.0 dashboard layout
        skip_to_content: 'Zum Inhalt springen', nav_label: 'Bereiche', nav_menu: 'Menü', nav_overview: 'Übersicht', nav_entries: 'Einträge',
        nav_reports: 'Berichte', nav_open: 'Offene Punkte', nav_group_data: 'Daten', nav_pdf: 'PDF importieren', nav_export: 'Export',
        nav_group_app: 'App', nav_local: 'Daten nur lokal', nav_appearance: 'Darstellung', nav_open_badge: '{n} offene Tage',
        add_entry: 'Eintrag hinzufügen', more_menu: 'Weitere Aktionen', prev_month: 'Vorheriger Monat', next_month: 'Nächster Monat',
        export_desc: 'Der angezeigte Monat als Tabelle (CSV) oder als PDF-Bericht.',
        backup_desc: 'Sichert alle Daten in einer JSON-Datei auf diesem Rechner oder stellt sie daraus wieder her.',
        pill_ok: 'Grün · im Rahmen', pill_warn: 'Gelb · knapp', pill_err: 'Rot · über der Grenze',
        pill_neg_warn: 'Gelb · stark im Minus', pill_neg_err: 'Rot · stark im Minus', pill_quota_err: 'Rot · über Limit',
        db_statement_line: 'Nachweis {date}: {balance}', db_since_line: 'seitdem {delta}', db_limit_line: 'Grenze am Monatsende {limit} h',
        db_trend_label: 'Gleitzeit-Verlauf bis heute', db_trend_today: 'heute', db_no_flex: 'Noch kein Gleitzeit-Saldo – Zeitnachweis importieren.',
        db_quota: 'Remote-Quote', db_of: 'von {q} %', db_room: 'Spielraum', db_over: 'Über Limit',
        db_quota_text: '{pct} % von höchstens {q} % (Remote {remote} von {max})',
        db_hours: 'Stunden {month}', db_until_today: '/ {h} h bis heute', db_of_month: '/ {h} h Soll', db_week: 'KW',
        db_bars_label: 'Stunden pro Kalenderwoche', db_bar_text: 'KW {week}: Remote {remote} h, Büro {office} h',
        legend_office: 'Büro', db_calendar: 'Kalender {month}',
        cal_remote: 'Remote', cal_office: 'Büro', cal_mixed: 'Gemischt', cal_red: 'unvollständig', cal_yellow: 'prüfen',
        cal_free: 'frei/Feiertag', cal_flex_day: 'Gleittag', cal_leave: 'Urlaub', cal_none: 'kein Eintrag', cal_future: 'offen', cal_today: 'heute',
        db_open_title: 'Offene Punkte im Nachweis', db_open_days: '{n} Tage', db_open_one_day: '1 Tag',
        db_open_none: 'Keine offenen Punkte: Alle Tage im Nachweis sind vollständig oder geprüft.',
        db_open_hint: 'Hinweis: Solange Tage offen sind, kann der Gleitzeit-Saldo vom Nachweis abweichen.',
        db_open_more: 'und {n} weitere – alle unter „Offene Punkte“', db_edit: 'Bearbeiten', db_edit_aria: 'Bearbeiten: {day}',
        level_red: 'rot', level_yellow: 'gelb', open_checked: 'Bereits geprüft ({n})',
        db_recent: 'Letzte Einträge', db_show_all: 'Alle anzeigen', col_place: 'Ort', col_time: 'Zeit / Hinweis', col_actual: 'Ist',
        col_balance: 'Saldo',
        about_btn: 'Über die App', about_title: 'Über die App', about_version: 'Version', about_author: 'Autor',
        about_project: 'Projekt', about_license: 'Lizenz', about_privacy: 'Datenschutzerklärung', about_contact: 'Kontakt',
        about_qr: 'QR-Code: Projekt auf GitHub',
        issue_not_pdf: 'Keine PDF-Datei',
        issue_file_too_large: 'Datei zu groß (max. 10 MB)',
        issue_parse_failed: 'Nachweis nicht lesbar: {detail}',
        issue_period_unknown: 'Monat im Nachweis nicht eindeutig erkannt',
        issue_period_from_filename: 'Monat nur aus dem Dateinamen erkannt, bitte prüfen',
        issue_period_multi_month: 'Nachweis reicht über mehrere Monate (bis {detail})',
        issue_no_sessions: 'Keine Zeitbuchungen gefunden',
        issue_too_many_sessions: 'Zu viele Buchungen ({detail})',
        issue_future_month: 'Der Monat liegt in der Zukunft',
        issue_future_date: '{date}: Datum liegt in der Zukunft',
        issue_invalid_date: 'Ungültiges Datum: {detail}',
        issue_date_outside_month: '{date}: Datum liegt nicht im Nachweismonat',
        issue_invalid_time: '{date}: Ungültige Zeit ({detail})',
        issue_end_not_after_start: '{date}: Ende nicht nach dem Beginn ({detail})',
        issue_overlap: '{date}: Buchungen überschneiden sich',
        issue_duplicate_month: 'Mehrere Dateien für denselben Monat ({detail})',
        issue_overlaps_existing: '{date}: überschneidet sich mit einem eigenen Eintrag',
        issue_invalid_quote: 'Ungültige Quote ({detail})',
        issue_non_working_day: '{date}: Buchung an einem Wochenende oder Feiertag',
        issue_long_day: '{date}: mehr als 10 Stunden netto ({detail} h)',
        issue_replaces_history: 'Ersetzt den vorhandenen Monat in der Historie',
        issue_has_manual_entries: '{detail} eigene Einträge dieses Monats bleiben erhalten und zählen mit',
        issue_needs_confirmation: 'Warnungen nicht bestätigt',
        actual_remote_quota: 'Tatsächliche RQ',
        delete_all: 'Alle Einträge löschen',
        confirm_delete_all: 'ACHTUNG: Möchten Sie wirklich ALLE Einträge löschen? Die Gleitzeit-Überwachung wird ebenfalls zurückgesetzt (bis zum nächsten Zeitnachweis). Es wird automatisch ein Backup erstellt.',
        backup_created: 'Backup erstellt',
        delete_month: 'Monat löschen',
        confirm_delete_month: 'Möchten Sie diesen Monat wirklich aus der Historie löschen?',
        view_current_month: '→ Aktueller Monat',
        clear_all_history: 'Komplette Historie löschen',
        show_month: 'Monat anzeigen:', restore: 'Wiederherstellen',
        confirm_restore: 'Backup wiederherstellen? Der aktuelle Stand wird ersetzt.',
        final_report: 'Abschlussbericht', print: 'Drucken', close: 'Schließen',
        report_empty: 'Noch keine abgeschlossenen Monate vorhanden.',
        report_overall: 'Gesamt', report_quarter_incomplete: 'unvollständig', report_months: 'Monate',
        report_months_over: 'Monate über Limit', report_limit: 'Limit', report_quota: 'Quote',
        rating_good: 'Gut: Limit eingehalten', rating_tight: 'Knapp eingehalten (über 90 % des Limits)',
        rating_exceeded: 'Überschritten', over_quota_hint: 'Remote-Limit überschritten',
        report_rule: 'Bewertung je Quartal: bis 90 % des Remote-Limits gut, bis 100 % knapp, darüber überschritten.',
        flex_title: 'Gleitzeit-Verlauf', flex_chart_empty: 'Noch keine Gleitzeit-Daten. Laden Sie Zeitnachweise, um den Verlauf zu sehen.',
        flex_legend_total: 'Saldo am Monatsende', flex_legend_change: 'Änderung im Monat', flex_gap_note: 'Gestrichelt: Monate ohne Nachweis',
        flex_latest: 'Aktuell', flex_min: 'Tiefstand', flex_max: 'Höchststand', flex_quarter_end: 'Gleitzeit Quartalsende',
        flex_short: 'GLZ', flex_chart_label: 'Gleitzeit-Saldo pro Monat in Stunden', err_flex: 'Fehler beim Laden der Gleitzeit: ',
        flex_band_yellow: 'Gelb: 35 bis 40 h bzw. unter −40 h', flex_band_red: 'Rot: über 40 h bzw. unter −60 h',
        flex_status_label: 'Status', flex_status_ok: 'Im grünen Bereich', flex_status_yellow_pos: 'Gelb: über 35 h (knapp)',
        flex_status_red_pos: 'Rot: über 40 h (Grenze)', flex_status_yellow_neg: 'Gelb: unter −40 h', flex_status_red_neg: 'Rot: unter −60 h',
        flex_advice_title: 'Empfehlungen', flex_advice_as_of: 'Grundlage: Saldo {balance} am Ende {month}. Ziel: unter {target} h.',
        flex_month_title: 'Monatsanalyse', flex_month_pick: 'Monat',
        advice_prio_high: 'Dringend', advice_prio_medium: 'Empfohlen', advice_prio_info: 'Hinweis',
        advice_none: 'Keine Gleitzeit-Daten für Empfehlungen.',
        advice_cap_cut: 'Der Saldo liegt über {limit} h. Stunden über {limit} h werden am Monatsende abgeschnitten ({over} h gehen verloren).',
        advice_reduce: 'Der Saldo von {balance} h liegt {over} h über der Grenze von {limit} h. Am Monatsende darf er höchstens {limit} h betragen. Ziel: unter {target} h, also {need} h abbauen.',
        advice_near_limit: 'Der Saldo von {balance} h liegt nur {to_limit} h unter der Grenze von {limit} h. Ein Puffer bis {target} h wäre sicherer ({need} h abbauen).',
        advice_flex_days: 'Gleitzeittage nehmen: {days} Tage à {soll} h (volle Tage: {full_days}, dazu {rest} h).',
        advice_shorter_days: 'Oder früher Feierabend machen: {per_day} h pro Tag an jedem der {workdays} Arbeitstage bis {until}.',
        advice_approval: 'Liegt der Saldo über {limit} h, musst du deinen Vorgesetzten (Teamleiter oder Abteilungsleiter) informieren.',
        advice_trend_up: 'Der Saldo wächst im Schnitt um {trend} h pro Monat. Ohne Gegenmaßnahme ist die Grenze von {limit} h in etwa {months} Monaten erreicht.',
        advice_trend_up_over: 'Der Saldo wächst im Schnitt um {trend} h pro Monat und steigt ohne Gegenmaßnahme weiter.',
        advice_long_days: 'Tage mit mehr als {limit} h im letzten Monat: {n}. Tagesenden und Pausen prüfen, solche Tage vermeiden.',
        advice_daily_surplus: 'Im Schnitt {avg_over} h mehr als das Soll von {soll} h pro Tag, das sind rund {per_month} h im Monat.',
        advice_weekend_work: 'Einträge an Wochenende oder Feiertag: {n}. Dafür ist eine vorherige Genehmigung nötig.',
        advice_outside_window: 'Tage mit Arbeit vor 06:00 oder nach 20:00 Uhr: {n}. Diese Zeiten zählen nicht ins Gleitzeitkonto.',
        advice_build_up: 'Der Saldo ist negativ ({balance} h). Zum Ausgleich {need} h mehr arbeiten oder Fehlbuchungen prüfen.',
        advice_check_missing: 'Der Saldo von {balance} h ist stark negativ. Eventuell fehlen Arbeitszeiten: Buchungen prüfen (sechs Wochen rückwirkend selbst änderbar).',
        advice_on_track: 'Der Saldo von {balance} h liegt im grünen Bereich. Keine Maßnahme nötig.',
        fm_balance_start: 'Saldo Monatsbeginn', fm_balance_end: 'Saldo Monatsende', fm_change_sap: 'Änderung (Nachweis)',
        fm_change_calc: 'Netto minus Soll (Tageseinträge)', fm_difference: 'Differenz', fm_avg_day: 'Ø Netto pro Arbeitstag',
        fm_avg_times: 'Ø Beginn / Ende', fm_longest: 'Längster Tag', fm_long_days: 'Tage über 10 h', fm_outside: 'Vor 06:00 / nach 20:00',
        fm_non_working: 'Wochenende / Feiertag', fm_missing: 'Werktage ohne Eintrag',
        fm_diff_hint: 'Die Differenz entsteht durch Tage ohne Eintrag (Urlaub, Gleitzeittag, Abwesenheit) und die Rundung des Nachweises.',
        fm_col_soll: 'Soll', fm_weeks: 'Wochen', fm_days: 'Tage', fm_week: 'KW', fm_col_date: 'Datum', fm_col_time: 'Zeit', fm_col_net: 'Netto', fm_col_delta: 'Δ Soll',
        fm_col_balance: 'Saldo', fm_col_flags: 'Hinweis', fm_flag_no_entry: 'kein Eintrag', fm_flag_long_day: 'über 10 h',
        fm_flag_early: 'vor 06:00', fm_flag_late: 'nach 20:00', fm_flag_non_working_day: 'Wochenende/Feiertag',
        fm_no_data: 'Für diesen Monat sind keine Tageseinträge mehr vorhanden (zum Beispiel nach „Monat abschließen“). Es gelten die Zahlen des Nachweises.', fm_incomplete: 'Der Monat läuft noch: das Soll zählt nur bis heute.',
        confirm_clear_all_history: 'ACHTUNG: Möchten Sie wirklich die KOMPLETTE Historie löschen? Alle Monate und Einträge werden gelöscht und auf den aktuellen Monat zurückgesetzt.',
        shutdown_server: 'Server beenden',
        confirm_shutdown: 'Möchten Sie den Server wirklich beenden? Die App wird geschlossen.',
        shutdown_success: 'Server wird heruntergefahren...'
    },
    en: {
        app_title: 'Remote Work Quota Tracker',
        dark_mode: 'Dark Mode',
        switch_language: 'Switch language',
        export_menu: 'Export and backup', csv_month: 'CSV (month)', pdf_month: 'PDF (month)', backup: 'Backup',
        pdf_file: 'PDF file', found_periods: 'Periods found:', year: 'Year',
        remote_placeholder: 'Empty = full day', edit_mode_active: 'Edit mode active',
        iz_unit: 'dec', iz_day_unit: 'dec day', iz_title: 'Decimal hours: hours with 2 decimal places',
        iz_copy: 'Copy decimal hours {value}', iz_copy_remote: 'Copy remote decimal hours {value}',
        iz_copy_office: 'Copy office decimal hours {value}', iz_copied: '{value} copied',
        iz_copy_failed: 'Could not copy: {value}', iz_exact: 'Exact net duration',
        pause_placeholder: 'e.g. 30 or 45:30', remote_hours_placeholder: 'e.g. 4.25 or 4:15:18',
        soll_per_day: 'Target hours/day', please_confirm: 'Please confirm', confirm: 'Confirm',
        update_entry: 'Update entry', over_limit: 'over limit', pdf_import_badge: 'PDF import',
        empty_entries_hint: 'Enter your first working time above under "Daily Log" or import a PDF file.',
        empty_history_hint: 'Close a month under "Settings" and it will appear here.',
        no_history: 'No months closed', no_periods: 'No periods found',
        quarter_word: 'Quarter', month_quote: 'Month quota', actual_short: 'Actual', pause_word: 'Break', total_word: 'Total',
        quarter_quote: 'Quarter quota', quote_word: 'Quota', remote_word: 'Remote',
        toast_close: 'Dismiss message', backup_running: 'Creating backup ...', working: 'Please wait ...',
        err_toggle: 'Could not switch', err_pdf_pick: 'Please choose a PDF file', err_pdf_upload: 'PDF upload failed: ',
        err_no_sessions: 'No sessions to import', err_import: 'Import failed: ', err_save: 'Could not save',
        err_delete: 'Could not delete', err_not_found: 'Entry not found', editing: 'Editing entry', err_generic: 'Error',
        err_month_switch: 'Could not close the month', err_delete_all: 'Could not delete: ', err_delete_month: 'Could not delete the month: ',
        err_clear_history: 'Could not clear the history: ', err_shutdown: 'The server could not be stopped (status ',
        err_current_month: 'Could not switch to the current month', err_report: 'Could not load the final report: ',
        err_view_month: 'Could not change the month: ', err_restore: 'Restore failed: ',
        server_stopped: 'Server stopped', server_stopped_hint: 'You can close this window.',
        monthly_overview: 'Current Month Overview',
        rq_progress: 'Remote Quota Progress',
        soll_arbeitszeit: 'Target Hours',
        max_remote: 'Max Remote',
        flex_balance: 'Flextime balance (statement)',
        ist_remote: 'Actual Remote',
        remaining_remote_hours: 'Remaining Remote Hours',
        current_usage_rate: 'Current usage:',
        daily_log: 'Daily Log',
        date: 'Date',
        start: 'Start',
        end: 'End',
        pause_min: 'Break (min / MM:SS)',
        remote_h: 'Remote part (h / H:MM:SS)',
        log_worktime: 'Log work time',
        location: 'Work location', loc_remote: 'Remote work', loc_office: 'Office (at work)', loc_mixed: 'Mixed',
        badge_office: 'Office', badge_mixed: 'Mixed', edited_badge: 'edited',
        fmon_title: 'Flextime monitor', fmon_none: 'No flextime balance yet. Load a time statement and the app watches the 40 h limit at the end of the month.',
        fmon_today: 'Flextime today',
        fmon_statement: 'Statement (key date {date})', fmon_since: 'recorded since', fmon_carried: 'from closed months (until {date})', fmon_corrections: 'Corrections', fmon_flex_taken: 'Flextime days',
        fmon_limit_line: 'Limit at the end of the month: at most {limit} h', fmon_over_now: '{over} h above the limit',
        fmon_must: 'Your flextime is {over} h above the limit of {limit} h. You must inform your supervisor (team leader or head of department).',
        fmon_previous_over: 'At the end of {month} the balance was {balance}, above the limit of {limit} h.',
        fmon_unrecorded: 'Not recorded yet ({days}): enter these days or mark them as flextime day or leave, otherwise the balance is wrong.',
        fmon_plan_title: 'How to stay at {limit} h or less at the end of the month', fmon_plan_none: 'No open working days left this month.',
        fmon_col_day: 'Day', fmon_col_max: 'max. net', fmon_col_delta: 'Flextime', fmon_col_leave: 'leave at the latest', fmon_col_plan: 'Plan',
        fmon_kind_work: 'Work', fmon_kind_flex_day: 'Flextime day', fmon_kind_leave: 'Leave', fmon_leave_at: '{end} (start {start})',
        fmon_plan_end: 'With this plan the month ends at {balance}.',
        fmon_plan_unreachable: 'No longer possible with the open working days: the month ends at {balance} at least.',
        fmon_flex_alt: 'Alternative: take {days} flextime day(s), then the month ends at {balance}.',
        fmon_preview: 'Flextime after this entry: {balance}', fmon_preview_over: 'above the limit of {limit} h, reduce by the end of the month',
        fmon_confirm_over: 'With this entry your flextime is {balance}, above the limit of {limit} h. Then you must inform your supervisor (team leader or head of department). Save anyway?',
        fmon_err: 'Error while saving: ',
        fmon_saved: 'Flextime {change} → {balance}', fmon_changes_title: 'Counted since the statement', fmon_entered: 'entered',
        fmon_basis_soll: 'target {h} h', fmon_basis_credited: 'credited in the statement {h} h',
        fmon_reason_soll: '{net} h entered, target {basis} h', fmon_reason_credited: '{net} h on the day, credited in the statement {basis} h',
        fmon_reason_not_counted: 'day is in the statement, not counted again',
        fmon_old_statement: 'Your latest statement only goes up to {date} ({days} days ago). Load a current time statement so the flextime is right.',
        fmon_and_more: 'and {n} more',
        fmon_cap_now: 'Your flextime is {over} h above {cap} h. Whatever is above {cap} h at the end of the month is cut off and lost.',
        fmon_negative: 'Your balance of {balance} is below −40 h (yellow). Check for missing bookings (forgotten clock-in, leave, flextime days).',
        fmon_negative_red: 'Your balance of {balance} is below −60 h (red). Check for missing bookings (forgotten clock-in, leave, flextime days).',
        fmon_negative_need: 'To be above −40 h at the end of the month you need {need} h more, {per_day} h more per open working day.',
        fmon_negative_unreachable: 'You can no longer get above −40 h by the end of the month ({need} h missing).',
        day_history: 'Day History',
        no_entries: 'No entries yet',
        settings: 'Settings',
        set: 'Set',
        indiv_quote: 'Individual Quota (%)',
        month_switch: 'Close Month',
        history: 'History',
        delete: 'Delete',
        edit: 'Edit',
        confirm_delete: 'Really delete?',
        confirm_month_switch: 'Really close month?',
        fill_required: 'Please fill all required fields',
        invalid_remote: 'Invalid remote hours',
        export_label: 'Export:',
        pdf_import: 'PDF Import',
        pdf_import_desc: 'Upload a PDF file with timestamps. Work hours will be extracted automatically and added to the daily history.',
        analyze: 'Analyze',
        cancel: 'Cancel',
        import_sessions: 'Import',
        batch_import_btn: 'Several statements',
        batch_import: 'Import several time statements',
        batch_import_desc: 'Upload several time statements (PDF) at once. Every statement is checked. Only correct months are imported; a month that is over goes into the history, sorted. The days stay in the daily history and your quota is not changed. The documents never leave this computer.',
        batch_files: 'PDF files',
        batch_analyze: 'Check',
        batch_close: 'Close',
        batch_pick: 'Please choose at least one PDF file',
        batch_do_import: 'Import selected months',
        batch_nothing_selected: 'No month selected',
        batch_status_ok: 'OK',
        batch_status_warning: 'Please check',
        batch_status_error: 'Error: will not be imported',
        batch_target_history: 'Goes into the history',
        batch_target_daily: 'Month is still open: daily history only',
        batch_summary: '{days} days, {net} h net, {remote} h remote',
        batch_quote: 'Quota of this month (%)',
        batch_select: 'Import',
        batch_select_warning: 'Import despite warnings',
        batch_result_imported: 'Imported',
        batch_result_rejected: 'Rejected',
        chk_incomplete_days: '{n} days incomplete', chk_hints: '{n} notes on the statement',
        chk_only_warning: 'Only a warning: you can still take the statement over. Add missing times afterwards in the day history or mark them as checked.',
        chk_ack: 'Checked', chk_unack: 'Undo', chk_acked: 'checked', chk_no_entry: 'No entry for this day',
        chk_ack_aria: 'Mark as checked', chk_err: 'Error saving the check: ',
        fmon_statement_incomplete: 'Statement incomplete: {n} days – flextime may differ',
        fmon_statement_incomplete_one: 'Statement incomplete: 1 day – flextime may differ',
        // 1.3.0 dashboard layout
        skip_to_content: 'Skip to content', nav_label: 'Sections', nav_menu: 'Menu', nav_overview: 'Overview', nav_entries: 'Entries',
        nav_reports: 'Reports', nav_open: 'Open items', nav_group_data: 'Data', nav_pdf: 'Import PDF', nav_export: 'Export',
        nav_group_app: 'App', nav_local: 'Data stays on this computer', nav_appearance: 'Appearance', nav_open_badge: '{n} open days',
        add_entry: 'Add entry', more_menu: 'More actions', prev_month: 'Previous month', next_month: 'Next month',
        export_desc: 'The month shown as a table (CSV) or as a PDF report.',
        backup_desc: 'Saves all data to a JSON file on this computer or restores it from there.',
        pill_ok: 'Green · on track', pill_warn: 'Yellow · tight', pill_err: 'Red · over the limit',
        pill_neg_warn: 'Yellow · far below zero', pill_neg_err: 'Red · far below zero', pill_quota_err: 'Red · over limit',
        db_statement_line: 'Statement {date}: {balance}', db_since_line: 'since then {delta}', db_limit_line: 'Limit at month end {limit} h',
        db_trend_label: 'Flextime trend up to today', db_trend_today: 'today', db_no_flex: 'No flextime balance yet – import a time statement.',
        db_quota: 'Remote quota', db_of: 'of {q} %', db_room: 'Room left', db_over: 'Over limit',
        db_quota_text: '{pct} % of at most {q} % (remote {remote} of {max})',
        db_hours: 'Hours {month}', db_until_today: '/ {h} h to date', db_of_month: '/ {h} h target', db_week: 'Wk',
        db_bars_label: 'Hours per calendar week', db_bar_text: 'Wk {week}: remote {remote} h, office {office} h',
        legend_office: 'Office', db_calendar: 'Calendar {month}',
        cal_remote: 'Remote', cal_office: 'Office', cal_mixed: 'Mixed', cal_red: 'incomplete', cal_yellow: 'check',
        cal_free: 'off/holiday', cal_flex_day: 'Flextime day', cal_leave: 'Leave', cal_none: 'no entry', cal_future: 'open', cal_today: 'today',
        db_open_title: 'Open items in the statement', db_open_days: '{n} days', db_open_one_day: '1 day',
        db_open_none: 'No open items: every day of the statement is complete or checked.',
        db_open_hint: 'Note: while days are open, the flextime balance may differ from the statement.',
        db_open_more: 'and {n} more – all under "Open items"', db_edit: 'Edit', db_edit_aria: 'Edit: {day}',
        level_red: 'red', level_yellow: 'yellow', open_checked: 'Already checked ({n})',
        db_recent: 'Recent entries', db_show_all: 'Show all', col_place: 'Place', col_time: 'Time / note', col_actual: 'Actual',
        col_balance: 'Balance',
        about_btn: 'About', about_title: 'About the app', about_version: 'Version', about_author: 'Author',
        about_project: 'Project', about_license: 'License', about_privacy: 'Privacy policy', about_contact: 'Contact',
        about_qr: 'QR code: project on GitHub',
        issue_not_pdf: 'Not a PDF file',
        issue_file_too_large: 'File too large (max. 10 MB)',
        issue_parse_failed: 'Statement could not be read: {detail}',
        issue_period_unknown: 'Month of the statement not clearly recognised',
        issue_period_from_filename: 'Month only taken from the file name, please check',
        issue_period_multi_month: 'Statement covers several months (until {detail})',
        issue_no_sessions: 'No time bookings found',
        issue_too_many_sessions: 'Too many bookings ({detail})',
        issue_future_month: 'The month is in the future',
        issue_future_date: '{date}: date is in the future',
        issue_invalid_date: 'Invalid date: {detail}',
        issue_date_outside_month: '{date}: date is not in the month of the statement',
        issue_invalid_time: '{date}: invalid time ({detail})',
        issue_end_not_after_start: '{date}: end is not after start ({detail})',
        issue_overlap: '{date}: bookings overlap',
        issue_duplicate_month: 'Several files for the same month ({detail})',
        issue_overlaps_existing: '{date}: overlaps an entry you typed in',
        issue_invalid_quote: 'Invalid quota ({detail})',
        issue_non_working_day: '{date}: booking on a weekend or public holiday',
        issue_long_day: '{date}: more than 10 hours net ({detail} h)',
        issue_replaces_history: 'Replaces the existing month in the history',
        issue_has_manual_entries: '{detail} entries of this month that you typed in are kept and counted',
        issue_needs_confirmation: 'Warnings not confirmed',
        actual_remote_quota: 'Actual RQ',
        delete_all: 'Delete All Entries',
        confirm_delete_all: 'WARNING: Do you really want to delete ALL entries? The flextime monitor is reset as well (until the next time statement). A backup will be created automatically.',
        backup_created: 'Backup created',
        delete_month: 'Delete Month',
        confirm_delete_month: 'Do you really want to delete this month from the history?',
        view_current_month: '→ Current Month',
        clear_all_history: 'Clear All History',
        show_month: 'Show month:', restore: 'Restore',
        confirm_restore: 'Restore backup? The current data will be replaced.',
        final_report: 'Final Report', print: 'Print', close: 'Close',
        report_empty: 'No closed months yet.',
        report_overall: 'Total', report_quarter_incomplete: 'incomplete', report_months: 'months',
        report_months_over: 'months over limit', report_limit: 'Limit', report_quota: 'Quota',
        rating_good: 'Good: within the limit', rating_tight: 'Tight (above 90 % of the limit)',
        rating_exceeded: 'Exceeded', over_quota_hint: 'Remote limit exceeded',
        report_rule: 'Rating per quarter: up to 90 % of the remote limit good, up to 100 % tight, above that exceeded.',
        flex_title: 'Flextime trend', flex_chart_empty: 'No flextime data yet. Load time statements to see the trend.',
        flex_legend_total: 'Balance at month end', flex_legend_change: 'Change during the month', flex_gap_note: 'Dashed: months without a statement',
        flex_latest: 'Current', flex_min: 'Lowest', flex_max: 'Highest', flex_quarter_end: 'Flextime at quarter end',
        flex_short: 'Flex', flex_chart_label: 'Flextime balance per month in hours', err_flex: 'Error loading flextime: ',
        flex_band_yellow: 'Yellow: 35 to 40 h or below −40 h', flex_band_red: 'Red: above 40 h or below −60 h',
        flex_status_label: 'Status', flex_status_ok: 'In the green zone', flex_status_yellow_pos: 'Yellow: above 35 h (close)',
        flex_status_red_pos: 'Red: above 40 h (limit)', flex_status_yellow_neg: 'Yellow: below −40 h', flex_status_red_neg: 'Red: below −60 h',
        flex_advice_title: 'Recommendations', flex_advice_as_of: 'Based on: balance {balance} at the end of {month}. Goal: below {target} h.',
        flex_month_title: 'Month analysis', flex_month_pick: 'Month',
        advice_prio_high: 'Urgent', advice_prio_medium: 'Recommended', advice_prio_info: 'Note',
        advice_none: 'No flextime data for recommendations.',
        advice_cap_cut: 'The balance is above {limit} h. Hours above {limit} h are cut off at the end of the month ({over} h are lost).',
        advice_reduce: 'The balance of {balance} h is {over} h above the limit of {limit} h. At the end of the month it must be at most {limit} h. Goal: below {target} h, so reduce {need} h.',
        advice_near_limit: 'The balance of {balance} h is only {to_limit} h below the limit of {limit} h. A buffer down to {target} h would be safer (reduce {need} h).',
        advice_flex_days: 'Take flextime days: {days} days of {soll} h (full days: {full_days}, plus {rest} h).',
        advice_shorter_days: 'Or finish earlier: {per_day} h per day on each of the {workdays} working days until {until}.',
        advice_approval: 'If the balance is above {limit} h, you must inform your supervisor (team leader or head of department).',
        advice_trend_up: 'The balance grows by {trend} h per month on average. Without counter-measures the limit of {limit} h is reached in about {months} months.',
        advice_trend_up_over: 'The balance grows by {trend} h per month on average and keeps rising without counter-measures.',
        advice_long_days: 'Days with more than {limit} h last month: {n}. Check the end of the day and breaks, avoid such days.',
        advice_daily_surplus: 'On average {avg_over} h more than the target of {soll} h per day, about {per_month} h per month.',
        advice_weekend_work: 'Entries on a weekend or holiday: {n}. They need prior approval.',
        advice_outside_window: 'Days with work before 06:00 or after 20:00: {n}. These hours do not count towards flextime.',
        advice_build_up: 'The balance is negative ({balance} h). To compensate, work {need} h more or check wrong bookings.',
        advice_check_missing: 'The balance of {balance} h is strongly negative. Working hours may be missing: check the bookings (you can change them yourself up to six weeks back).',
        advice_on_track: 'The balance of {balance} h is in the green zone. No action needed.',
        fm_balance_start: 'Balance at start of month', fm_balance_end: 'Balance at end of month', fm_change_sap: 'Change (statement)',
        fm_change_calc: 'Net minus target (daily entries)', fm_difference: 'Difference', fm_avg_day: 'Avg net per working day',
        fm_avg_times: 'Avg start / end', fm_longest: 'Longest day', fm_long_days: 'Days above 10 h', fm_outside: 'Before 06:00 / after 20:00',
        fm_non_working: 'Weekend / holiday', fm_missing: 'Working days without an entry',
        fm_diff_hint: 'The difference comes from days without an entry (leave, flextime day, absence) and the rounding of the statement.',
        fm_col_soll: 'Target', fm_weeks: 'Weeks', fm_days: 'Days', fm_week: 'Wk', fm_col_date: 'Date', fm_col_time: 'Time', fm_col_net: 'Net', fm_col_delta: 'Δ target',
        fm_col_balance: 'Balance', fm_col_flags: 'Note', fm_flag_no_entry: 'no entry', fm_flag_long_day: 'over 10 h',
        fm_flag_early: 'before 06:00', fm_flag_late: 'after 20:00', fm_flag_non_working_day: 'weekend/holiday',
        fm_no_data: 'There are no daily entries left for this month (for example after "close month"). The figures of the statement apply.', fm_incomplete: 'The month is still running: the target only counts until today.',
        confirm_clear_all_history: 'WARNING: Do you really want to clear the COMPLETE history? All months and entries will be deleted and reset to the current month.',
        shutdown_server: 'Shutdown Server',
        confirm_shutdown: 'Do you really want to shutdown the server? The app will close.',
        shutdown_success: 'Server is shutting down...'
    }
};

function currentLang(){ return (trackerState && trackerState.language) || 'de'; }
function t(key){ const lang=currentLang(); return (translations[lang] && translations[lang][key]) || key; }

function locale(){ return currentLang()==='de' ? 'de-DE' : 'en-GB'; }

function updateUILanguage(){
    document.documentElement.lang = currentLang();
    document.querySelectorAll('[data-i18n]').forEach(el => {
        const key = el.getAttribute('data-i18n');
        if (key) el.textContent = t(key);
    });
    document.querySelectorAll('[data-i18n-aria]').forEach(el => el.setAttribute('aria-label', t(el.getAttribute('data-i18n-aria'))));
    document.querySelectorAll('[data-i18n-title]').forEach(el => el.setAttribute('title', t(el.getAttribute('data-i18n-title'))));
    document.querySelectorAll('[data-i18n-placeholder]').forEach(el => el.setAttribute('placeholder', t(el.getAttribute('data-i18n-placeholder'))));
    document.querySelectorAll('[data-i18n-alt]').forEach(el => el.setAttribute('alt', t(el.getAttribute('data-i18n-alt'))));
    const btn = document.getElementById('lang-toggle');
    if (btn) btn.textContent = currentLang()==='de' ? '🇬🇧' : '🇩🇪';
    if (!editingEntryId) { const sb = document.getElementById('submit-btn'); if (sb) sb.textContent = t('log_worktime'); }
    syncViewSelectors(true);
}

// Month names are stored in German; show them in the language of the UI.
function monthLabel(name){
    const n = MONTH_NUMBERS[name];
    return n ? new Intl.DateTimeFormat(locale(), {month: 'long'}).format(new Date(2000, n - 1, 1)) : name;
}
function dateLabel(iso){
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || '');
    if (!m) return iso || '';
    return new Intl.DateTimeFormat(locale(), {weekday: 'short', day: '2-digit', month: '2-digit', year: 'numeric'}).format(new Date(+m[1], +m[2] - 1, +m[3]));
}

async function toggleLanguage(){
    const newLang = currentLang()==='de' ? 'en' : 'de';
    try{
        const res = await fetch('/api/language', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({language:newLang})});
        const result = await res.json();
        if(result.success){
            trackerState = result.state;
            updateUILanguage();
            updateUI();
        }
    }catch(e){ showMessage(t('err_toggle'), 'error'); }
}

async function loadState() {
    const res = await fetch('/api/state');
    trackerState = await res.json();
    applyDarkMode();
    updateUILanguage();
    updateUI();
}

// Theme: the stored setting wins (dark_mode=true, or light chosen explicitly by this user);
// without any choice the system setting (prefers-color-scheme) decides.
function themeChosen(){ try { return localStorage.getItem('rw-theme-chosen') === '1'; } catch (e) { return false; } }
function isDarkTheme(){
    if (trackerState && trackerState.dark_mode) return true;
    if (themeChosen()) return false;
    return !!(window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches);
}
function applyDarkMode() {
    const dark = isDarkTheme();
    const root = document.documentElement;
    root.classList.toggle('dark-mode', dark);
    root.classList.toggle('light-mode', !dark);
    const btn = document.getElementById('dark-toggle');
    if (btn) btn.setAttribute('aria-pressed', dark ? 'true' : 'false');
    const icon = document.getElementById('dark-icon');
    if (icon) icon.textContent = dark ? '☀️' : '🌙';
}

async function toggleDarkMode() {
    const newDarkMode = !isDarkTheme();
    try { localStorage.setItem('rw-theme-chosen', '1'); } catch (e) { }
    try {
        const res = await fetch('/api/darkmode', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({darkMode: newDarkMode})});
        const result = await res.json();
        if (result.success) {
            trackerState = result.state;
            applyDarkMode();
            showMessage(result.message, 'info');
        }
    } catch (e) {
        showMessage(t('err_toggle'), 'error');
    }
}

// Toasts: fixed at the bottom, announced to screen readers, with a close button.
// Errors stay for 10 s (others 5 s). While a dialog is open the toast is shown inside it (the page behind is inert).
function showMessage(message, type = 'success', duration) {
    const open = document.querySelector('dialog[open] .toast-region');
    const region = open || document.getElementById('toast-region');
    if (!region) return;
    const toast = document.createElement('div');
    const isError = type === 'error';
    toast.className = `toast toast-${colorFor(type)}`;
    toast.setAttribute('role', isError ? 'alert' : 'status');
    toast.setAttribute('aria-live', isError ? 'assertive' : 'polite');
    const text = document.createElement('span');
    text.className = 'flex-1';
    text.textContent = message;
    const close = document.createElement('button');
    close.type = 'button';
    close.setAttribute('aria-label', t('toast_close'));
    close.textContent = '×';
    toast.append(text, close);
    const remove = () => { if (toast.parentNode) toast.parentNode.removeChild(toast); };
    close.addEventListener('click', remove);
    while (region.children.length >= 3) region.removeChild(region.firstChild);
    region.appendChild(toast);
    setTimeout(remove, duration || (isError ? 10000 : 5000));
}
function colorFor(type){ return ({success: 'success', error: 'error', warning: 'warning', info: 'info'})[type] || 'info'; }

// Native <dialog> helpers: showModal() gives Escape, a focus trap and an inert page; the focus goes back to the opener.
const dialogOpeners = new WeakMap();
function openDialog(id){
    const d = document.getElementById(id);
    if (!d || d.open) return;
    dialogOpeners.set(d, document.activeElement);
    d.showModal();
}
function restoreFocus(d){
    const el = dialogOpeners.get(d);
    if (el && el.isConnected && typeof el.focus === 'function') el.focus();
}
document.addEventListener('close', ev => { if (ev.target && ev.target.tagName === 'DIALOG') restoreFocus(ev.target); }, true);

// Replacement for window.confirm(): resolves to true (confirm) or false (cancel, Escape).
function confirmDialog(message, danger = true){
    return new Promise(resolve => {
        const d = document.getElementById('confirm-dialog');
        document.getElementById('confirm-text').textContent = message;
        const ok = document.getElementById('confirm-ok');
        const cancel = document.getElementById('confirm-cancel');
        ok.className = 'btn ' + (danger ? 'btn-error' : 'btn-primary');
        let result = false;
        const finish = () => { ok.onclick = cancel.onclick = null; d.removeEventListener('close', finish); resolve(result); };
        ok.onclick = () => { result = true; d.close(); };
        cancel.onclick = () => { result = false; d.close(); };
        d.addEventListener('close', finish);
        dialogOpeners.set(d, document.activeElement);
        d.showModal();
        cancel.focus();
    });
}

// Loading state for a button: disabled, aria-busy and a spinner while the work runs.
async function withBusy(btn, work){
    if (!btn) return work();
    const html = btn.innerHTML;
    btn.disabled = true;
    btn.setAttribute('aria-busy', 'true');
    const sp = document.createElement('span');
    sp.className = 'spinner';
    sp.setAttribute('aria-hidden', 'true');
    btn.prepend(sp);
    try { return await work(); }
    finally { btn.disabled = false; btn.removeAttribute('aria-busy'); btn.innerHTML = html; }
}

function handleBackupClick(link){
    showMessage(t('backup_running'), 'info');
    link.setAttribute('aria-busy', 'true');
    setTimeout(() => link.removeAttribute('aria-busy'), 1500);
}
// The "⋮" menu (and any other <details class="menu">): closes on a click outside, on Escape and after a choice.
document.addEventListener('click', ev => {
    document.querySelectorAll('details.menu[open]').forEach(menu => {
        if (!menu.contains(ev.target) || (ev.target.closest('.menu-panel') && ev.target.closest('button, a'))) menu.open = false;
    });
    const side = document.getElementById('sidebar');
    if (side && side.classList.contains('open') && !side.contains(ev.target)) toggleNav(false);
});
document.addEventListener('keydown', ev => {
    if (ev.key !== 'Escape') return;
    document.querySelectorAll('details.menu[open]').forEach(menu => { menu.open = false; menu.querySelector('summary').focus(); });
    const side = document.getElementById('sidebar');
    if (side && side.classList.contains('open')) { toggleNav(false); document.getElementById('nav-toggle').focus(); }
});

async function handlePdfUpload() {
    const fileInput = document.getElementById('pdf-file-input');
    if (!fileInput.files.length) {
        showMessage(t('err_pdf_pick'), 'error');
        return;
    }

    // Start every analysis from a clean slate. Otherwise a failed analysis would leave the
    // sessions of the PREVIOUS statement (and the import button) in place, and clicking
    // "Importieren" would load the old statement again instead of the new one.
    extractedPdfSessions = [];
    extractedFlexBalance = null;
    extractedStatementCheck = null;
    document.getElementById('pdf-import-btn').style.display = 'none';
    document.getElementById('pdf-analysis-result').style.display = 'none';
    document.getElementById('pdf-checks').innerHTML = '';

    const formData = new FormData();
    formData.append('file', fileInput.files[0]);

    const analyzeBtn = document.getElementById('pdf-analyze-btn');
    try {
      await withBusy(analyzeBtn, async () => {
        const res = await fetch('/api/pdf/analyze', {method: 'POST', body: formData});
        const result = await res.json();

        if (result.success) {
            extractedPdfSessions = result.sessions;
            extractedFlexBalance = result.flex_balance || null;
            const st = result.structure || {};
            extractedStatementCheck = (result.day_info || result.messages) ? {
                day_info: result.day_info || [], messages: result.messages || [],
                year: st.year, month: st.month, key_date: result.key_date || null} : null;
            displayPdfSessions(result.sessions);
            document.getElementById('pdf-checks').innerHTML = checkListHtml(result.checks || []);
            document.getElementById('pdf-import-btn').style.display = 'block';
            showMessage(result.message, 'success');
        } else {
            showMessage(result.message, 'error');
        }
      });
    } catch (e) {
        showMessage(t('err_pdf_upload') + e, 'error');
    }
}

function displayPdfSessions(sessions) {
    const list = document.getElementById('pdf-sessions-list');
    document.getElementById('pdf-analysis-result').style.display = 'block';

    if (sessions.length === 0) {
        list.innerHTML = '<li>' + escapeHtml(t('no_periods')) + '</li>';
        return;
    }

    list.innerHTML = sessions.map(s => `
        <li class="pl-3" style="border-left: 4px solid var(--primary)">
            <strong>${escapeHtml(s.date)}</strong>: ${escapeHtml(s.start_time)} - ${escapeHtml(s.end_time)}
            ${s.is_remote ? ' <span class="badge badge-remote">Remote</span>' : ''}
        </li>
    `).join('');
}

async function handlePdfImport() {
    if (!extractedPdfSessions.length && !extractedStatementCheck) {
        showMessage(t('err_no_sessions'), 'error');
        return;
    }

    try {
      await withBusy(document.getElementById('pdf-import-btn'), async () => {
        const res = await fetch('/api/pdf/import', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(Object.assign({sessions: extractedPdfSessions, flex_balance: extractedFlexBalance},
                                               extractedStatementCheck || {}))
        });
        const result = await res.json();

        if (result.success) {
            trackerState = result.state;
            updateUI();
            closePdfModal();
            showMessage(result.message, 'success');
        } else {
            showMessage(result.message, 'error');
        }
      });
    } catch (e) {
        showMessage(t('err_import') + e, 'error');
    }
}

function closePdfModal() {
    { const dlg = document.getElementById('pdf-import-modal'); if (dlg.open) dlg.close(); }
    document.getElementById('pdf-file-input').value = '';
    document.getElementById('pdf-analysis-result').style.display = 'none';
    document.getElementById('pdf-import-btn').style.display = 'none';
    extractedPdfSessions = [];
    extractedFlexBalance = null;
    extractedStatementCheck = null;
    document.getElementById('pdf-checks').innerHTML = '';
}

// ---- Statement check (services/statement_check.py) ---------------------------------------------
function findingText(f){ return (currentLang() === 'en' ? f.text_en : f.text_de) || f.code; }
function findingIcon(f){ return f.acknowledged ? '✓' : (f.level === 'red' ? '⛔' : '⚠'); }

function statementChecks(){
    const c = trackerState && trackerState.statement_checks;
    return c && typeof c === 'object' && !Array.isArray(c) ? c : {};
}

// The findings of one month, each with `acknowledged`.
function monthFindings(year, month){
    const m = statementChecks()[`${year}-${String(month).padStart(2, '0')}`];
    if (!m || !Array.isArray(m.findings)) return [];
    const acked = new Set(m.acknowledged || []);
    return m.findings.map(f => Object.assign({}, f, {acknowledged: acked.has(f.date + '|' + f.code)}));
}

// Dates with a red finding that was not marked as checked (all months).
function openRedDays(){
    const days = new Set();
    Object.values(statementChecks()).forEach(m => {
        const acked = new Set((m && m.acknowledged) || []);
        ((m && m.findings) || []).forEach(f => { if (f.level === 'red' && !acked.has(f.date + '|' + f.code)) days.add(f.date); });
    });
    return [...days].sort();
}

// The list in the import dialogs: "3 Tage unvollständig" with date and reason.
function checkListHtml(findings){
    if (!findings || !findings.length) return '';
    const redDays = new Set(findings.filter(f => f.level === 'red').map(f => f.date));
    const head = redDays.size ? tp('chk_incomplete_days', {n: redDays.size}) : tp('chk_hints', {n: findings.length});
    const items = findings.map(f => `<li class="chk-reason" data-level="${escapeHtml(f.level)}" data-check="${escapeHtml(f.code)}" data-check-date="${escapeHtml(f.date)}">
            <span aria-hidden="true">${findingIcon(f)}</span> <strong>${escapeHtml(dateLabel(f.date))}</strong>: ${escapeHtml(findingText(f))}</li>`).join('');
    return `<div class="chk-box${redDays.size ? '' : ' chk-box-yellow'} mt-2" data-checks role="status">
        <p class="font-bold" data-checks-head>${escapeHtml(head)}</p>
        <ul class="text-sm mt-1">${items}</ul>
        <p class="text-xs muted mt-1">${escapeHtml(t('chk_only_warning'))}</p></div>`;
}

// Level of a flagged day for its border: red/yellow while open, grey when everything was checked.
function dayCheckLevel(findings){
    const open = findings.filter(f => !f.acknowledged);
    if (open.some(f => f.level === 'red')) return 'red';
    return open.length ? 'yellow' : 'acked';
}

function dayCheckHtml(findings){
    return `<ul class="mt-1" data-day-checks>${findings.map(f => `
        <li class="chk-reason${f.acknowledged ? ' chk-done' : ''}" data-check="${escapeHtml(f.code)}" data-acknowledged="${f.acknowledged}">
            <span aria-hidden="true">${findingIcon(f)}</span>
            <span class="chk-text text-sm">${escapeHtml(findingText(f))}${f.acknowledged ? ' (' + escapeHtml(t('chk_acked')) + ')' : ''}</span>
            <button type="button" class="btn btn-outline btn-sm" onclick="handleCheckAck('${escapeHtml(f.date)}', '${escapeHtml(f.code)}', ${!f.acknowledged})"
                aria-label="${escapeHtml((f.acknowledged ? t('chk_unack') : t('chk_ack_aria')) + ': ' + dateLabel(f.date) + ' ' + findingText(f))}">${escapeHtml(t(f.acknowledged ? 'chk_unack' : 'chk_ack'))}</button>
        </li>`).join('')}</ul>`;
}

async function handleCheckAck(date, code, acknowledged){
    try {
        const res = await fetch(acknowledged ? '/api/statement_check/ack' : '/api/statement_check/unack', {
            method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({date, code})});
        const result = await res.json();
        if (result.success) { trackerState = result.state; updateUI(); }
        else showMessage(t('chk_err') + result.message, 'error');
    } catch (e) {
        showMessage(t('chk_err') + e, 'error');
    }
}

// ---- Import of several time statements at once -------------------------------------------------
let batchReports = [];

function issueText(issue){
    return t('issue_' + issue.code)
        .replace('{date}', issue.date ? dateLabel(issue.date) : '')
        .replace('{detail}', issue.detail === undefined || issue.detail === null ? '' : issue.detail);
}

function batchCard(r, i){
    const selectable = r.status !== 'error';
    const color = {ok: '--success', warning: '--warning', error: '--error'}[r.status];
    const badge = {ok: 'rating-good', warning: 'rating-tight', error: 'rating-exceeded'}[r.status];
    const title = r.key ? `${escapeHtml(monthLabel(r.month_name))} ${r.year}` : escapeHtml(r.filename);
    const s = r.summary || {};
    const summary = s.days !== undefined
        ? t('batch_summary').replace('{days}', s.days).replace('{net}', nf(s.net_hours, 2)).replace('{remote}', nf(s.remote_hours, 2))
        : '';
    const issues = r.errors.map(e => `<li class="warn-text">✖ ${escapeHtml(issueText(e))}</li>`)
        .concat(r.warnings.map(w => `<li class="edit-hint">⚠ ${escapeHtml(issueText(w))}</li>`)).join('');
    const quote = r.target === 'history' && selectable ? `
        <div class="mt-2">
            <label for="batch-quote-${i}" class="field-label">${escapeHtml(t('batch_quote'))}</label>
            <input type="number" step="any" id="batch-quote-${i}" class="field" value="${Number(r.quote)}" style="max-width:10rem">
        </div>` : '';
    return `
        <div class="tile" style="border-left:4px solid var(${color})">
            <div class="flex flex-wrap items-center justify-between gap-2">
                <strong>${title}</strong>
                <span class="badge ${badge}">${escapeHtml(t('batch_status_' + r.status))}</span>
            </div>
            <p class="text-xs muted">${escapeHtml(r.filename)}${r.target ? ' · ' + escapeHtml(t('batch_target_' + r.target)) : ''}</p>
            ${summary ? `<p class="text-sm">${escapeHtml(summary)}</p>` : ''}
            ${issues ? `<ul class="text-sm mt-2">${issues}</ul>` : ''}
            ${checkListHtml(r.checks || [])}
            ${quote}
            <label class="text-sm font-semibold mt-2 block">
                <input type="checkbox" id="batch-sel-${i}" ${r.status === 'ok' ? 'checked' : ''} ${selectable ? '' : 'disabled'} onchange="updateBatchImportButton()">
                ${escapeHtml(t(r.status === 'warning' ? 'batch_select_warning' : 'batch_select'))}
            </label>
        </div>`;
}

function selectedBatchIndexes(){
    return batchReports.map((r, i) => i).filter(i => {
        const cb = document.getElementById('batch-sel-' + i);
        return cb && !cb.disabled && cb.checked;
    });
}

function updateBatchImportButton(){
    const btn = document.getElementById('batch-import-btn');
    const n = selectedBatchIndexes().length;
    btn.textContent = `${t('batch_do_import')} (${n})`;
    btn.disabled = n === 0;
    btn.style.display = batchReports.length ? 'block' : 'none';
}

function resetBatchModal(){
    batchReports = [];
    document.getElementById('batch-reports').innerHTML = '';
    document.getElementById('batch-import-btn').style.display = 'none';
    document.getElementById('batch-file-input').value = '';
}

function closeBatchModal(){
    const dlg = document.getElementById('batch-import-modal');
    if (dlg.open) dlg.close();
    resetBatchModal();
}

async function handleBatchAnalyze(){
    const input = document.getElementById('batch-file-input');
    if (!input.files.length) { showMessage(t('batch_pick'), 'error'); return; }
    batchReports = [];
    document.getElementById('batch-reports').innerHTML = '';
    document.getElementById('batch-import-btn').style.display = 'none';

    const formData = new FormData();
    for (const file of input.files) formData.append('files', file);
    try {
        await withBusy(document.getElementById('batch-analyze-btn'), async () => {
            const res = await fetch('/api/pdf/batch/analyze', {method: 'POST', body: formData});
            const result = await res.json();
            if (result.success) {
                batchReports = result.reports;
                document.getElementById('batch-reports').innerHTML = batchReports.map(batchCard).join('');
                updateBatchImportButton();
            } else {
                showMessage(result.message, 'error');
            }
        });
    } catch (e) {
        showMessage(t('err_pdf_upload') + e, 'error');
    }
}

function renderBatchResults(results){
    document.getElementById('batch-reports').innerHTML = results.map(r => {
        const ok = r.status === 'imported';
        const [year, month] = (r.key || '').split('-');
        const names = Object.keys(MONTH_NUMBERS);
        const title = r.key ? `${escapeHtml(monthLabel(names[Number(month) - 1]))} ${year}` : escapeHtml(r.filename || '');
        const reasons = ok ? '' : `<ul class="text-sm mt-2">${r.codes.map(c => `<li class="warn-text">✖ ${escapeHtml(issueText({code: c}))}</li>`).join('')}</ul>`;
        return `
            <div class="tile" style="border-left:4px solid var(${ok ? '--success' : '--error'})">
                <div class="flex flex-wrap items-center justify-between gap-2">
                    <strong>${title}</strong>
                    <span class="badge ${ok ? 'rating-good' : 'rating-exceeded'}">${escapeHtml(t(ok ? 'batch_result_imported' : 'batch_result_rejected'))}</span>
                </div>
                ${ok ? `<p class="text-xs muted">${escapeHtml(t('batch_target_' + r.target))}</p>` : reasons}
            </div>`;
    }).join('');
    batchReports = [];
    document.getElementById('batch-import-btn').style.display = 'none';
    document.getElementById('batch-file-input').value = '';
}

async function handleBatchImport(){
    const months = selectedBatchIndexes().map(i => {
        const r = batchReports[i];
        const month = {year: r.year, month: r.month, filename: r.filename, sessions: r.sessions,
                       flex_balance: r.flex_balance, confirmed: true,
                       day_info: r.day_info || [], messages: r.messages || [], key_date: r.key_date || null};
        const quote = document.getElementById('batch-quote-' + i);
        if (quote && quote.value !== '') month.quote = Number(quote.value);
        return month;
    });
    if (!months.length) { showMessage(t('batch_nothing_selected'), 'error'); return; }
    try {
        await withBusy(document.getElementById('batch-import-btn'), async () => {
            const res = await fetch('/api/pdf/batch/import', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({months})
            });
            const result = await res.json();
            if (result.success) {
                trackerState = result.state;
                updateUI();
                renderBatchResults(result.results);
                showMessage(result.message, result.rejected_count ? 'warning' : 'success');
            } else {
                showMessage(result.message, 'error');
            }
        });
    } catch (e) {
        showMessage(t('err_import') + e, 'error');
    }
}

const LOCATION_KEY = 'rw_last_location';

// Where an entry was worked; older entries carry no location, so it follows from their hours.
function entryLocation(rec) {
    if (rec.location === 'remote' || rec.location === 'office' || rec.location === 'mixed') return rec.location;
    const remote = Number(rec.remoteStundenHeute) || 0, total = Number(rec.totalStundenHeute) || 0;
    if (remote <= 0.005) return total > 0.005 ? 'office' : 'remote';
    return Math.abs(remote - total) <= 0.005 ? 'remote' : 'mixed';
}

function onLocationChange() {
    const mixed = document.getElementById('input-location').value === 'mixed';
    document.getElementById('remote-hours-field').classList.toggle('hidden', !mixed);
    if (!mixed) document.getElementById('input-remote').value = '';
}

// Remote hours for the form: decimal when they are whole hundredths ('4,25'), else 'H:MM:SS' so no second is lost.
// Hours that are no whole number of seconds (typed earlier as '4,123456') stay as stored, so saving unchanged keeps them.
function hoursInputText(h) {
    const exact = Number(h) * 3600, seconds = hoursToSeconds(h);
    if (!Number.isFinite(exact) || Math.abs(exact - Math.round(exact)) > 1e-6) return String(h);
    return seconds % 36 === 0 ? centiText(seconds / 36) : durationText(seconds);
}

// A break for the form: minutes as stored ('30', '45.5' from older entries), with whole seconds 'MM:SS' ('45:30').
function pauseInputText(minutes) {
    const exact = Number(minutes) * 60, seconds = Math.round(exact);
    if (!Number.isFinite(exact) || Math.abs(exact - seconds) > 1e-6 || seconds % 60 === 0) return String(minutes);
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
}

function setLocation(location, remoteHours) {
    document.getElementById('input-location').value = location;
    onLocationChange();
    if (location === 'mixed') document.getElementById('input-remote').value = remoteHours == null ? '' : hoursInputText(remoteHours);
}

function restoreLastLocation() {
    let last = null;
    try { last = localStorage.getItem(LOCATION_KEY); } catch (e) { /* storage blocked */ }
    setLocation(['remote', 'office', 'mixed'].includes(last) ? last : 'remote');
}

async function handleProtokoll() {
    const location = document.getElementById('input-location').value;
    const remoteInput = document.getElementById('input-remote').value.trim();
    const data = {
        datum: document.getElementById('input-date').value,
        start: document.getElementById('input-start').value,
        end: document.getElementById('input-end').value,
        pause: document.getElementById('input-pause').value,
        location: location,
        remote: location === 'mixed' ? remoteInput : ''
    };

    if (!data.datum || !data.start || !data.end) {
        showMessage(t('fill_required'), 'error');
        return;
    }
    if (data.remote !== '' && hoursInputSeconds(data.remote) === null) {     // same rule as the server
        showMessage(t('invalid_remote'), 'error');
        return;
    }

    const flexAfter = flexAfterForm();
    const flexBefore = flexMonitor() ? flexMonitor().current : null;
    if (flexAfter && centiHours(flexAfter.after) > centiHours(flexAfter.limit) && flexAfter.after > flexAfter.before + 0.004
        && !(await confirmDialog(tp('fmon_confirm_over', {balance: signedHours(flexAfter.after), limit: flexAfter.limit}), false))) {
        return;
    }

    try {
        const isEditing = !!editingEntryId;
        const url = isEditing ? `/api/update/${editingEntryId}` : '/api/protokoll';
        const method = isEditing ? 'PUT' : 'POST';
        const res = await fetch(url, {method, headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)});
        const result = await res.json();

        if (result.success) {
            trackerState = result.state;
            updateUI();
            if (!isEditing) { try { localStorage.setItem(LOCATION_KEY, location); } catch (e) { /* storage blocked */ } }
            closeEntryDialog();
            showMessage(result.message + flexSavedNote(flexBefore, flexAfter), 'success');
        } else {
            showMessage(result.message, 'error');
        }
    } catch (e) {
        showMessage(t('err_save'), 'error');
    }
}

// " | Gleitzeit ±0.00h (8.00 h eingetragen, Soll 8.00 h) → +20.00h" after a change, '' without a monitor.
function flexSavedNote(before, preview) {
    const m = flexMonitor();
    if (!m || before === null || before === undefined) return '';
    const change = m.current - before;
    const reason = preview ? ` (${flexReason(preview)})` : '';
    return ' | ' + tp('fmon_saved', {change: signedDelta(change), balance: signedHours(m.current)}) + reason;
}

async function handleDelete(entryId) {
    if (!(await confirmDialog(t('confirm_delete')))) return;
    const flexBefore = flexMonitor() ? flexMonitor().current : null;
    try {
        const res = await fetch(`/api/delete/${entryId}`, {method: 'DELETE'});
        const result = await res.json();
        if (result.success) {
            trackerState = result.state;
            updateUI();
            showMessage(result.message + flexSavedNote(flexBefore, null), 'success');
        } else {
            showMessage(result.message, 'error');
        }
    } catch (e) {
        showMessage(t('err_delete'), 'error');
    }
}

function setEditMode(rec){
    editingEntryId = rec.id;
    document.getElementById('input-date').value = rec.datum || '';
    document.getElementById('input-start').value = rec.startTime || '';
    document.getElementById('input-end').value = rec.endTime || '';
    document.getElementById('input-pause').value = pauseInputText(rec.pauseMinutes ?? 0);

    setLocation(entryLocation(rec), rec.remoteStundenHeute);
    updateFlexPreview();

    document.getElementById('submit-btn').textContent = t('update_entry');
    document.getElementById('edit-mode-hint').classList.remove('hidden');
    openDialog('entry-modal');
}

function locationBadge(rec) {
    const loc = entryLocation(rec);
    if (loc === 'remote') return `<span class="badge badge-remote">🏠 ${t('remote_word')}</span>`;
    if (loc === 'office') return `<span class="badge badge-info">🏢 ${t('badge_office')}</span>`;
    return `<span class="badge badge-info">🏠🏢 ${t('badge_mixed')}</span>`;
}

function cancelEdit(){
    editingEntryId = null;
    document.getElementById('submit-btn').textContent = t('log_worktime');
    document.getElementById('edit-mode-hint').classList.add('hidden');
    restoreLastLocation();
    updateFlexPreview();
}

// The entry form lives in a dialog: "Eintrag hinzufügen" opens it empty (optionally for a given day), "Ändern" filled.
function openEntryDialog(datum){
    if (editingEntryId) cancelEdit();
    const date = document.getElementById('input-date');
    date.value = datum || date.value || localToday();
    updateFlexPreview();
    openDialog('entry-modal');
}
function closeEntryDialog(){
    const d = document.getElementById('entry-modal');
    if (d && d.open) d.close();
    else onEntryDialogClose();
}
function onEntryDialogClose(){
    if (editingEntryId) cancelEdit();
}

function findRecordById(id){
    const dr = (trackerState && trackerState.daily_records) || {};
    for (const v of Object.values(dr)){
        const arr = Array.isArray(v) ? v : (v && typeof v==='object' ? [v] : []);
        for (const r of arr){ if (r && r.id === id) return r; }
    }
    return null;
}

function handleEdit(id){
    const rec = findRecordById(id);
    if (!rec){ showMessage(t('err_not_found'), 'error'); return; }
    setEditMode(rec);
}

async function handleQuoteUpdate() {
    const quote = document.getElementById('input-quote').value;
    try {
        const res = await fetch('/api/quote', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({quote: quote})});
        const result = await res.json();
        if (result.success) {
            trackerState = result.state;
            updateUI();
            showMessage(result.message, 'success');
        } else {
            showMessage(result.message, 'error');
        }
    } catch (e) {
        showMessage(t('err_generic'), 'error');
    }
}

async function handleSollstundenUpdate() {
    const sollStunden = document.getElementById('input-sollstunden').value;
    try {
        const res = await fetch('/api/sollstunden', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({sollStunden: sollStunden})});
        const result = await res.json();
        if (result.success) {
            trackerState = result.state;
            updateUI();
            showMessage(result.message, 'success');
        } else {
            showMessage(result.message, 'error');
        }
    } catch (e) {
        showMessage(t('err_generic'), 'error');
    }
}

async function handleMonthSwitch() {
    if (!(await confirmDialog(t('confirm_month_switch'), false))) return;
    try {
        const res = await fetch('/api/month/switch', {method: 'POST', headers: {'Content-Type': 'application/json'}});
        const result = await res.json();
        if (result.success) {
            trackerState = result.state;
            updateUI();
            showMessage(result.message, result.quartal_msg ? 'warning' : 'success');
        } else {
            showMessage(result.message || t('err_generic'), 'error');
        }
    } catch (e) {
        showMessage(t('err_month_switch'), 'error');
    }
}

async function handleDeleteAllEntries() {
    if (!(await confirmDialog(t('confirm_delete_all')))) return;

    try {
        // Erst Backup erstellen
        const backupRes = await fetch('/api/backup');
        const backupData = await backupRes.json();

        // Backup als JSON-Datei herunterladen
        const backupBlob = new Blob([JSON.stringify(backupData, null, 2)], {type: 'application/json'});
        const backupUrl = window.URL.createObjectURL(backupBlob);
        const backupLink = document.createElement('a');
        backupLink.href = backupUrl;
        const timestamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, -5);
        backupLink.download = `backup_before_delete_${timestamp}.json`;
        document.body.appendChild(backupLink);
        backupLink.click();
        document.body.removeChild(backupLink);
        window.URL.revokeObjectURL(backupUrl);

        showMessage(t('backup_created') + ': backup_before_delete_' + timestamp + '.json', 'success');

        // Kurz warten damit Benutzer Backup-Bestätigung sieht
        await new Promise(resolve => setTimeout(resolve, 1500));

        // Jetzt alle Einträge löschen
        const deleteRes = await fetch('/api/delete_all_entries', {method: 'POST', headers: {'Content-Type': 'application/json'}});
        const result = await deleteRes.json();

        if (result.success) {
            trackerState = result.state;
            updateUI();
            showMessage(result.message, 'success');
        } else {
            showMessage(result.message, 'error');
        }
    } catch (e) {
        showMessage(t('err_delete_all') + e, 'error');
    }
}

async function handleDeleteMonth(monthName, year) {
    if (!(await confirmDialog(t('confirm_delete_month')))) return;

    try {
        const res = await fetch(`/api/delete_month/${encodeURIComponent(monthName)}/${year}`, {method: 'DELETE'});
        const result = await res.json();

        if (result.success) {
            trackerState = result.state;
            updateUI();
            showMessage(result.message, 'success');
        } else {
            showMessage(result.message, 'error');
        }
    } catch (e) {
        showMessage(t('err_delete_month') + e, 'error');
    }
}

async function handleClearAllHistory() {
    if (!(await confirmDialog(t('confirm_clear_all_history')))) return;

    try {
        // Create backup first
        const backupRes = await fetch('/api/backup');
        const backupData = await backupRes.json();

        // Download backup as JSON file
        const backupBlob = new Blob([JSON.stringify(backupData, null, 2)], {type: 'application/json'});
        const backupUrl = window.URL.createObjectURL(backupBlob);
        const backupLink = document.createElement('a');
        backupLink.href = backupUrl;
        const timestamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, -5);
        backupLink.download = `backup_before_clear_all_${timestamp}.json`;
        document.body.appendChild(backupLink);
        backupLink.click();
        document.body.removeChild(backupLink);
        window.URL.revokeObjectURL(backupUrl);

        showMessage(t('backup_created') + ': backup_before_clear_all_' + timestamp + '.json', 'success');

        // Wait briefly so user sees backup confirmation
        await new Promise(resolve => setTimeout(resolve, 1500));

        // Now clear all history
        const clearRes = await fetch('/api/clear_all_history', {method: 'POST', headers: {'Content-Type': 'application/json'}});
        const result = await clearRes.json();

        if (result.success) {
            trackerState = result.state;
            updateUI();
            showMessage(result.message, 'success');
        } else {
            showMessage(result.message, 'error');
        }
    } catch (e) {
        showMessage(t('err_clear_history') + e, 'error');
    }
}

async function handleShutdown() {
    if (!(await confirmDialog(t('confirm_shutdown'), false))) return;
    try {
        const tokenMeta = document.querySelector('meta[name="rw-shutdown-token"]');
        const res = await fetch('/api/shutdown', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-RW-Token': tokenMeta ? tokenMeta.content : ''
            }
        });
        if (!res.ok) {
            // The server refused (wrong token, not a local request, ...): it is still running.
            showMessage(t('err_shutdown') + res.status + ').', 'error');
            return;
        }
        showMessage(t('shutdown_success'), 'success');
        setTimeout(() => {
            showServerStopped();
        }, 500);
    } catch (e) {
        // No answer at all: the server went away while we were waiting.
        showMessage(t('shutdown_success'), 'success');
        setTimeout(() => {
            showServerStopped();
        }, 500);
    }
}

function showServerStopped() {
    document.body.innerHTML = '<div style="display:flex;align-items:center;justify-content:center;height:100vh;font-family:sans-serif;background:#111827;color:#E6E9EF;"><div style="text-align:center;"><h1></h1><p></p></div></div>';
    document.querySelector('body h1').textContent = t('server_stopped');
    document.querySelector('body p').textContent = t('server_stopped_hint');
}

async function handleViewCurrentMonth() {
    try {
        const response = await fetch('/api/view/current_month', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'}
        });

        const result = await response.json();
        if (result.success) {
            trackerState = result.state;
            updateUI();
            showMessage(result.message);
        } else {
            showMessage(result.message || t('err_generic'), 'error');
        }
    } catch (error) {
        showMessage(t('err_current_month'), 'error');
    }
}

// Progress bar (div role=progressbar): no canvas, so it always fits the width; the label sits OUTSIDE the bar.
function drawRemoteChart() {
    const bar = document.getElementById('remote-chart');
    const fill = document.getElementById('remote-chart-fill');
    const label = document.getElementById('remote-chart-label');
    if (!bar || !fill) return;
    if (!trackerState || !trackerState.current_month_data) return;

    const data = trackerState.current_month_data;
    const maxRemote = parseFloat(data.max_remote_stunden) || 1;
    const istRemote = parseFloat(data.ist_remote_stunden_laufend) || 0;
    const usedRaw = (istRemote / maxRemote) * 100;
    const usedPercentage = Math.min(usedRaw, 100);
    // decided on the shown values (2 decimals), like services/dashboard.quota and final_report.is_over_quota
    const shownRoom = centiHours(maxRemote) - centiHours(istRemote);
    const over = shownRoom < 0;
    const status = over ? 'err' : (shownRoom < 1000 ? 'warn' : 'ok');

    fill.style.width = usedPercentage.toFixed(2) + '%';
    fill.className = 'bar-fill bar-' + status;
    bar.setAttribute('aria-valuenow', usedPercentage.toFixed(2));
    const text = `${nf(istRemote, 2)}h / ${nf(maxRemote, 2)}h (${nf(usedRaw, 2)}%)`;
    bar.setAttribute('aria-valuetext', text);
    if (label) label.textContent = over ? `${text} · ⚠ ${t('over_limit')}` : text;
}

// ── Flextime monitor: balance today, plan for the open days, informing the supervisor ──
function flexKpiClass(status) {
    if (!status || status === 'ok') return 'kpi-ok';
    return status.startsWith('red') ? 'kpi-err' : 'kpi-warn';
}

function shortDate(iso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || '');
    return m ? (currentLang() === 'de' ? `${m[3]}.${m[2]}.` : `${m[3]}/${m[2]}`) : (iso || '');
}

function flexMonitor() {
    const m = trackerState && trackerState.flex_monitor;
    return m && m.available ? m : null;
}

function renderFlexMonitor() {
    const box = document.getElementById('flex-monitor');
    if (!box) return;
    const m = flexMonitor();
    const redDays = openRedDays();
    const incomplete = redDays.length ? `<p class="p-2 rounded-xl mb-3 text-sm rating-exceeded font-bold" role="alert" data-fmon="statement-incomplete">⚠ ${escapeHtml(tp(redDays.length === 1 ? 'fmon_statement_incomplete_one' : 'fmon_statement_incomplete', {n: redDays.length}))}</p>` : '';
    if (!m) { box.innerHTML = incomplete + `<p class="text-sm muted" data-fmon-empty>${escapeHtml(t('fmon_none'))}</p>`; return; }
    const lim = m.limit;
    const notify = m.notify || {};
    const plan = m.plan || {};
    const parts = [incomplete];

    const breakdown = [`${escapeHtml(tp('fmon_statement', {date: shortDate(m.statement.key_date)}))}: ${signedHours(m.statement.total)}`];
    if (m.carried_until) breakdown.push(`${escapeHtml(tp('fmon_carried', {date: shortDate(m.carried_until)}))}: ${signedHours(m.carried)}`);
    if ((m.changes || []).some(c => c.kind === 'after')) breakdown.push(`${t('fmon_since')}: ${signedDelta(m.since_statement)}`);
    if (Math.abs(m.corrections) > 0.004) breakdown.push(`${t('fmon_corrections')}: ${signedHours(m.corrections)}`);
    if (Math.abs(m.flex_days_taken) > 0.004) breakdown.push(`${t('fmon_flex_taken')}: ${signedHours(m.flex_days_taken)}`);
    parts.push(`
        <div class="tile mb-3">
            <p class="text-xs font-semibold muted uppercase">${t('fmon_today')}</p>
            <p class="kpi ${flexKpiClass(m.status)}" data-fmon="current" data-status="${escapeHtml(m.status || '')}">${signedHours(m.current)}</p>
            ${m.over_by > 0 ? `<p class="text-sm warn-text mt-1" data-fmon="over">${escapeHtml(tp('fmon_over_now', {over: nf(m.over_by, 2)}))}</p>` : ''}
        </div>
        <p class="text-sm muted" data-fmon="breakdown">${breakdown.join(' · ')}</p>
        <p class="text-sm font-semibold mb-3">${escapeHtml(tp('fmon_limit_line', {limit: lim}))}</p>`);
    if ((m.changes || []).length) {
        const c2 = 'padding:.2rem .4rem;white-space:nowrap';
        const many = m.changes.length > 5;                                  // a long list starts folded
        parts.push(`<details class="mb-3" data-fmon="changes"${many ? '' : ' open'}><summary class="text-sm font-semibold" style="cursor:pointer">${t('fmon_changes_title')} (${m.changes.length})</summary>
            <div style="overflow-x:auto"><table class="text-sm mt-1" style="border-collapse:collapse"><tbody>${m.changes.map(c => `<tr data-fmon-change="${escapeHtml(c.datum)}">
                <td style="${c2}">${escapeHtml(dateLabel(c.datum))}</td>
                <td style="${c2};text-align:right">${nf(c.net, 2)}h ${t('fmon_entered')}</td>
                <td style="padding:.2rem .4rem">${escapeHtml(c.kind === 'after' ? tp('fmon_basis_soll', {h: nf(c.soll, 2)}) : tp('fmon_basis_credited', {h: nf(c.credited, 2)}))}</td>
                <td style="${c2};text-align:right;font-weight:700;color:var(${c.delta > 0.004 ? '--success' : c.delta < -0.004 ? '--error' : '--muted'})">${signedDelta(c.delta)}</td></tr>`).join('')}
            </tbody></table></div></details>`);
    }

    // informing the supervisor: as soon as the balance really is above the limit
    if (notify.required) {
        parts.push(`<div class="p-3 rounded-xl mb-3 rating-exceeded" role="alert" data-fmon="must-inform">
            <p class="font-bold">⚠ ${escapeHtml(tp('fmon_must', {limit: lim, over: nf(m.over_by, 2)}))}</p></div>`);
    }
    if (m.cap_info) {
        const c = m.cap_info;
        const text = tp('fmon_cap_now', {cap: m.cap, over: nf(c.over_now, 2)});
        parts.push(`<div class="p-3 rounded-xl mb-3 rating-exceeded" role="alert" data-fmon="cap"><p class="font-bold">⚠ ${escapeHtml(text)}</p></div>`);
    }
    if (m.negative) {
        const n = m.negative, red = n.status === 'red_neg';
        let text = tp(red ? 'fmon_negative_red' : 'fmon_negative', {balance: signedHours(m.current)});
        if (n.need > 0) text += ' ' + (n.reachable && n.per_day != null
            ? tp('fmon_negative_need', {need: nf(n.need, 2), per_day: nf(n.per_day, 2)})
            : tp('fmon_negative_unreachable', {need: nf(n.need, 2)}));
        parts.push(`<div class="p-3 rounded-xl mb-3 ${red ? 'rating-exceeded' : 'rating-tight'}" data-fmon="negative"><p class="font-bold">⚠ ${escapeHtml(text)}</p></div>`);
    }
    if (notify.previous_over) {
        const p = notify.previous_over;
        parts.push(`<p class="p-2 rounded-xl mb-3 text-sm rating-exceeded" data-fmon="previous-over">${escapeHtml(tp('fmon_previous_over', {month: `${monthLabel(p.monat_name)} ${p.jahr}`, balance: signedHours(p.gesamt), limit: lim}))}</p>`);
    }
    if (m.old_statement) {
        parts.push(`<p class="p-2 rounded-xl mb-3 text-sm rating-tight font-bold" data-fmon="old-statement">${escapeHtml(tp('fmon_old_statement', {date: shortDate(m.statement.key_date) + m.statement.key_date.slice(0, 4), days: m.statement_age_days}))}</p>`);
    }
    if (m.unrecorded_days && m.unrecorded_days.length) {
        const shown = m.unrecorded_days.slice(0, 8).map(shortDate).join(', ');
        const more = m.unrecorded_days.length > 8 ? ' ' + tp('fmon_and_more', {n: m.unrecorded_days.length - 8}) : '';
        parts.push(`<p class="p-2 rounded-xl mb-3 text-sm rating-tight" data-fmon="unrecorded">${escapeHtml(tp('fmon_unrecorded', {days: shown + more}))}</p>`);
    }

    // the plan for the open working days
    const rows = [];
    const select = (datum, kind) => `<select class="field" style="min-height:36px;padding:.25rem .5rem" aria-label="${escapeHtml(t('fmon_col_plan') + ' ' + dateLabel(datum))}" onchange="handleFreeDay('${escapeHtml(datum)}', this.value)" data-fmon-plan="${escapeHtml(datum)}">
            ${['work', 'flex_day', 'leave'].map(k => `<option value="${k}"${k === kind ? ' selected' : ''}>${t('fmon_kind_' + k)}</option>`).join('')}</select>`;
    const cell = 'padding:.3rem .4rem;white-space:nowrap';
    (plan.days || []).forEach(d => rows.push({datum: d.datum, html: `<tr data-fmon-day="${escapeHtml(d.datum)}">
        <td style="${cell}">${escapeHtml(dateLabel(d.datum))}</td>
        <td style="${cell};text-align:right;font-weight:700">${nf(d.max_net, 2)}h</td>
        <td style="${cell};text-align:right;color:var(${d.delta < -0.004 ? '--error' : '--success'})">${signedHours(d.delta)}</td>
        <td style="${cell}">${escapeHtml(tp('fmon_leave_at', {end: d.latest_end, start: d.start}))}</td>
        <td style="${cell}">${select(d.datum, 'work')}</td></tr>`}));
    (plan.planned_free || []).forEach(p => rows.push({datum: p.datum, html: `<tr data-fmon-day="${escapeHtml(p.datum)}" style="opacity:.85">
        <td style="${cell}">${escapeHtml(dateLabel(p.datum))}</td>
        <td style="${cell};text-align:right">–</td>
        <td style="${cell};text-align:right">${p.kind === 'flex_day' ? signedHours(-p.soll) : '±0.00h'}</td>
        <td style="${cell}">${t('fmon_kind_' + p.kind)}</td>
        <td style="${cell}">${select(p.datum, p.kind)}</td></tr>`}));
    rows.sort((a, b) => a.datum.localeCompare(b.datum));
    const th = (key, align) => `<th style="padding:.3rem .4rem;text-align:${align};border-bottom:1px solid var(--border)">${t(key)}</th>`;
    const endClass = centiHours(plan.end_balance) > centiHours(lim) ? 'warn-text' : 'font-bold';
    parts.push(`<h3 class="font-extrabold mt-2 mb-2">${escapeHtml(tp('fmon_plan_title', {limit: lim}))}</h3>`);
    if (!rows.length) {
        parts.push(`<p class="text-sm muted" data-fmon="plan-none">${t('fmon_plan_none')}</p>`);
    } else {
        parts.push(`<div style="overflow-x:auto"><table class="text-sm mb-2" style="width:100%;border-collapse:collapse" data-fmon="plan">
            <thead><tr>${th('fmon_col_day', 'left')}${th('fmon_col_max', 'right')}${th('fmon_col_delta', 'right')}${th('fmon_col_leave', 'left')}${th('fmon_col_plan', 'left')}</tr></thead>
            <tbody>${rows.map(r => r.html).join('')}</tbody></table></div>`);
    }
    if (plan.reachable) {
        if (rows.length) parts.push(`<p class="text-sm ${endClass}" data-fmon="plan-end">${escapeHtml(tp('fmon_plan_end', {balance: signedHours(plan.end_balance)}))}</p>`);
    } else {
        parts.push(`<p class="p-2 rounded-xl text-sm rating-exceeded font-bold" data-fmon="plan-unreachable">${escapeHtml(tp('fmon_plan_unreachable', {balance: signedHours(plan.end_balance)}))}</p>`);
    }
    if (plan.flex_days && plan.flex_days.possible) {
        parts.push(`<p class="text-sm mt-1" data-fmon="flex-alt">${escapeHtml(tp('fmon_flex_alt', {days: plan.flex_days.days, balance: signedHours(plan.flex_days.end_balance)}))}</p>`);
    }
    box.innerHTML = parts.join('');
}

async function postFlex(url, body) {
    try {
        const res = await fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
        const result = await res.json();
        if (result.success) { trackerState = result.state; updateUI(); }
        else showMessage(t('fmon_err') + result.message, 'error');
    } catch (e) {
        showMessage(t('fmon_err') + e, 'error');
    }
}

function handleFreeDay(datum, kind) {
    return postFlex('/api/flex/free_day', {datum, kind: kind === 'work' ? null : kind});
}

// Net hours of the form (start/end/break), or null.
function formNetHours() {
    // in whole seconds, times with or without seconds ('08:06:17'), a break in minutes or 'MM:SS'
    const s = clockSeconds(document.getElementById('input-start').value), e = clockSeconds(document.getElementById('input-end').value);
    const pause = breakSeconds(document.getElementById('input-pause').value) || 0;
    if (s === null || e === null || s === e) return null;
    const gross = (e > s ? e - s : e + 86400 - s);
    return Math.max(0, (gross - pause) / 3600);
}

function signedDelta(v) {
    return Math.abs(v) < 0.005 ? `±${nf(0)}h` : signedHours(v);
}

function isPlainImport(e) {
    return e && e.source === 'pdf_import' && !e.edited;
}

// What the entries of one day add to the balance (the rule of services/flex_monitor.py), or null when unknown.
function dayFlexContribution(m, datum, entries) {
    // in whole seconds like the server, so the preview equals the balance after saving
    if (!entries.length) return 0;
    const net = Math.min(hoursToSeconds(m.max_credit || 10),
        entries.reduce((sum, e) => sum + hoursToSeconds(e.totalStundenHeute), 0));
    if (datum > m.counted_until) {
        if (!(datum in (m.target_by_day || {}))) return null;             // another month: target not known here
        return (net - hoursToSeconds(m.target_by_day[datum])) / 3600;
    }
    const credited = m.credited || {};
    if (datum.startsWith(m.statement_month) && Object.keys(credited).length && !entries.every(isPlainImport)) {
        return (net - hoursToSeconds(credited[datum] || 0)) / 3600;
    }
    return 0;
}

// The balance after saving the form: {before, after, change, net, basis, basisKind} or null.
function flexAfterForm() {
    const m = flexMonitor();
    const datum = document.getElementById('input-date').value;
    const net = formNetHours();
    if (!m || !datum || net === null) return null;
    const records = (trackerState && trackerState.daily_records) || {};
    const dayOf = d => (records[d] || []).filter(e => e && typeof e === 'object');
    const others = dayOf(datum).filter(e => e.id !== editingEntryId);
    const before = dayFlexContribution(m, datum, dayOf(datum));
    const after = dayFlexContribution(m, datum, others.concat([{totalStundenHeute: net}]));
    if (before === null || after === null) return null;
    let change = after - before;
    const old = editingEntryId ? findRecordById(editingEntryId) : null;
    if (old && old.datum && old.datum !== datum) {                         // the entry moves to another day
        const a = dayFlexContribution(m, old.datum, dayOf(old.datum));
        const b = dayFlexContribution(m, old.datum, dayOf(old.datum).filter(e => e.id !== editingEntryId));
        if (a === null || b === null) return null;
        change += b - a;
    }
    const after_key = datum > m.counted_until;
    const dayNet = others.reduce((sum, e) => sum + (Number(e.totalStundenHeute) || 0), 0) + net;
    const counted = after_key || (datum.startsWith(m.statement_month) && Object.keys(m.credited || {}).length);
    // start from the exact balance of the server (the shown `current` is rounded to 2 decimals)
    const exact = m.exact_seconds && Number.isFinite(Number(m.exact_seconds.current)) ? m.exact_seconds.current / 3600 : null;
    const balance = exact === null ? m.current : exact;
    return {before: balance, after: Math.round((balance + change) * 3600) / 3600, change, limit: m.limit, net: dayNet, counted,
            basisKind: after_key ? 'soll' : 'credited',
            basis: after_key ? m.target_by_day[datum] : ((m.credited || {})[datum] || 0)};
}

function flexReason(r) {
    if (!r.counted) return t('fmon_reason_not_counted');
    const params = {net: nf(r.net, 2), basis: nf(r.basis, 2)};
    return tp(r.basisKind === 'soll' ? 'fmon_reason_soll' : 'fmon_reason_credited', params);
}

function updateFlexPreview() {
    const p = document.getElementById('flex-preview');
    if (!p) return;
    const r = flexAfterForm();
    if (!r) { p.classList.add('hidden'); p.textContent = ''; return; }
    const over = centiHours(r.after) > centiHours(r.limit);         // 2 decimals, like the server
    p.textContent = `${tp('fmon_preview', {balance: signedHours(r.after)})} (${signedDelta(r.change)}: ${flexReason(r)})`
        + (over ? ` – ${tp('fmon_preview_over', {limit: r.limit})}` : '');
    p.className = 'mt-2 text-sm font-semibold ' + (over ? 'warn-text' : 'muted');
    p.dataset.over = over ? '1' : '0';
}

function renderFlexBalance(flex) {
    const box = document.getElementById('flex-balance-box');
    if (!box) return;
    const fmt = v => (v > 0 ? '+' : '') + nf(v, 2) + 'h';
    const parts = [];
    if (flex && typeof flex.current === 'number') parts.push(`${fmt(flex.current)}`);
    if (flex && typeof flex.total === 'number') parts.push(`Σ ${fmt(flex.total)}`);
    box.classList.toggle('hidden', parts.length === 0);
    const out = document.getElementById('display-flex-balance');
    if (out) out.textContent = parts.join('  ');
}

function updateUI() {
    if (!trackerState) {
        return;
    }

    const data = trackerState.current_month_data;

    // Berechne tatsächliche Remote-Quote (Monat)
    const actualRemoteQuota = data.soll_stunden_gesamt > 0
        ? (data.ist_remote_stunden_laufend / data.soll_stunden_gesamt * 100)
        : 0;

    // Use view_month and view_year from state
    const displayMonth = trackerState.view_month || trackerState.aktueller_monat;
    const displayYear = trackerState.view_year || trackerState.aktuelles_jahr;

    // Quarter of the month being viewed (current_quartal belongs to the open month)
    const displayMonthNum = MONATS_NUMMERN[displayMonth] || 1;
    const displayQuartal = `Q${Math.ceil(displayMonthNum / 3)}/${displayYear}`;

    document.getElementById('display-month').textContent =
        `${monthLabel(displayMonth)} ${displayYear} | ${t('quarter_word')}: ${displayQuartal} | ${t('month_quote')}: ${nf(data.individuelle_quote, 2)}% (${t('actual_short')}: ${nf(actualRemoteQuota, 2)}%)`;

    syncViewSelectors();

    // Show/hide "Current Month" button
    const isCurrentMonth = (trackerState.view_month === trackerState.aktueller_monat &&
                            trackerState.view_year === trackerState.aktuelles_jahr);
    const currentMonthBtn = document.getElementById('btn-current-month');
    if (currentMonthBtn) {
        if (isCurrentMonth) {
            currentMonthBtn.classList.add('hidden');
        } else {
            currentMonthBtn.classList.remove('hidden');
        }
    }

    document.getElementById('display-soll').textContent = `${nf(data.soll_stunden_gesamt, 2)}h`;
    document.getElementById('display-max-remote').textContent = `${nf(data.max_remote_stunden, 2)}h`;
    document.getElementById('display-ist-remote').textContent = `${nf(data.ist_remote_stunden_laufend, 2)}h`;
    renderFlexBalance(trackerState && trackerState.gleitzeit_saldo);
    renderFlexMonitor();
    updateFlexPreview();

    const rawVerbleibend = (data.max_remote_stunden || 0) - (data.ist_remote_stunden_laufend || 0);
    const verbleibendEl = document.getElementById('display-verbleibend');
    const displayVerbleibend = Math.max(0, rawVerbleibend);
    verbleibendEl.textContent = `${nf(displayVerbleibend, 2)}h`;

    const shownRoom = centiHours(data.max_remote_stunden) - centiHours(data.ist_remote_stunden_laufend);   // 2 decimals
    if (shownRoom < 0) {
        verbleibendEl.className = 'kpi kpi-err';
    } else if (shownRoom < 1000) {
        verbleibendEl.className = 'kpi kpi-warn';
    } else {
        verbleibendEl.className = 'kpi kpi-ok';
    }

    const aktuelleQuote = data.max_remote_stunden > 0 ? (data.ist_remote_stunden_laufend / data.max_remote_stunden * 100) : 0;
    document.getElementById('display-aktuelle-quote').textContent = `${nf(aktuelleQuote, 2)}%`;

    document.getElementById('input-sollstunden').value = trackerState.soll_stunden_pro_tag;
    document.getElementById('input-quote').value = trackerState.individuelle_quote_prozent;

    const recordList = document.getElementById('daily-record-list');
    const dr = trackerState.daily_records || {};
    let records = [];
    Object.values(dr).forEach(v => {
        if (Array.isArray(v)) records.push(...v);
        else if (v && typeof v === 'object') records.push(v);
    });

    // Filter records by view_month and view_year
    const viewMonthNum = MONATS_NUMMERN[trackerState.view_month] || 1;
    const viewYear = trackerState.view_year || trackerState.aktuelles_jahr;
    records = records.filter(r => {
        if (!r.datum) return false;
        const d = new Date(r.datum);
        return d.getFullYear() === viewYear && (d.getMonth() + 1) === viewMonthNum;
    });

    // statement check: flagged days of this month, also days without any entry (placeholder row)
    const findingsByDay = {};
    monthFindings(viewYear, viewMonthNum).forEach(f => { (findingsByDay[f.date] = findingsByDay[f.date] || []).push(f); });
    const recordDays = new Set(records.map(r => r.datum));
    const placeholders = Object.keys(findingsByDay).filter(d => !recordDays.has(d)).map(d => ({datum: d, placeholder: true}));

    if (records.length === 0 && placeholders.length === 0) {
        recordList.innerHTML = '<li class="p-4 text-center"><p class="font-semibold">' + escapeHtml(t('no_entries')) + '</p><p class="text-sm muted mt-1">' + escapeHtml(t('empty_entries_hint')) + '</p></li>';
    } else {
        const items = records.concat(placeholders);
        items.sort((a, b) => b.datum.localeCompare(a.datum) || compareStart(a, b));
        const industrial = industrialByDay(records);      // Industriezeit per day (first entry) and per entry
        const shownChecks = new Set();     // the reasons appear once per day, under its first entry
        recordList.innerHTML = items.map(r => {
            const dayFindings = findingsByDay[r.datum];
            const firstOfDay = dayFindings && !shownChecks.has(r.datum);
            if (firstOfDay) shownChecks.add(r.datum);
            const level = dayFindings ? dayCheckLevel(dayFindings) : null;
            const liClass = level ? ' chk-day ' + {red: 'chk-red', yellow: 'chk-yellow', acked: 'chk-acked'}[level] : '';
            const liData = level ? ` data-check-day="${escapeHtml(r.datum)}" data-check-level="${level}"` : '';
            const checks = firstOfDay ? dayCheckHtml(dayFindings) : '';
            if (r.placeholder) {
                return `
            <li class="p-3${liClass}"${liData} data-check-placeholder="${escapeHtml(r.datum)}">
                <p class="font-bold">${escapeHtml(dateLabel(r.datum))}</p>
                <p class="text-sm muted">${escapeHtml(t('chk_no_entry'))}</p>
                ${checks}
            </li>`;
            }
            const rid = escapeHtml(r.id || (r.datum + '|' + (r.startTime||'') + '|' + (r.endTime||'')));
            const iz = industrialHtml(r, industrial[r.datum]);
            return `
            <li class="p-3${liClass}"${liData}>
                <div class="flex flex-wrap justify-between items-start gap-3">
                    <div class="min-w-0">
                        <p class="font-bold">${escapeHtml(dateLabel(r.datum))}</p>
                        <p class="text-sm muted iz-line" data-iz-line>
                            <span>${escapeHtml(r.startTime)} - ${escapeHtml(r.endTime)} (${t('pause_word')}: ${pauseText(r.pauseMinutes)})</span>
                            ${iz.mark}${iz.split}
                        </p>
                        <p class="text-sm font-medium">
                            ${t('remote_word')}: ${centiText(secondsToCenti(entryRemoteSeconds(r)))}h | ${t('total_word')}: ${centiText(secondsToCenti(entryNetSeconds(r)))}h
                        </p>
                        <p class="mt-1 flex flex-wrap gap-2">${locationBadge(r)}${r.source === 'pdf_import' ? `<span class="badge badge-info">📄 ${t('pdf_import_badge')}${r.edited ? ' · ' + t('edited_badge') : ''}</span>` : ''}</p>
                        ${pauseWarningText(r) && r.source !== 'pdf_import' ? `<p class="text-xs warn-text mt-1">⚠ ${escapeHtml(pauseWarningText(r))}</p>` : ''}
                        ${checks}
                    </div>
                    <div class="flex items-center gap-3">
                        <button type="button" onclick="handleEdit('${rid}')" class="btn btn-warning btn-sm">${t('edit')}</button>
                        <button type="button" onclick="handleDelete('${rid}')" class="btn btn-outline-danger btn-sm ml-2">${t('delete')}</button>
                    </div>
                </div>
            </li>`;
        }).join('');
    }

    const historyList = document.getElementById('history-list');
    const history = trackerState.monatliche_historie || [];

    if (history.length === 0) {
        historyList.innerHTML = '<li class="p-4 text-center"><p class="font-semibold">' + escapeHtml(t('no_history')) + '</p><p class="text-sm muted mt-1">' + escapeHtml(t('empty_history_hint')) + '</p></li>';
    } else {
        historyList.innerHTML = sortedHistory(history).map(m => {
            // Berechne tatsächliche Remote-Quote falls nicht vorhanden
            const tatsaechlicheQuote = m.tatsaechliche_remote_quote ||
                (m.soll_stunden_gesamt > 0 ? (m.ist_remote_stunden_laufend / m.soll_stunden_gesamt * 100) : 0);

            // Zeige Quartals-Quote nur wenn vorhanden
            const quartalQuoteHtml = m.quartal_quote !== undefined ? `
                <p class="text-sm font-semibold accent mt-2 pt-2" style="border-top: 1px solid var(--border)">
                    ${escapeHtml(m.quartal)}: ${t('quarter_quote')}: ${nf(m.quartal_quote, 2)}%
                    (${nf(m.quartal_remote, 2)}h / ${nf(m.quartal_soll, 2)}h)
                </p>
            ` : '';

            const over = isOverQuota(m);
            return `
            <li class="p-3${over ? ' over-quota' : ''}"${over ? ` data-over-quota="true" title="${t('over_quota_hint')}"` : ''}>
                <div class="flex flex-wrap items-center gap-2">
                    <p class="font-bold">${escapeHtml(monthLabel(m.monat))} ${m.jahr} <span class="text-sm font-semibold accent">(${escapeHtml(m.quartal || 'Q?')})</span></p>
                    ${over ? `<span class="badge badge-over"><span aria-hidden="true">⚠</span> ${t('over_limit')}</span>` : ''}
                </div>
                <p class="text-sm muted">
                    ${t('quote_word')}: ${nf(m.individuelle_quote, 2)}% |
                    ${t('actual_remote_quota')}: ${nf(tatsaechlicheQuote, 2)}%
                </p>
                <p class="text-sm">
                    ${t('remote_word')}: ${nf(m.ist_remote_stunden_laufend, 2)}h / ${nf(m.max_remote_stunden, 2)}h
                </p>
                <p class="text-sm">
                    ${t('total_word')}: ${nf(m.ist_arbeitszeit_laufend, 2)}h / ${nf(m.soll_stunden_gesamt, 2)}h
                </p>
                ${quartalQuoteHtml}
                <div class="mt-3">
                    <button type="button" onclick="handleDeleteMonth('${escapeHtml(m.monat)}', ${m.jahr})" class="btn btn-outline-danger btn-sm" data-i18n="delete_month">${t('delete_month')}</button>
                </div>
            </li>
        `}).join('');
    }

    drawRemoteChart();
    renderDashboard();
    renderOpenItems();
    if (currentView === 'flex') handleFlexChart();
}

const MONTH_NUMBERS = {Januar:1, Februar:2, 'März':3, April:4, Mai:5, Juni:6, Juli:7, August:8, September:9, Oktober:10, November:11, Dezember:12};

// Same rules as services/final_report.py: newest month first, over quota when remote > limit at 2 decimals.
function sortedHistory(history) {
    return history.slice().sort((a, b) =>
        (b.jahr - a.jahr) || ((MONTH_NUMBERS[b.monat] || 0) - (MONTH_NUMBERS[a.monat] || 0)));
}

// Hours to whole seconds like services/timeexact.hours_to_seconds (.5 away from zero).
function hoursToSeconds(h) {
    const v = Number(h || 0) * 3600;
    return Number.isFinite(v) ? Math.sign(v) * Math.round(Math.abs(v)) : 0;
}

// Hours as whole hundredths of an hour (0.01 h = 36 s) like services/timeexact.at_statement_resolution:
// from the exact seconds, .5 away from zero. Every limit decision compares these values (as the statement shows them).
function centiHours(h) {
    const s = hoursToSeconds(h);
    return Math.sign(s) * Math.round(Math.abs(s) / 36);
}

// ── Times with seconds and Industriezeit (IZ: hours with 2 decimals) ──────────────────────────────────────
// The same rules as services/timeexact.py: everything in whole seconds, rounded only for the output.

// Seconds since midnight of a strict 'HH:MM' or 'HH:MM:SS' (ASCII digits), or null.
function clockSeconds(v) {
    const m = /^([01][0-9]|2[0-3]):([0-5][0-9])(?::([0-5][0-9]))?$/.exec(typeof v === 'string' ? v : '');
    return m ? Number(m[1]) * 3600 + Number(m[2]) * 60 + (m[3] === undefined ? 0 : Number(m[3])) : null;
}

// A break typed in the form, in whole seconds: minutes ('45', '45,5') or 'MM:SS' ('45:30') or 'H:MM:SS'; null if invalid.
function breakSeconds(v) {
    const text = String(v ?? '').trim();
    let m = /^([0-9]{1,3}):([0-5][0-9])$/.exec(text);
    if (m) return Number(m[1]) * 60 + Number(m[2]);
    m = /^([0-9]{1,2}):([0-5][0-9]):([0-5][0-9])$/.exec(text);
    if (m) return Number(m[1]) * 3600 + Number(m[2]) * 60 + Number(m[3]);
    if (!/^[0-9]*[.,]?[0-9]+$/.test(text)) return null;
    return Math.round(Number(text.replace(',', '.')) * 60);
}

// Hours typed in the form, in whole seconds: decimal hours ('4,25', '4.25') or 'H:MM' / 'H:MM:SS'; null if invalid.
function hoursInputSeconds(v) {
    const text = String(v ?? '').trim();
    const m = /^([0-9]{1,2}):([0-5][0-9])(?::([0-5][0-9]))?$/.exec(text);
    if (m) return Number(m[1]) * 3600 + Number(m[2]) * 60 + (m[3] === undefined ? 0 : Number(m[3]));
    if (!/^[0-9]*[.,]?[0-9]+$/.test(text)) return null;
    return hoursToSeconds(Number(text.replace(',', '.')));
}

// Net seconds of an entry like services/timeexact.entry_net_seconds: the stored hours, or the exact time of start,
// end and break when it agrees with them within 18 s (older entries stored their hours rounded).
function entryNetSeconds(rec) {
    const stored = hoursToSeconds(rec.totalStundenHeute);
    const s = clockSeconds(rec.startTime), e = clockSeconds(rec.endTime);
    const pause = rec.pauseMinutes === undefined ? 0 : rec.pauseMinutes;
    if (s === null || e === null || typeof pause !== 'number' || !Number.isFinite(pause) || pause < 0) return stored;
    const exact = (e < s ? e + 86400 : e) - s - Math.round(pause * 60);
    return Math.abs(exact - stored) <= 18 ? exact : stored;
}

// Remote seconds of an entry like services/timeexact.entry_remote_seconds.
function entryRemoteSeconds(rec) {
    const remote = hoursToSeconds(rec.remoteStundenHeute);
    if (remote && Math.abs(remote - hoursToSeconds(rec.totalStundenHeute)) <= 18) return entryNetSeconds(rec);
    return remote;
}

// Whole hundredths of an hour of exact seconds, .5 away from zero (round2 of services/timeexact).
function secondsToCenti(seconds) {
    return Math.sign(seconds) * Math.floor((Math.abs(seconds) * 2 + 36) / 72);
}

// Hundredths as text without unit: '8,26' (de) / '8.26' (en).
function centiText(centi) {
    const abs = Math.abs(centi);
    const text = `${centi < 0 ? '-' : ''}${Math.floor(abs / 100)}.${String(abs % 100).padStart(2, '0')}`;
    return currentLang() === 'de' ? text.replace('.', ',') : text;
}

// 'h:mm:ss' of a duration in whole seconds.
function durationText(seconds) {
    const abs = Math.abs(seconds);
    return `${seconds < 0 ? '-' : ''}${Math.floor(abs / 3600)}:${String(Math.floor(abs % 3600 / 60)).padStart(2, '0')}:${String(abs % 60).padStart(2, '0')}`;
}

// A break for the list: '45min', with seconds '45:30 min'.
function pauseText(minutes) {
    const seconds = Math.round((Number(minutes) || 0) * 60);
    if (seconds % 60 === 0) return `${seconds / 60}min`;
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')} min`;
}

// Industriezeit of the entries of one day: the day value from the sum of the exact net seconds; on a mixed day
// (remote and office seconds) the split remote R + office B, B = day - R in whole hundredths, so R + B = day.
function industrialDay(entries) {
    let net = 0, remote = 0;
    entries.forEach(e => { net += entryNetSeconds(e); remote += entryRemoteSeconds(e); });
    const centi = secondsToCenti(net);
    const mixed = remote > 0 && net - remote > 0;
    const remoteCenti = mixed ? secondsToCenti(remote) : null;
    return {seconds: net, centi, mixed, remoteCenti, officeCenti: mixed ? centi - remoteCenti : null};
}

// The entry that carries the day value: the earliest start of the day (the first in the list order on ties).
function compareStart(a, b) {
    const sa = clockSeconds(a.startTime), sb = clockSeconds(b.startTime);
    if (sa !== null && sb !== null && sa !== sb) return sa - sb;
    return (a.startTime || '').localeCompare(b.startTime || '');
}

// {date: {first, day}} for a list of entries: the first entry of each day and the day's Industriezeit.
function industrialByDay(records) {
    const byDay = {};
    records.forEach(r => { (byDay[r.datum] = byDay[r.datum] || []).push(r); });
    const out = {};
    Object.entries(byDay).forEach(([datum, list]) => {
        out[datum] = {first: list.slice().sort(compareStart)[0], count: list.length, day: industrialDay(list)};
    });
    return out;
}

function izButton(centi, kind, unit) {
    const value = centiText(centi);
    const icon = kind === 'remote' ? '<span aria-hidden="true">🏠</span> ' : kind === 'office' ? '<span aria-hidden="true">🏢</span> ' : '';
    const label = tp(kind === 'remote' ? 'iz_copy_remote' : kind === 'office' ? 'iz_copy_office' : 'iz_copy', {value});
    return `<button type="button" class="iz iz-${kind}" data-iz-copy="${escapeHtml(value)}" aria-label="${escapeHtml(label)}"`
        + ` title="${escapeHtml(t('iz_title'))}" onclick="copyIz(this)">${icon}${escapeHtml(value)}${unit ? ` <span class="iz-unit">${escapeHtml(unit)}</span>` : ''}</button>`;
}

// The IZ marks of one entry: the day value at the first entry of a day (with the remote/office split on a mixed day),
// the entry's own value (dashed) at the others. Returns the mark and the split separately (the overview puts it below).
function industrialHtml(rec, info) {
    if (!info) return {mark: '', split: ''};
    if (info.first !== rec) {
        const seconds = entryNetSeconds(rec);
        return {mark: izButton(secondsToCenti(seconds), 'entry', t('iz_unit')) + exactHtml(seconds), split: ''};
    }
    const d = info.day;
    const mark = izButton(d.centi, 'day', info.count > 1 ? t('iz_day_unit') : t('iz_unit')) + exactHtml(d.seconds);
    const split = d.mixed ? `<span class="iz-split" data-iz-split>= ${izButton(d.remoteCenti, 'remote', '')} + ${izButton(d.officeCenti, 'office', '')}</span>` : '';
    return {mark, split};
}

function exactHtml(seconds) {
    return `<span class="iz-exact" title="${escapeHtml(t('iz_exact'))}"><span aria-hidden="true">⏱</span><span class="sr-only">${escapeHtml(t('iz_exact'))}:</span> ${durationText(seconds)}</span>`;
}

async function copyIz(button) {
    const value = button.getAttribute('data-iz-copy') || '';
    let copied = false;
    try {
        if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(value); copied = true; }
    } catch (e) { /* not allowed: fallback below */ }
    if (!copied) {
        const area = document.createElement('textarea');
        area.value = value;
        area.setAttribute('readonly', '');
        area.style.position = 'fixed';
        area.style.opacity = '0';
        document.body.appendChild(area);
        area.select();
        try { copied = document.execCommand('copy'); } catch (e) { copied = false; }
        area.remove();
        button.focus();
    }
    showMessage(tp(copied ? 'iz_copied' : 'iz_copy_failed', {value}), copied ? 'success' : 'error', copied ? 2500 : undefined);
}

// final_report.is_over_quota: decided on the values at 2 decimals like the statement (69.38 h against a limit of
// 69.375 h shows 69.38 / 69.38 and is not over it; 18 s above a limit round up and are).
function isOverQuota(m) {
    return centiHours(m.ist_remote_stunden_laufend) > centiHours(m.max_remote_stunden);
}

function escapeHtml(v) {
    return String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

function renderFinalReport(report) {
    const f = v => nf(v, 2);
    if (!report.quarters.length) return `<p class="text-sm muted">${t('report_empty')}</p>`;
    const o = report.overall;
    const quarters = report.quarters.map(q => `
        <section class="mb-4 rounded-xl overflow-hidden" style="border: 1px solid var(--border)" data-quartal="${escapeHtml(q.quartal)}" data-rating="${q.rating}">
            <div class="flex flex-wrap justify-between items-center p-3 rating-${q.rating}">
                <h3 class="font-extrabold">${escapeHtml(q.quartal)}${q.complete ? '' : ` <span class="text-xs font-semibold">(${t('report_quarter_incomplete')}: ${q.month_count}/3)</span>`}</h3>
                <span class="font-bold">${t('rating_' + q.rating)}</span>
            </div>
            <p class="px-3 pt-2 text-sm">
                Remote ${f(q.remote)}h / ${t('report_limit')} ${f(q.max_remote)}h (${Math.round(q.usage * 100)} %) |
                ${t('report_quota')} ${f(q.actual_quote)}% | ${q.months_over} ${t('report_months_over')}
            </p>
            ${q.flex_end != null ? `<p class="px-3 pt-1 text-sm font-semibold" data-flex-quarter>${t('flex_quarter_end')}: ${signedHours(q.flex_end)}${q.flex_change != null ? ` (Δ ${signedHours(q.flex_change)})` : ''} ${flexBadge(q.flex_status)}</p>` : ''}
            <ul class="p-3 text-sm">
                ${q.months.map(m => `<li class="flex flex-wrap justify-between gap-x-3 py-1 px-2 rounded${m.over ? ' over-quota' : ''}">
                    <span>${escapeHtml(monthLabel(m.monat))} ${m.jahr}${m.over ? ` <span class="badge badge-over"><span aria-hidden="true">⚠</span> ${t('over_limit')}</span>` : ''}</span>
                    <span>Remote ${f(m.remote)}h / ${f(m.max_remote)}h | ${f(m.actual_quote)}%${m.flex_total != null ? ` | <span data-flex-month>${t('flex_short')} ${signedHours(m.flex_total)}${m.flex_change != null ? ` (${signedHours(m.flex_change)})` : ''}</span> ${flexBadge(m.flex_status)}` : ''}</span></li>`).join('')}
            </ul>
        </section>`).join('');
    return `
        <div class="mb-4 p-3 rounded-xl rating-${o.rating}" data-overall-rating="${o.rating}">
            <p class="font-extrabold">${t('report_overall')}: ${t('rating_' + o.rating)}</p>
            <p class="text-sm">${o.months} ${t('report_months')}, ${o.quarters} Q | Remote ${f(o.remote)}h / ${t('report_limit')} ${f(o.max_remote)}h | ${t('report_quota')} ${f(o.actual_quote)}% | ${o.months_over} ${t('report_months_over')}</p>
        </div>
        <section class="mb-4" data-flex-section>
            <h3 class="font-extrabold mb-2">${t('flex_title')}</h3>
            ${renderFlexChart(report.flex)}
        </section>
        ${quarters}
        <p class="text-xs muted">${t('report_rule')}</p>`;
}

// A number for display: German decimal comma, English point ("41,50" / "41.50").
function nf(v, digits = 2) {
    const text = Number(v).toFixed(digits);
    return currentLang() === 'de' ? text.replace('.', ',') : text;
}

// The break warning of an entry in the language of the page (older entries only have the German one).
function pauseWarningText(rec) {
    return (currentLang() === 'en' ? rec.pauseWarningEn : rec.pauseWarningDe) || rec.pauseWarning || '';
}

function signedHours(v) {
    const n = Number(v);
    return (n > 0 ? '+' : '') + nf(n, 2) + 'h';
}

function flexBadge(status) {
    if (!status || status === 'ok') return '';
    const red = status.startsWith('red');
    return `<span class="badge ${red ? 'badge-over' : 'rating-tight'}" data-flex-status="${escapeHtml(status)}"><span aria-hidden="true">⚠</span> ${t('flex_status_' + status)}</span>`;
}

function tp(key, params) {
    return Object.entries(params || {}).reduce((text, [k, v]) => text.split('{' + k + '}').join(String(v)), t(key));
}

// Numbers for the texts: at most 2 decimals, no trailing zeros; the date of `until` in the local format.
function adviceParams(params) {
    const out = {};
    Object.entries(params || {}).forEach(([k, v]) => {
        out[k] = k === 'until' ? dateLabel(v) : (typeof v === 'number' ? String(Math.round(v * 100) / 100).replace('.', currentLang() === 'de' ? ',' : '.') : v);
    });
    return out;
}

function renderFlexAdvice(flex) {
    const advice = flex && flex.advice;
    if (!advice || !advice.items || !advice.items.length) return `<p class="text-sm muted" data-advice-empty>${t('advice_none')}</p>`;
    const target = (flex.limits && flex.limits.target) || 30;
    const css = {high: 'rating-exceeded', medium: 'rating-tight', info: 'rating-good'};
    const head = tp('flex_advice_as_of', {balance: signedHours(advice.balance),
        month: `${monthLabel(advice.as_of.monat_name)} ${advice.as_of.jahr}`, target});
    return `<p class="text-sm muted mb-2">${head}</p>
        <ul class="space-y-2" data-advice-list>${advice.items.map(item => `
            <li class="p-3 rounded-xl text-sm ${css[item.priority] || 'rating-good'}" data-advice="${escapeHtml(item.code)}" data-priority="${escapeHtml(item.priority)}">
                <span class="badge" style="border:1px solid currentColor">${t('advice_prio_' + item.priority)}</span>
                ${escapeHtml(tp('advice_' + item.code, adviceParams(item.params)))}
            </li>`).join('')}
        </ul>`;
}

function renderFlexMonth(a) {
    if (!a || (!a.has_entries && !a.flex)) return `<p class="text-sm muted" data-fm-empty>${t('fm_no_data')}</p>`;
    const f2 = v => nf(v, 2);
    const totals = a.totals, flex = a.flex || {};
    const fmLimit = (trackerState && trackerState.flex_monitor && trackerState.flex_monitor.limit) || 40;
    const dash = '–';
    const tile = (label, value, key) => `<div class="tile" data-fm="${key}"><p class="text-xs font-semibold muted uppercase">${t(label)}</p><p class="text-lg font-bold">${value}</p></div>`;
    const tiles = [
        tile('fm_balance_start', flex.vorperiode != null ? signedHours(flex.vorperiode) : dash, 'balance_start'),
        tile('fm_balance_end', flex.gesamt != null ? `${signedHours(flex.gesamt)} ${flexBadge(flex.status)}` : dash, 'balance_end'),
        tile('fm_change_sap', flex.aktuell != null ? signedHours(flex.aktuell) : dash, 'change_sap'),
        tile('fm_change_calc', signedHours(totals.delta_calc), 'change_calc'),
        tile('fm_difference', a.difference != null ? signedHours(a.difference) : dash, 'difference'),
        tile('fm_avg_day', totals.avg_net != null ? `${f2(totals.avg_net)}h` : dash, 'avg_day'),
        tile('fm_avg_times', totals.avg_start ? `${totals.avg_start} – ${totals.avg_end}` : dash, 'avg_times'),
        tile('fm_longest', totals.longest ? `${f2(totals.longest.net)}h (${dateLabel(totals.longest.datum)})` : dash, 'longest'),
        tile('fm_long_days', totals.long_days, 'long_days'),
        tile('fm_outside', totals.early_days + totals.late_days, 'outside'),
        tile('fm_non_working', totals.non_working_days, 'non_working'),
        tile('fm_missing', `${totals.missing_days.length} (${f2(totals.missing_hours)}h)`, 'missing'),
    ].slice(0, a.has_entries ? 12 : 3).join('');    // without daily entries (e.g. after "Monat abschließen") only the statement figures mean anything
    const cell = 'padding:.25rem .4rem;text-align:right;white-space:nowrap';
    const left = 'padding:.25rem .4rem;text-align:left;white-space:nowrap';
    const tone = v => `color:var(${v > 0.004 ? '--success' : v < -0.004 ? '--error' : '--muted'})`;
    const weeks = a.weeks.map(w => `<tr><td style="${left}">${t('fm_week')} ${w.week}</td><td style="${cell}">${w.days}</td>
        <td style="${cell}">${f2(w.net)}h</td><td style="${cell}">${f2(w.soll)}h</td><td style="${cell};${tone(w.delta)};font-weight:700">${signedHours(w.delta)}</td></tr>`).join('');
    const days = a.days.map(d => `<tr data-fm-day="${d.datum}" style="${d.flags.includes('no_entry') ? 'opacity:.7' : ''}">
        <td style="${left}">${dateLabel(d.datum)}</td>
        <td style="${cell}">${d.start ? `${d.start}–${d.end}` : ''}</td><td style="${cell}">${d.entries ? f2(d.net) + 'h' : ''}</td>
        <td style="${cell};${tone(d.delta)};font-weight:700">${d.soll || d.net ? signedHours(d.delta) : ''}</td>
        <td style="${cell}${flex.vorperiode != null && centiHours(flex.vorperiode + d.balance) > centiHours(fmLimit) ? ';color:var(--error);font-weight:800' : ''}" data-fm-balance${flex.vorperiode != null && centiHours(flex.vorperiode + d.balance) > centiHours(fmLimit) ? ' data-over' : ''}>${signedHours(flex.vorperiode != null ? flex.vorperiode + d.balance : d.balance)}</td>
        <td style="${left};color:var(--warning);font-weight:600">${d.flags.map(fl => t('fm_flag_' + fl)).join(', ')}</td></tr>`).join('');
    const th = (label, align) => `<th style="padding:.25rem .4rem;text-align:${align};border-bottom:1px solid var(--border)">${t(label)}</th>`;
    return `
        <div data-fm-analysis>
            <h4 class="font-bold mb-2">${escapeHtml(monthLabel(a.monat_name))} ${a.year}</h4>
            ${a.has_entries && !a.complete ? `<p class="text-xs muted mb-2">${t('fm_incomplete')}</p>` : ''}
            <div class="grid grid-cols-2 md:grid-cols-3 gap-2 mb-2">${tiles}</div>
            ${a.has_entries ? '' : `<p class="text-sm muted" data-fm-empty>${t('fm_no_data')}</p></div>`}
            ${a.has_entries ? `<p class="text-xs muted mb-4">${t('fm_diff_hint')}</p>
            <h4 class="font-bold mb-1">${t('fm_weeks')}</h4>
            <table class="text-sm mb-4" style="width:100%;border-collapse:collapse"><thead><tr>${th('fm_week', 'left')}${th('fm_days', 'right')}${th('fm_col_net', 'right')}${th('fm_col_soll', 'right')}${th('fm_col_delta', 'right')}</tr></thead><tbody>${weeks}</tbody></table>
            <h4 class="font-bold mb-1">${t('fm_days')}</h4>
            <div style="overflow-x:auto"><table class="text-sm" style="width:100%;border-collapse:collapse"><thead><tr>${th('fm_col_date', 'left')}${th('fm_col_time', 'right')}${th('fm_col_net', 'right')}${th('fm_col_delta', 'right')}${th('fm_col_balance', 'right')}${th('fm_col_flags', 'left')}</tr></thead><tbody>${days}</tbody></table></div>
        </div>` : ''}`;
}

async function loadFlexMonth(value) {
    const [year, month] = String(value).split('-').map(Number);
    const target = document.getElementById('flex-month-body');
    if (!target || !year || !month) return;
    try {
        const res = await fetch(`/api/flex/month/${year}/${month}`);
        const data = await res.json();
        target.innerHTML = renderFlexMonth(data.analysis);
    } catch (e) {
        showMessage(t('err_flex') + e, 'error');
    }
}

const MONTH_NAMES_DE = ['Januar', 'Februar', 'März', 'April', 'Mai', 'Juni', 'Juli', 'August', 'September', 'Oktober', 'November', 'Dezember'];

// Flextime trend: bars = change during the month, line = balance at the end of the month (inline SVG, theme colours).
function renderFlexChart(flex) {
    const series = ((flex && flex.series) || []).filter(e => typeof e.gesamt === 'number' || typeof e.aktuell === 'number');
    if (!series.length) return `<p class="text-sm muted" data-flex-empty>${t('flex_chart_empty')}</p>`;
    const W = 720, H = 320, L = 56, R = 46, T = 24, B = 54, pw = W - L - R, ph = H - T - B;     // right margin: labels of the limit lines
    const idx = e => e.jahr * 12 + e.monat - 1;
    const first = idx(series[0]), last = idx(series[series.length - 1]), n = last - first + 1;
    const values = [0];
    series.forEach(e => { if (typeof e.gesamt === 'number') values.push(e.gesamt); if (typeof e.aktuell === 'number') values.push(e.aktuell); });
    let lo = Math.min(...values), hi = Math.max(...values);
    const limits = Object.assign({limit: 40, warn_from: 35, cap: 60, neg_yellow: 40, neg_red: 60}, (flex && flex.limits) || {});
    const reachHigh = hi, reachLow = lo;
    lo = Math.min(lo, -limits.neg_yellow); hi = Math.max(hi, limits.limit + 5);                // the limit and the red band are always visible
    if (reachHigh > limits.cap - 5) hi = Math.max(hi, limits.cap + 5);
    if (reachLow < -(limits.neg_yellow - 5)) lo = Math.min(lo, -(limits.neg_red + 8));
    const raw = ((hi - lo) || 1) / 5, mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const step = [1, 2, 2.5, 5, 10].map(m => m * mag).find(s => s >= raw);
    lo = Math.floor(lo / step + 1e-9) * step;
    hi = Math.ceil(hi / step - 1e-9) * step;
    if (hi === lo) hi = lo + step;
    const y = v => T + ph * (hi - v) / (hi - lo);
    const slot = pw / n, x = e => L + slot * (idx(e) - first + 0.5);
    const fmtTick = v => (Number.isInteger(step) ? nf(v, 0) : nf(v, 1));
    const parts = [];
    const band = (from, to, color, kind) => {                      // from/to: balance values, drawn only inside the chart
        const a = Math.max(Math.min(from, to), lo), b = Math.min(Math.max(from, to), hi);
        if (b > a) parts.push(`<rect data-flex-band="${kind}" x="${L}" y="${y(b).toFixed(1)}" width="${pw}" height="${(y(a) - y(b)).toFixed(1)}" style="fill:var(${color})" fill-opacity="0.16"/>`);
    };
    band(limits.warn_from, limits.limit, '--warning', 'yellow'); band(limits.limit, hi, '--error', 'red');
    band(-limits.neg_red, -limits.neg_yellow, '--warning', 'yellow'); band(lo, -limits.neg_red, '--error', 'red');
    [[limits.warn_from, '--warning'], [limits.limit, '--error'], [limits.cap, '--error'], [-limits.neg_yellow, '--warning'], [-limits.neg_red, '--error']].forEach(([v, color]) => {
        if (v < lo || v > hi) return;
        parts.push(`<line data-flex-limit="${v}" x1="${L}" x2="${W - R}" y1="${y(v).toFixed(1)}" y2="${y(v).toFixed(1)}" style="stroke:var(${color})" stroke-width="1.5" stroke-dasharray="5 4"/>`);
        parts.push(`<text x="${W - R + 4}" y="${(y(v) + 3.5).toFixed(1)}" text-anchor="start" font-size="10" font-weight="700" style="fill:var(${color})">${v > 0 ? '+' : '−'}${Math.abs(v)} h</text>`);
    });
    for (let v = lo; v <= hi + step / 1000; v += step) {
        parts.push(`<line x1="${L}" x2="${W - R}" y1="${y(v).toFixed(1)}" y2="${y(v).toFixed(1)}" style="stroke:var(--border)" stroke-opacity="${Math.abs(v) < step / 1000 ? 1 : 0.3}" stroke-width="${Math.abs(v) < step / 1000 ? 1.5 : 1}"/>`);
        parts.push(`<text x="${L - 6}" y="${(y(v) + 4).toFixed(1)}" text-anchor="end" font-size="11" style="fill:var(--muted)">${fmtTick(v)}</text>`);
    }
    const barWidth = Math.min(28, slot * 0.55);
    series.forEach(e => {
        if (typeof e.aktuell !== 'number') return;
        const top = y(Math.max(0, e.aktuell)), height = Math.max(1, Math.abs(y(e.aktuell) - y(0)));
        parts.push(`<rect data-flex-bar x="${(x(e) - barWidth / 2).toFixed(1)}" y="${top.toFixed(1)}" width="${barWidth.toFixed(1)}" height="${height.toFixed(1)}" rx="2" style="fill:var(${e.aktuell >= 0 ? '--success' : '--error'})" fill-opacity="0.55"/>`);
    });
    const points = series.filter(e => typeof e.gesamt === 'number');
    for (let i = 1; i < points.length; i++) {
        const gap = idx(points[i]) - idx(points[i - 1]) > 1;
        const overLimit = centiHours(Math.max(points[i - 1].gesamt, points[i].gesamt)) > centiHours(limits.limit);      // a segment that reaches above the limit is red
        parts.push(`<line${overLimit ? ' data-flex-over' : ''} x1="${x(points[i - 1]).toFixed(1)}" y1="${y(points[i - 1].gesamt).toFixed(1)}" x2="${x(points[i]).toFixed(1)}" y2="${y(points[i].gesamt).toFixed(1)}" style="stroke:var(${overLimit ? '--error' : '--primary'})" stroke-width="2.5"${gap ? ' stroke-dasharray="6 5"' : ''}/>`);
    }
    points.forEach((e, i) => {
        const ring = /^red/.test(e.status || '') ? '--error' : /^yellow/.test(e.status || '') ? '--warning' : '--surface';
        const fill = centiHours(e.gesamt) > centiHours(limits.limit) ? '--error' : '--primary';
        parts.push(`<circle data-flex-point data-status="${escapeHtml(e.status || '')}" cx="${x(e).toFixed(1)}" cy="${y(e.gesamt).toFixed(1)}" r="5" style="fill:var(${fill});stroke:var(${ring})" stroke-width="${ring === '--surface' ? 2 : 3}"/>`);
        if (points.length <= 14 || i === points.length - 1) {
            const above = e.gesamt >= 0;
            parts.push(`<text x="${x(e).toFixed(1)}" y="${(y(e.gesamt) + (above ? -10 : 18)).toFixed(1)}" text-anchor="middle" font-size="11" font-weight="700" style="fill:var(${centiHours(e.gesamt) > centiHours(limits.limit) ? '--error' : '--text'});stroke:var(--surface);stroke-width:3px;paint-order:stroke">${signedHours(e.gesamt).replace('h', '')}</text>`);
        }
    });
    const stride = Math.ceil(n / 14);
    for (let k = 0; k < n; k += stride) {
        const m = (first + k) % 12, year = Math.floor((first + k) / 12), cx = L + slot * (k + 0.5);
        parts.push(`<text x="${cx.toFixed(1)}" y="${H - B + 18}" text-anchor="middle" font-size="11" style="fill:var(--muted)">${escapeHtml(monthLabel(MONTH_NAMES_DE[m]).slice(0, 3))}</text>`);
        if (m === 0 || k === 0) parts.push(`<text x="${cx.toFixed(1)}" y="${H - B + 34}" text-anchor="middle" font-size="11" font-weight="700" style="fill:var(--text)">${year}</text>`);
    }
    const s = (flex && flex.summary) || {};
    const monthText = ref => (ref ? ` (${escapeHtml(monthLabel(ref.monat_name))} ${ref.jahr})` : '');
    const hasGap = points.some((e, i) => i > 0 && idx(e) - idx(points[i - 1]) > 1);
    const legend = (color, text, opacity) => `<span class="flex items-center gap-2"><span aria-hidden="true" style="display:inline-block;width:14px;height:14px;border-radius:3px;background:var(${color});opacity:${opacity}"></span>${text}</span>`;
    return `
        <div data-flex-chart>
            <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${escapeHtml(t('flex_chart_label'))}" style="width:100%;height:auto;max-width:100%">
                <title>${escapeHtml(t('flex_chart_label'))}</title>${parts.join('')}
            </svg>
            <div class="flex flex-wrap gap-4 text-sm mt-2">
                ${legend('--primary', t('flex_legend_total'), 1)}${legend('--success', t('flex_legend_change') + ' (+)', 0.55)}${legend('--error', t('flex_legend_change') + ' (−)', 0.55)}
            </div>
            <div class="flex flex-wrap gap-4 text-sm mt-1">${legend('--warning', t('flex_band_yellow'), 0.4)}${legend('--error', t('flex_band_red'), 0.4)}</div>
            ${s.latest != null ? `<p class="text-sm mt-2" data-flex-summary><strong>${t('flex_latest')}: ${signedHours(s.latest)}</strong>${monthText(s.latest_month)} · ${t('flex_min')}: ${signedHours(s.min)}${monthText(s.min_month)} · ${t('flex_max')}: ${signedHours(s.max)}${monthText(s.max_month)}${s.status ? ` · ${t('flex_status_label')}: <strong data-flex-status="${s.status}">${t('flex_status_' + s.status)}</strong>` : ''}</p>` : ''}
            ${hasGap ? `<p class="text-xs muted mt-1">${t('flex_gap_note')}</p>` : ''}
        </div>`;
}

// The view "Gleitzeit-Verlauf": chart, recommendations and month analysis (formerly a dialog), below the monitor.
async function handleFlexChart() {
    const body = document.getElementById('flex-chart-body');
    if (!body) return;
    const picked = document.getElementById('flex-month-select');
    const keep = picked ? picked.value : null;                      // keep the chosen month on a refresh
    try {
        const res = await fetch('/api/report/final');
        const data = await res.json();
        const flex = data.report.flex;
        const months = (flex.series || []).filter(e => typeof e.gesamt === 'number' || typeof e.aktuell === 'number');
        const picker = months.length ? `
            <label class="field-label mt-4 mb-1 block" for="flex-month-select">${t('flex_month_pick')}</label>
            <select id="flex-month-select" class="field mb-3" onchange="loadFlexMonth(this.value)">${months.slice().reverse().map(e =>
                `<option value="${e.jahr}-${e.monat}">${escapeHtml(monthLabel(e.monat_name))} ${e.jahr}</option>`).join('')}</select>
            <div id="flex-month-body"></div>` : '';
        body.innerHTML = `
            ${renderFlexChart(flex)}
            <h3 class="font-extrabold mt-6 mb-2">${t('flex_advice_title')}</h3>
            ${renderFlexAdvice(flex)}
            <h3 class="font-extrabold mt-6 mb-1">${t('flex_month_title')}</h3>
            ${picker}`;
        const select = document.getElementById('flex-month-select');
        if (select && keep && [...select.options].some(o => o.value === keep)) select.value = keep;
        if (months.length) loadFlexMonth(select.value);
    } catch (e) {
        showMessage(t('err_flex') + e, 'error');
    }
}

async function handleFinalReport() {
    try {
        const res = await fetch('/api/report/final');
        const data = await res.json();
        document.getElementById('final-report-body').innerHTML = renderFinalReport(data.report);
        openDialog('final-report-modal');
    } catch (e) {
        showMessage(t('err_report') + e, 'error');
    }
}

function closeFinalReport() {
    { const dlg = document.getElementById('final-report-modal'); if (dlg.open) dlg.close(); }
}

// Local calendar date (YYYY-MM-DD). toISOString() would give the UTC date: yesterday shortly after midnight.
function localToday() {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

// B4: choose any month to look at (entries and totals of that month)
function syncViewSelectors(relabel) {
    const monthSel = document.getElementById('view-month-select');
    const yearSel = document.getElementById('view-year-select');
    if (!monthSel || !yearSel || !trackerState) return;
    if (!monthSel.options.length) {
        Object.keys(MONTH_NUMBERS).forEach(m => monthSel.add(new Option(monthLabel(m), m)));
    } else if (relabel) {
        Array.from(monthSel.options).forEach(o => { o.textContent = monthLabel(o.value); });
    }
    const years = new Set([2025, 2026, 2027, 2028, 2029, 2030, trackerState.view_year, trackerState.aktuelles_jahr]);
    (trackerState.monatliche_historie || []).forEach(h => years.add(h.jahr));
    const sorted = [...years].sort((a, b) => a - b);
    if (yearSel.options.length !== sorted.length) {
        yearSel.innerHTML = '';
        sorted.forEach(y => yearSel.add(new Option(String(y), String(y))));
    }
    if (trackerState.view_month) monthSel.value = trackerState.view_month;
    yearSel.value = String(trackerState.view_year);
}

async function handleViewMonthChange() {
    const month = document.getElementById('view-month-select').value;
    const year = parseInt(document.getElementById('view-year-select').value, 10);
    try {
        const res = await fetch('/api/view/month', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({month, year})});
        const result = await res.json();
        if (result.success) {
            trackerState = result.state;
            updateUI();
        } else {
            showMessage(result.message || t('err_generic'), 'error');
        }
    } catch (e) {
        showMessage(t('err_view_month') + e, 'error');
    }
}

// B3: restore a JSON backup from the UI (the API existed, the button did not)
async function handleRestoreFile(input) {
    const file = input.files && input.files[0];
    input.value = '';
    if (!file || !(await confirmDialog(t('confirm_restore'), false))) return;
    try {
      await withBusy(document.getElementById('restore-btn'), async () => {
        const fd = new FormData();
        fd.append('file', file);
        const res = await fetch('/api/restore', {method: 'POST', body: fd});
        const result = await res.json();
        if (result.success) {
            trackerState = result.state;
            updateUI();
            showMessage(result.message, 'success');
        } else {
            showMessage(result.message || t('err_generic'), 'error');
        }
      });
    } catch (e) {
        showMessage(t('err_restore') + e, 'error');
    }
}

// ── 1.3.0 layout "Dashboard": views in the sidebar, overview cards with inline SVG charts, open items ──────
// The numbers come from the server (state.dashboard, services/dashboard.py); here they are only drawn.
const VIEWS = {overview: 'nav_overview', entries: 'nav_entries', flex: 'flex_title', reports: 'nav_reports', open: 'nav_open', settings: 'settings'};
let currentView = 'overview';

function showView(name, opts = {}) {
    if (!VIEWS[name]) name = 'overview';
    currentView = name;
    document.querySelectorAll('section[data-view]').forEach(sec => sec.classList.toggle('hidden', sec.dataset.view !== name));
    document.querySelectorAll('[data-nav]').forEach(btn => {
        if (btn.dataset.nav === name) btn.setAttribute('aria-current', 'page'); else btn.removeAttribute('aria-current');
    });
    const title = document.getElementById('view-title');
    if (title) { title.setAttribute('data-i18n', VIEWS[name]); title.textContent = t(VIEWS[name]); }
    try { if (location.hash !== '#' + name) history.replaceState(null, '', '#' + name); } catch (e) { /* file:// or sandbox */ }
    toggleNav(false);
    if (name === 'flex') handleFlexChart();
    if (opts.focus !== false) {
        window.scrollTo(0, 0);
        const main = document.getElementById('main');
        if (main) main.focus({preventScroll: true});
    }
}

function viewFromHash() {
    const name = (location.hash || '').replace('#', '');
    return VIEWS[name] ? name : 'overview';
}
window.addEventListener('hashchange', () => { if (viewFromHash() !== currentView) showView(viewFromHash()); });

// Below 900 px the sidebar is a top bar; the menu button opens the navigation.
function toggleNav(open) {
    const side = document.getElementById('sidebar'), btn = document.getElementById('nav-toggle');
    if (!side || !btn) return;
    const next = typeof open === 'boolean' ? open : !side.classList.contains('open');
    side.classList.toggle('open', next);
    btn.setAttribute('aria-expanded', next ? 'true' : 'false');
}

// "‹" / "›" next to the month: one month back or forward.
async function handleMonthStep(delta) {
    if (!trackerState) return;
    const names = Object.keys(MONTH_NUMBERS);
    let index = (MONTH_NUMBERS[trackerState.view_month] || 1) - 1 + delta, year = Number(trackerState.view_year);
    if (index < 0) { index = 11; year -= 1; }
    if (index > 11) { index = 0; year += 1; }
    const monthSel = document.getElementById('view-month-select'), yearSel = document.getElementById('view-year-select');
    if (![...yearSel.options].some(o => o.value === String(year))) yearSel.add(new Option(String(year), String(year)));
    monthSel.value = names[index];
    yearSel.value = String(year);
    await handleViewMonthChange();
}

function dashboardData() {
    const d = trackerState && trackerState.dashboard;
    return d && typeof d === 'object' && Array.isArray(d.calendar) ? d : null;
}

// "41,5" / "12,25": at most two decimals, at least one (big numbers of the cards).
function nfShort(v) {
    const text = nf(v, 2).replace(/0$/, '');
    return /[.,]$/.test(text) ? text + '0' : text;
}
function hoursText(v) { return `${nf(v, 2)} h`; }
function signedShort(v) {
    const n = Number(v);
    return (n > 0.004 ? '+' : n < -0.004 ? '−' : '±') + nfShort(Math.abs(n));
}
function monthYearLabel(year, month) {
    return `${monthLabel(MONTH_NAMES_DE[month - 1])} ${year}`;
}
function isoDate(iso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || '');
    return m ? new Date(+m[1], +m[2] - 1, +m[3]) : null;
}
// "Dienstag, 19.11." / "Tuesday, 19/11"
function dayTitle(iso) {
    const d = isoDate(iso);
    if (!d) return iso || '';
    return `${new Intl.DateTimeFormat(locale(), {weekday: 'long'}).format(d)}, ${shortDate(iso)}`;
}
// "Mo, 25.11." / "Mon, 25/11"
function dayShort(iso) {
    const d = isoDate(iso);
    if (!d) return iso || '';
    return `${new Intl.DateTimeFormat(locale(), {weekday: 'short'}).format(d).replace('.', '')}, ${shortDate(iso)}`;
}

const FLEX_PILLS = {ok: ['pill-ok', 'pill_ok'], yellow_pos: ['pill-warn', 'pill_warn'], red_pos: ['pill-err', 'pill_err'],
                    yellow_neg: ['pill-warn', 'pill_neg_warn'], red_neg: ['pill-err', 'pill_neg_err']};
const QUOTA_PILLS = {ok: ['pill-ok', 'pill_ok'], warn: ['pill-warn', 'pill_warn'], err: ['pill-err', 'pill_quota_err']};

function setPill(id, pair) {
    const el = document.getElementById(id);
    if (!el) return;
    el.className = 'pill ' + (pair ? pair[0] : '') + (pair ? '' : ' hidden');
    el.textContent = pair ? t(pair[1]) : '';
}

// Sparkline of the flextime balance: x = date, y = hours; inline SVG in the theme colours.
function sparklineSvg(points, limit) {
    const pts = (points || []).filter(p => isoDate(p.date) && typeof p.value === 'number');
    if (pts.length < 2) return '';
    const W = 320, H = 96, pad = 6;
    const t0 = isoDate(pts[0].date).getTime(), span = Math.max(1, isoDate(pts[pts.length - 1].date).getTime() - t0);
    const values = pts.map(p => p.value);
    let lo = Math.min(...values) - 1, hi = Math.max(...values) + 1;
    const showLimit = typeof limit === 'number' && hi >= limit - 8;
    if (showLimit) hi = Math.max(hi, limit + 1);
    const x = p => pad + (isoDate(p.date).getTime() - t0) / span * (W - 2 * pad);
    const y = v => pad + (hi - v) * (H - 2 * pad) / ((hi - lo) || 1);
    const line = pts.map((p, i) => `${i ? 'L' : 'M'}${x(p).toFixed(1)},${y(p.value).toFixed(1)}`).join(' ');
    const last = pts[pts.length - 1];
    const area = `${line} L${x(last).toFixed(1)},${H} L${x(pts[0]).toFixed(1)},${H} Z`;
    const label = `${t('db_trend_label')}: ${shortDate(pts[0].date)} ${signedHours(pts[0].value)} … ${shortDate(last.date)} ${signedHours(last.value)}`;
    const limitLine = showLimit ? `<line data-spark-limit x1="${pad}" x2="${W - pad}" y1="${y(limit).toFixed(1)}" y2="${y(limit).toFixed(1)}" style="stroke:var(--error)" stroke-width="1.5" stroke-dasharray="5 4"/>` : '';
    return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${escapeHtml(label)}" data-sparkline preserveAspectRatio="none" style="height:${H}px">
            <title>${escapeHtml(label)}</title>${limitLine}
            <path d="${area}" style="fill:var(--primary)" fill-opacity="0.10"/>
            <path d="${line}" fill="none" style="stroke:var(--primary)" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/>
            <circle cx="${x(last).toFixed(1)}" cy="${y(last.value).toFixed(1)}" r="4" style="fill:var(--primary)"/></svg>
        <div class="axis" aria-hidden="true"><span>${escapeHtml(shortDate(pts[0].date))}</span><span>${escapeHtml(t('db_trend_today'))} ${escapeHtml(shortDate(last.date))}</span></div>`;
}

// Ring of the remote quota: full circle = 100 % of the target hours, marker at the user's own quota.
function ringSvg(pct, quota, status) {
    const size = 128, width = 12, r = (size - width) / 2, c = 2 * Math.PI * r, mid = size / 2;
    const frac = Math.max(0, Math.min(pct, 100)) / 100;
    const color = {ok: '--success', warn: '--warning', err: '--error'}[status] || '--primary';
    const ang = 2 * Math.PI * Math.max(0, Math.min(quota, 100)) / 100 - Math.PI / 2;
    const at = rad => [(mid + rad * Math.cos(ang)).toFixed(1), (mid + rad * Math.sin(ang)).toFixed(1)];
    const [ix, iy] = at(r - width / 2 - 4), [ox, oy] = at(r + width / 2 + 2);
    return `<svg viewBox="0 0 ${size} ${size}" aria-hidden="true" data-ring>
        <circle cx="${mid}" cy="${mid}" r="${r}" fill="none" style="stroke:var(--card)" stroke-width="${width}"/>
        <circle data-ring-value cx="${mid}" cy="${mid}" r="${r}" fill="none" style="stroke:var(${color})" stroke-width="${width}" stroke-linecap="${frac > 0 ? 'round' : 'butt'}"
            stroke-dasharray="${(c * frac).toFixed(1)} ${c.toFixed(1)}" transform="rotate(-90 ${mid} ${mid})"/>
        <line data-ring-marker x1="${ix}" y1="${iy}" x2="${ox}" y2="${oy}" style="stroke:var(--text)" stroke-width="3" stroke-linecap="round"/></svg>`;
}

// Remote and office hours per calendar week, stacked bars.
function weekBarsSvg(weeks) {
    if (!weeks || !weeks.length) return '';
    const W = 260, H = 96, top = 4, base = 76, n = weeks.length, slot = W / n, bw = Math.min(46, slot * 0.72);
    const max = Math.max(40, ...weeks.map(w => w.total || 0));
    const h = v => (base - top) * v / max;
    const label = `${t('db_bars_label')}: ` + weeks.map(w => tp('db_bar_text', {week: w.week, remote: nf(w.remote, 2), office: nf(w.office, 2)})).join('; ');
    const bars = weeks.map((w, i) => {
        const x = (slot * i + (slot - bw) / 2).toFixed(1), hr = h(w.remote), ho = h(w.office);
        return `<rect data-bar-remote x="${x}" y="${(base - hr).toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(0, hr).toFixed(1)}" rx="2" style="fill:var(--remote)"/>
            <rect data-bar-office x="${x}" y="${(base - hr - ho).toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(0, ho).toFixed(1)}" rx="2" style="fill:var(--office)"/>
            <text x="${(slot * i + slot / 2).toFixed(1)}" y="${H - 4}" text-anchor="middle" font-size="11" style="fill:var(--faint)">${i ? '' : escapeHtml(t('db_week')) + ' '}${w.week}</text>`;
    }).join('');
    return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${escapeHtml(label)}" data-week-bars>
            <title>${escapeHtml(label)}</title>
            <line x1="0" x2="${W}" y1="${base + 0.5}" y2="${base + 0.5}" style="stroke:var(--line)"/>${bars}</svg>
        <ul class="legend"><li><span class="swatch swatch-sq" style="background:var(--remote)"></span>${escapeHtml(t('remote_word'))}</li><li><span class="swatch swatch-sq" style="background:var(--office)"></span>${escapeHtml(t('legend_office'))}</li></ul>`;
}

const CAL_LEGEND = ['remote', 'office', 'mixed', 'red', 'yellow', 'flex_day', 'leave', 'free', 'none', 'future'];
const CAL_DOT = {remote: 'd-remote', office: 'd-office', mixed: 'd-mixed', red: 'd-red', yellow: 'd-yellow', flex_day: 'd-flex_day',
                 leave: 'd-leave', free: 'd-free', none: 'd-none', future: 'd-future'};

// What the dot of a day shows: an open finding wins, a weekend without entry has none.
function calendarDot(day) {
    if (day.level) return day.level;
    if (day.kind === 'free' && day.weekday >= 5) return null;
    return day.kind;
}

function calendarHtml(days) {
    if (!days || !days.length) return '';
    // 1 January 2024 was a Monday: the header Mo..So in the language of the page
    const heads = [...Array(7)].map((_, i) => new Intl.DateTimeFormat(locale(), {weekday: 'short'})
        .format(new Date(2024, 0, 1 + i)).replace('.', '').slice(0, 2));
    const used = new Set();
    const cells = [];
    for (let i = 0; i < days[0].weekday; i++) cells.push('<td></td>');
    days.forEach(d => {
        const dot = calendarDot(d);
        if (dot) used.add(dot);
        const cls = ['cal-day', d.weekday >= 5 ? 'we' : '', d.level ? (d.level === 'red' ? 'lvl-red' : 'lvl-yellow') : '', d.today ? 'is-today' : '']
            .filter(Boolean).join(' ');
        const words = [dot ? t('cal_' + dot) : '', d.today ? t('cal_today') : ''].filter(Boolean).join(', ');
        cells.push(`<td><div class="${cls}" data-cal-day="${escapeHtml(d.date)}" data-kind="${escapeHtml(d.kind)}"${d.level ? ` data-level="${escapeHtml(d.level)}"` : ''}>
            <span aria-hidden="true">${d.day}</span><span class="sr-only">${escapeHtml(dayShort(d.date))}${words ? ': ' + escapeHtml(words) : ''}</span>
            ${dot ? `<span class="dot ${CAL_DOT[dot]}" aria-hidden="true"></span>` : ''}</div></td>`);
    });
    while (cells.length % 7) cells.push('<td></td>');
    const rows = [];
    for (let i = 0; i < cells.length; i += 7) rows.push(`<tr>${cells.slice(i, i + 7).join('')}</tr>`);
    const legend = CAL_LEGEND.filter(k => used.has(k) || ['remote', 'office', 'red', 'yellow', 'free'].includes(k))
        .map(k => `<li><span class="swatch ${CAL_DOT[k]}"></span>${escapeHtml(t('cal_' + k))}</li>`).join('');
    return `<table class="cal" data-calendar><thead><tr>${heads.map((h, i) => `<th scope="col"${i >= 5 ? ' class="we"' : ''}>${escapeHtml(h)}</th>`).join('')}</tr></thead>
        <tbody>${rows.join('')}</tbody></table><ul class="legend" aria-hidden="true">${legend}</ul>`;
}

// ── statement check: open items (all months) ──
function allFindings() {
    const out = [];
    Object.keys(statementChecks()).sort().forEach(key => {
        const [year, month] = key.split('-').map(Number);
        out.push(...monthFindings(year, month));
    });
    return out;
}
function openFindingDays() { return new Set(allFindings().filter(f => !f.acknowledged).map(f => f.date)).size; }

const ICON_ALERT = '<svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="10" fill="currentColor"/><path d="M12 7v6" style="stroke:var(--surface)" stroke-width="2.4" stroke-linecap="round"/><circle cx="12" cy="16.8" r="1.4" style="fill:var(--surface)"/></svg>';
const ICON_WARN = '<svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3L2 20h20z" fill="currentColor" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/><path d="M12 9.5v5" style="stroke:var(--surface)" stroke-width="2.2" stroke-linecap="round"/><circle cx="12" cy="17.3" r="1.3" style="fill:var(--surface)"/></svg>';
const ICON_CHECK = '<svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>';
const ICON_PEN = '<svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16z" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/></svg>';
const ICON_HOME = '<svg width="15" height="15" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 11l8-7 8 7v9h-5v-6H9v6H4z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/></svg>';
const ICON_OFFICE = '<svg width="15" height="15" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 21V5l8-2v18M13 9h6v12M3 21h18M8 8h2M8 12h2M8 16h2M16 13h1M16 17h1" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>';

// One open (or checked) finding with "Bearbeiten" and "Geprüft" / "Rückgängig".
function openItemHtml(f) {
    const level = f.acknowledged ? 'acked' : (f.level === 'red' ? 'red' : 'yellow');
    const cls = {red: 'op op-red', yellow: 'op op-yellow', acked: 'op op-acked'}[level];
    const icon = {red: 'op-icon op-icon-red', yellow: 'op-icon op-icon-yellow', acked: 'op-icon op-icon-acked'}[level];
    const title = `${dayTitle(f.date)}${f.acknowledged ? '' : ' · ' + t(level === 'red' ? 'level_red' : 'level_yellow')}`;
    const date = escapeHtml(f.date), code = escapeHtml(f.code);
    return `<div class="${cls}" data-open-item="${date}|${code}" data-level="${escapeHtml(f.level)}">
        <span class="${icon}">${f.acknowledged ? ICON_CHECK : (level === 'red' ? ICON_ALERT : ICON_WARN)}</span>
        <div class="op-text"><b>${escapeHtml(title)}</b><span>${escapeHtml(findingText(f))}${f.acknowledged ? ' (' + escapeHtml(t('chk_acked')) + ')' : ''}</span></div>
        <div class="op-actions">
            <button type="button" class="btn btn-outline btn-sm" onclick="editDay('${date}')" aria-label="${escapeHtml(tp('db_edit_aria', {day: dayTitle(f.date)}))}">${ICON_PEN}${escapeHtml(t('db_edit'))}</button>
            <button type="button" class="btn btn-outline btn-sm" onclick="handleCheckAck('${date}', '${code}', ${!f.acknowledged})"
                aria-label="${escapeHtml((f.acknowledged ? t('chk_unack') : t('chk_ack_aria')) + ': ' + dayTitle(f.date) + ' ' + findingText(f))}">${f.acknowledged ? '' : ICON_CHECK}${escapeHtml(t(f.acknowledged ? 'chk_unack' : 'chk_ack'))}</button>
        </div></div>`;
}

// "Bearbeiten" of a flagged day: the first entry of that day in the form, or a new entry for that day.
function editDay(datum) {
    const entries = ((trackerState && trackerState.daily_records) || {})[datum];
    const list = (Array.isArray(entries) ? entries : (entries ? [entries] : [])).filter(e => e && e.id)
        .sort((a, b) => (a.startTime || '').localeCompare(b.startTime || ''));
    if (list.length) handleEdit(list[0].id);
    else openEntryDialog(datum);
}

function renderOpenItems() {
    const findings = allFindings();
    const open = findings.filter(f => !f.acknowledged), done = findings.filter(f => f.acknowledged);
    const days = new Set(open.map(f => f.date)).size;
    const badge = document.getElementById('nav-open-badge');
    if (badge) {
        badge.classList.toggle('hidden', !days);
        badge.innerHTML = days ? `<span aria-hidden="true">${days}</span><span class="sr-only">${escapeHtml(tp('nav_open_badge', {n: days}))}</span>` : '';
    }
    const none = `<p class="text-sm muted" data-open-none>${escapeHtml(t('db_open_none'))}</p>`;
    const hint = open.length ? `<p class="text-sm muted mt-3">${escapeHtml(t('db_open_hint'))}</p>` : '';
    const count = document.getElementById('db-open-count');
    if (count) count.textContent = days ? (days === 1 ? t('db_open_one_day') : tp('db_open_days', {n: days})) : '';
    const card = document.getElementById('db-open-list');
    if (card) {
        const shown = open.slice(0, 3);
        const more = open.length > shown.length
            ? `<p class="mt-2"><button type="button" class="link-btn" onclick="showView('open')">${escapeHtml(tp('db_open_more', {n: open.length - shown.length}))}</button></p>` : '';
        card.innerHTML = open.length ? shown.map(openItemHtml).join('') + more + hint : none;
    }
    const list = document.getElementById('open-list');
    if (list) {
        list.innerHTML = (open.length ? open.map(openItemHtml).join('') + hint : none)
            + (done.length ? `<details class="mt-4" data-open-checked><summary class="text-sm font-semibold" style="cursor:pointer;padding:.75rem 0">${escapeHtml(tp('open_checked', {n: done.length}))}</summary>${done.map(openItemHtml).join('')}</details>` : '');
    }
}

function locationTag(rec) {
    const loc = entryLocation(rec);
    if (loc === 'remote') return `<span class="tag tag-remote">${ICON_HOME}${escapeHtml(t('remote_word'))}</span>`;
    if (loc === 'office') return `<span class="tag tag-office">${ICON_OFFICE}${escapeHtml(t('badge_office'))}</span>`;
    return `<span class="tag tag-mixed">${ICON_HOME}${ICON_OFFICE}${escapeHtml(t('badge_mixed'))}</span>`;
}

// "Letzte Einträge": the newest entries of the month shown (day balance = net of the day - its target hours).
function recentEntriesHtml(records, calendarDays) {
    if (!records.length) return `<p class="text-sm muted">${escapeHtml(t('no_entries'))}</p>`;
    const target = {};
    (calendarDays || []).forEach(d => { target[d.date] = d.target; });
    const dayNet = {};
    records.forEach(r => { dayNet[r.datum] = (dayNet[r.datum] || 0) + entryNetSeconds(r) / 3600; });   // as the IZ
    const findingsByDay = {};
    allFindings().filter(f => !f.acknowledged).forEach(f => { (findingsByDay[f.date] = findingsByDay[f.date] || []).push(f); });
    const rows = records.slice().sort((a, b) => b.datum.localeCompare(a.datum) || compareStart(a, b)).slice(0, 5);
    const industrial = industrialByDay(records);       // the day value needs all entries of the day, not only the rows shown
    const seen = new Set();
    const body = rows.map(r => {
        const first = !seen.has(r.datum);
        seen.add(r.datum);
        const f = (findingsByDay[r.datum] || [])[0];
        const note = f ? `<br><span class="fl ${f.level === 'red' ? 'fl-red' : 'fl-yellow'}">${f.level === 'red' ? '⛔' : '⚠'} ${escapeHtml(findingText(f))}</span>` : '';
        const iz = industrialHtml(r, industrial[r.datum]);
        const balance = first && r.datum in target ? signedDelta(dayNet[r.datum] - target[r.datum]).replace('h', ' h') : '';
        return `<tr data-recent="${escapeHtml(r.datum)}">
            <td style="white-space:nowrap"><strong>${escapeHtml(dayShort(r.datum))}</strong></td>
            <td>${locationTag(r)}</td>
            <td class="col-opt"><span class="iz-line" data-iz-line><span style="white-space:nowrap">${escapeHtml(r.startTime || '')}–${escapeHtml(r.endTime || '')}</span>${iz.mark}</span>${iz.split ? `<span class="iz-line mt-1">${iz.split}</span>` : ''}${note}</td>
            <td class="num"><strong>${centiText(secondsToCenti(entryNetSeconds(r)))} h</strong></td>
            <td class="num col-opt">${centiText(secondsToCenti(entryRemoteSeconds(r)))} h</td>
            <td class="num">${balance}</td></tr>`;
    }).join('');
    return `<table class="tbl" data-recent-table><thead><tr><th scope="col">${escapeHtml(t('date'))}</th><th scope="col">${escapeHtml(t('col_place'))}</th>
        <th scope="col" class="col-opt">${escapeHtml(t('col_time'))}</th><th scope="col" class="num">${escapeHtml(t('col_actual'))}</th>
        <th scope="col" class="num col-opt">${escapeHtml(t('remote_word'))}</th><th scope="col" class="num">${escapeHtml(t('col_balance'))}</th></tr></thead><tbody>${body}</tbody></table>`;
}

function viewRecords() {
    const dr = (trackerState && trackerState.daily_records) || {};
    const viewMonthNum = MONATS_NUMMERN[trackerState.view_month] || 1;
    const viewYear = Number(trackerState.view_year || trackerState.aktuelles_jahr);
    const prefix = `${viewYear}-${String(viewMonthNum).padStart(2, '0')}-`;
    const out = [];
    Object.entries(dr).forEach(([day, v]) => {
        if (!day.startsWith(prefix)) return;
        (Array.isArray(v) ? v : [v]).forEach(r => { if (r && typeof r === 'object' && r.datum) out.push(r); });
    });
    return out;
}

function renderDashboard() {
    const db = dashboardData();
    if (!db || !document.getElementById('view-overview')) return;
    const month = monthYearLabel(db.year, db.month);
    const monthOnly = monthLabel(MONTH_NAMES_DE[db.month - 1]);

    // Gleitzeit heute
    const m = flexMonitor();
    const value = document.getElementById('db-flex-value');
    const sub = document.getElementById('db-flex-sub'), foot = document.getElementById('db-flex-foot');
    if (m) {
        value.innerHTML = `${escapeHtml(signedShort(m.current))}<small>h</small>`;
        value.dataset.status = m.status || '';
        setPill('db-flex-pill', FLEX_PILLS[m.status] || FLEX_PILLS.ok);
        sub.textContent = tp('db_statement_line', {date: shortDate(m.statement.key_date), balance: signedHours(m.statement.total)});
        const parts = [];
        if ((m.changes || []).some(c => c.kind === 'after')) parts.push(tp('db_since_line', {delta: signedDelta(m.since_statement)}));
        parts.push(tp('db_limit_line', {limit: m.limit}));
        if (m.over_by > 0) parts.push(tp('fmon_over_now', {over: nf(m.over_by, 2)}));
        const red = openRedDays().length;
        foot.innerHTML = escapeHtml(parts.join(' · ')) + (red ? `<br><span class="fl fl-red">⚠ ${escapeHtml(tp(red === 1 ? 'fmon_statement_incomplete_one' : 'fmon_statement_incomplete', {n: red}))}</span>` : '');
    } else {
        value.textContent = '–';
        setPill('db-flex-pill', null);
        sub.textContent = t('db_no_flex');
        foot.textContent = '';
    }
    document.getElementById('db-sparkline').innerHTML = sparklineSvg(db.flex_trend, m ? m.limit : null);

    // Remote-Quote
    const q = db.quota || {};
    const ring = document.getElementById('db-ring');
    const pct = Number(q.used_pct) || 0;
    ring.innerHTML = ringSvg(pct, Number(q.quota) || 0, q.status) +
        `<div class="ring-label" aria-hidden="true"><span class="ring-pct">${nf(pct, 0)} %</span><span class="ring-of">${escapeHtml(tp('db_of', {q: nf(q.quota || 0, 0)}))}</span></div>`;
    ring.setAttribute('aria-valuenow', Math.min(100, pct).toFixed(1));
    ring.setAttribute('aria-valuetext', tp('db_quota_text', {pct: nf(pct, 1), q: nf(q.quota || 0, 0), remote: hoursText(q.remote || 0), max: hoursText(q.max_remote || 0)}));
    setPill('db-quota-pill', QUOTA_PILLS[q.status] || null);
    document.getElementById('db-quota-remote').textContent = hoursText(q.remote || 0);
    const room = document.getElementById('db-quota-room');
    room.textContent = (q.room || 0) < 0 ? `${t('db_over')}: ${hoursText(-q.room)}` : hoursText(q.room || 0);
    room.style.color = (q.room || 0) < 0 ? 'var(--error)' : '';

    // Stunden <Monat>
    const h = db.hours || {};
    document.getElementById('card-hours-title').textContent = tp('db_hours', {month: monthOnly});
    const inMonth = db.today && db.today.startsWith(`${db.year}-${String(db.month).padStart(2, '0')}`);
    document.getElementById('db-hours-actual').textContent = nf(h.actual || 0, 2);
    document.getElementById('db-hours-target').textContent = inMonth
        ? tp('db_until_today', {h: nf(h.target_to_date || 0, 0)}) : tp('db_of_month', {h: nf(h.target_month || 0, 0)});
    document.getElementById('db-weeks').innerHTML = `<div class="bars">${weekBarsSvg(db.weeks)}</div>`;

    // Kalender
    document.getElementById('card-cal-title').textContent = tp('db_calendar', {month});
    document.getElementById('db-calendar').innerHTML = calendarHtml(db.calendar);

    // Letzte Einträge
    document.getElementById('db-recent').innerHTML = recentEntriesHtml(viewRecords(), db.calendar);
}

applyDarkMode();   // before the state arrives: stored choice or system setting
if (window.matchMedia) {
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    const onSchemeChange = () => { applyDarkMode(); };
    if (mq.addEventListener) mq.addEventListener('change', onSchemeChange);
}

window.addEventListener('DOMContentLoaded', () => {
    showView(viewFromHash(), {focus: false});
    loadState();
    const today = localToday();
    document.getElementById('input-date').value = today;
    restoreLastLocation();
    ['input-date', 'input-start', 'input-end', 'input-pause'].forEach(id =>
        document.getElementById(id).addEventListener('input', updateFlexPreview));
});
