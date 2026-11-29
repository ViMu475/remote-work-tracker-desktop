"""Serves the app with the clock frozen at the demo "today" (Monday 25.11.2030 10:00), for the screenshots.

    RW_DATA_FILE=<demo.json> PORT=5095 venv/bin/python tools/screenshots/serve_demo.py

Only for screenshots of FICTIONAL demo data (see make_demo.py); never point it at real data.
"""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
os.environ.setdefault('RW_NO_BROWSER', '1')

from freezegun import freeze_time            # noqa: E402

with freeze_time('2030-11-25 10:00:00', tick=True):
    from app import app                      # noqa: E402
    import routes.api as api                 # noqa: E402
    api.state_service.data_file = os.environ['RW_DATA_FILE']
    app.run(host='127.0.0.1', port=int(os.environ.get('PORT', '5095')), debug=False, use_reloader=False)
