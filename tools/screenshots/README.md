# Feature screenshots (German, fictional demo data)

The screenshots show the app with INVENTED data only: year 2030, round values, "today" fixed to
Monday 25.11.2030. Never point these tools at a real state file; the images stay outside the repository
(`tools/check_privacy.py` forbids image files here).

1. Demo state, built through the app's own API:
   `venv/bin/python tools/screenshots/make_demo.py /tmp/demo/demo.json`
2. Fictional time statement for the import screenshot:
   `venv/bin/python tools/screenshots/make_statement.py /tmp/demo/TimeStatement_20301101_20301122.pdf`
3. Screenshots (needs a Python with Playwright and its Firefox; the app runs with the frozen clock, `serve_demo.py`).
   The last argument is the language: `en` for the README of this repository, `de` for German material.
   `python3 tools/screenshots/take_shots.py "$PWD" "$PWD/venv/bin/python" /tmp/demo ~/Pictures/Screenshots/RemoteWork-Features/desktop/raw-en en`
4. Store images with a German heading (1080 x 1920, for the phone screenshots of the Android app):
   `venv/bin/python tools/screenshots/compose_store.py <raw-dir> <out-dir>`

Story of the data: flextime grew from +22 h (July) to +41.50 h in November, so the monitor is red, says
the supervisor has to be informed and plans 25.–29.11. with at most 7.70 h a day (leave by 16:12).
Remote on Mondays and on Thursdays of even ISO weeks, so the quarters stay below the remote limit.
Times to the second (1.3.2): Wed 20.11. is one mixed entry with 3:31:12 remote (3.52 + 4.48 = 8.00 decimal hours),
Thu 21.11. is 07:41:27–16:11:45 at the office (8:00:18 = 8.01 decimal hours, within the 18 s precision of the
statement's 8.00 h, so the flextime stays +41.50 h), Fri 22.11. has two entries, the morning remote and the
afternoon at the office (4.24 + 3.76 = 8.00 decimal hours). The entry list (`07-day-history`) shows them.
README images: the English raw shots halved (`02-flextime-and-plan` = `02-flextime` above `03-plan`,
`05-entries-industrial-time` = `07-day-history`).
The Android app uses the same data (`androidApp/src/androidTest/.../screenshots/DemoData.kt` there).
