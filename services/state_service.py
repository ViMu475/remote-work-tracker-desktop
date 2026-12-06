import json
import os
import shutil
import threading
from fractions import Fraction
from datetime import datetime, timezone
from config import Config
from services import dashboard, flex_monitor
from services.calculation import (
    get_current_month_from_system, 
    get_quartal_for_month, 
    berechne_soll_stunden_monat,
    check_time_overlap,
    is_working_day_valid,
    calculate_net_hours,
    soll_sekunden_monat,
)
from services.timeexact import entry_net_seconds, entry_remote_seconds, hours_exact, ratio, round_half_away

class StateService:
    def __init__(self, data_file=Config.DATA_FILE):
        self.data_file = data_file

    def get_initial_state(self):
        current_month, current_year = get_current_month_from_system()
        current_quartal = get_quartal_for_month(current_month, current_year)

        return {
            'individuelle_quote_prozent': Config.BASIS_QUOTE_PROZENT,
            'soll_stunden_pro_tag': Config.SOLL_STUNDEN_PRO_TAG,
            'aktuelles_jahr': current_year,
            'current_quartal': current_quartal,
            'aktueller_monat': current_month,
            'dark_mode': False,
            'language': 'de',
            'monatliche_historie': [],
            'gleitzeit_verlauf': [],
            'daily_records': {},
            'current_month_data': {
                'monat': current_month,
                'jahr': current_year,
                'soll_stunden_gesamt': 0.0,
                'ist_remote_stunden_laufend': 0.0,
                'ist_arbeitszeit_laufend': 0.0,
                'max_remote_stunden': 0.0,
                'individuelle_quote': Config.BASIS_QUOTE_PROZENT
            }
        }

    def load_state(self):
        if os.path.exists(self.data_file):
            try:
                with open(self.data_file, 'r', encoding='utf-8') as f:
                    state = json.load(f)
                    
                    # Ensure defaults
                    if 'soll_stunden_pro_tag' not in state:
                        state['soll_stunden_pro_tag'] = Config.SOLL_STUNDEN_PRO_TAG
                    if 'dark_mode' not in state:
                        state['dark_mode'] = False
                    if 'language' not in state:
                        state['language'] = 'de'
                    if 'daily_records' not in state:
                        state['daily_records'] = {}
                    if not isinstance(state.get('monatliche_historie'), list):
                        state['monatliche_historie'] = []
                    if not isinstance(state.get('gleitzeit_verlauf'), list):
                        state['gleitzeit_verlauf'] = []
                    if not isinstance(state['daily_records'], dict):
                        state['daily_records'] = {}
                    # numbers the calculations rely on: fall back to the defaults when damaged
                    for key, default in (('soll_stunden_pro_tag', Config.SOLL_STUNDEN_PRO_TAG),
                                         ('individuelle_quote_prozent', Config.BASIS_QUOTE_PROZENT)):
                        value = state.get(key, default)
                        if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value \
                                or value in (float('inf'), float('-inf')):
                            state[key] = default

                    # Update current date info
                    system_month, system_year = get_current_month_from_system()
                    month_changed = (state.get('aktueller_monat') != system_month or
                                    state.get('aktuelles_jahr') != system_year)

                    state['aktueller_monat'] = system_month
                    state['aktuelles_jahr'] = system_year
                    state['current_quartal'] = get_quartal_for_month(system_month, system_year)

                    if not isinstance(state.get('current_month_data'), dict):
                        state['current_month_data'] = {}

                    if state.get('view_month') not in Config.MONATS_NUMMERN:
                        state['view_month'] = system_month
                    if isinstance(state.get('view_year'), bool) or not isinstance(state.get('view_year'), int):
                        state['view_year'] = system_year

                    # Migration logic for IDs (simplified from original)
                    changed = month_changed
                    dr = state.get('daily_records', {})
                    if isinstance(dr, dict):
                        for dkey, val in list(dr.items()):
                            if isinstance(val, dict):
                                rec = val
                                if 'id' not in rec:
                                    sid = f"{rec.get('datum', dkey)}|{rec.get('startTime', '')}|{rec.get('endTime', '')}|{int(datetime.now(timezone.utc).timestamp() * 1000)}"
                                    rec['id'] = sid
                                    changed = True
                                dr[dkey] = [rec]
                                changed = True
                            elif isinstance(val, list):
                                new_list = []
                                for rec in val:
                                    if isinstance(rec, dict) and 'id' not in rec:
                                        rec['id'] = f"{rec.get('datum', dkey)}|{rec.get('startTime', '')}|{rec.get('endTime', '')}|{int(datetime.now(timezone.utc).timestamp() * 1000)}"
                                        changed = True
                                    new_list.append(rec)
                                dr[dkey] = new_list
                        state['daily_records'] = dr

                    # The monthly totals must always describe the month that is being viewed.
                    # The stored copy can be stale (view switched, backup restored, ...), so
                    # never hand it out without recalculating.
                    try:
                        self.recalc_monthly_totals(state)
                    except Exception:
                        pass
                    if changed:
                        self.save_state(state)
                    return state
            except Exception as e:
                print(f"Fehler beim Laden: {e}")
                self._keep_unreadable_file()
        return self.get_initial_state()

    def _keep_unreadable_file(self):
        """A state file that cannot be read is replaced by a fresh state on the next save: keep a copy first."""
        try:
            if os.path.getsize(self.data_file) > 0:
                stamp = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
                shutil.copyfile(self.data_file, f"{self.data_file}.unreadable-{stamp}")
        except Exception as e:
            print(f"Fehler beim Sichern der unlesbaren Datei: {e}")

    def save_state(self, state):
        # Write to a temporary file next to the target and swap it in: a crash or a parallel reader
        # never sees a half-written state file.
        tmp_path = f"{self.data_file}.tmp-{os.getpid()}-{threading.get_ident()}"
        try:
            with open(tmp_path, 'w', encoding='utf-8') as f:
                json.dump(state, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, self.data_file)
            return True
        except Exception as e:
            print(f"Fehler beim Speichern: {e}")
            try:
                os.remove(tmp_path)
            except OSError:
                pass
            return False

    def calculate_quartal_totals(self, state):
        current_quartal = state.get('current_quartal', 'Q4/2025')
        quartal_monate = Config.QUARTALS_PLANUNG.get(current_quartal, [])
        try:   # 'Q4/2026' -> 2026: entries of the same months in OTHER years (kept imports) do not count
            quartal_jahr = int(str(current_quartal).split('/')[1])
        except (IndexError, ValueError):
            quartal_jahr = None

        quartal_remote = 0          # seconds, exact
        quartal_gesamt = 0
        quartal_soll = 0

        dr = state.get('daily_records', {}) or {}
        month_names_de = list(Config.MONATS_NUMMERN.keys())

        if isinstance(dr, dict):
            for date_key, val in dr.items():
                try:
                    date_obj = datetime.strptime(date_key, '%Y-%m-%d')
                    monat_name = month_names_de[date_obj.month - 1]

                    if monat_name in quartal_monate and (quartal_jahr is None or date_obj.year == quartal_jahr):
                        if isinstance(val, list):
                            for r in val:
                                if isinstance(r, dict):
                                    quartal_remote += entry_remote_seconds(r, allow_str=True)
                                    quartal_gesamt += entry_net_seconds(r, allow_str=True)
                except Exception:
                    pass

        for monat_name in quartal_monate:
            monat_nummer = Config.MONATS_NUMMERN[monat_name]
            quartal_soll += soll_sekunden_monat(state['aktuelles_jahr'], monat_nummer, state['soll_stunden_pro_tag'])

        return {
            'quartal_remote': hours_exact(quartal_remote),
            'quartal_gesamt': hours_exact(quartal_gesamt),
            'quartal_soll': hours_exact(quartal_soll),
            'quartal_quote': float(ratio(quartal_remote, quartal_soll) * 100) if quartal_soll > 0 else 0.0
        }

    def recalc_monthly_totals(self, state):
        total_remote = 0            # seconds, exact
        total_netto = 0
        dr = state.get('daily_records', {}) or {}

        view_month = state.get('view_month', state.get('aktueller_monat'))
        view_year = state.get('view_year', state.get('aktuelles_jahr'))
        view_month_num = Config.MONATS_NUMMERN.get(view_month, 1)

        if isinstance(dr, dict):
            for date_key, val in dr.items():
                try:
                    date_obj = datetime.strptime(date_key, '%Y-%m-%d')
                    if date_obj.year != view_year or date_obj.month != view_month_num:
                        continue
                except Exception:
                    continue

                if isinstance(val, list):
                    for r in val:
                        if isinstance(r, dict):
                            total_remote += entry_remote_seconds(r, allow_str=True)
                            total_netto += entry_net_seconds(r, allow_str=True)

        state['current_month_data']['ist_remote_stunden_laufend'] = hours_exact(total_remote)
        state['current_month_data']['ist_arbeitszeit_laufend'] = hours_exact(total_netto)

        soll_seconds = soll_sekunden_monat(view_year, view_month_num, state['soll_stunden_pro_tag'])
        soll = hours_exact(soll_seconds)
        quote = state['individuelle_quote_prozent']
        max_remote = hours_exact(round_half_away(soll_seconds * Fraction(str(quote)) / 100))

        state['current_month_data']['soll_stunden_gesamt'] = soll
        state['current_month_data']['max_remote_stunden'] = max_remote
        state['current_month_data']['individuelle_quote'] = quote
        state['current_month_data']['monat'] = view_month
        state['current_month_data']['jahr'] = view_year

        quartal_data = self.calculate_quartal_totals(state)
        state['quartal_data'] = quartal_data

        # the daily flextime monitor (balance today, forecast for the end of the month, plan): derived data
        try:
            state['flex_monitor'] = flex_monitor.compute(state)
        except Exception as e:          # never let the monitor break loading or saving
            print(f"Fehler in der Gleitzeit-Überwachung: {e}")
            state['flex_monitor'] = {'available': False}
        # the overview page (calendar, weeks, quota, flextime trend): derived data as well
        try:
            state['dashboard'] = dashboard.compute(state)
        except Exception as e:          # never let the overview break loading or saving
            print(f"Fehler in der Übersicht: {e}")
            state['dashboard'] = {}

    def initialisiere_monat(self, state, monat_name: str, should_save: bool = True):
        monat_nummer = Config.MONATS_NUMMERN[monat_name]
        soll_seconds = soll_sekunden_monat(state['aktuelles_jahr'], monat_nummer, state['soll_stunden_pro_tag'])
        soll = hours_exact(soll_seconds)
        quote = state['individuelle_quote_prozent']
        max_remote = hours_exact(round_half_away(soll_seconds * Fraction(str(quote)) / 100))

        state['aktueller_monat'] = monat_name

        if should_save:
            state['daily_records'] = {}
            state['current_month_data'] = {
                'monat': monat_name,
                'jahr': state['aktuelles_jahr'],
                'soll_stunden_gesamt': soll,
                'ist_remote_stunden_laufend': 0.0,
                'ist_arbeitszeit_laufend': 0.0,
                'max_remote_stunden': max_remote,
                'individuelle_quote': quote
            }
        else:
            self.recalc_monthly_totals(state)
            state['current_month_data']['soll_stunden_gesamt'] = soll
            state['current_month_data']['max_remote_stunden'] = max_remote
            state['current_month_data']['individuelle_quote'] = quote
