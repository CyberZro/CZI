# CyberZro Intelligence operations

## Test a checkout before installing

Target Garuda Linux Mokka with KDE Plasma 6 and a regular user. The development
host is not a substitution for testing that workstation.

| Command | Expected output and effect |
| --- | --- |
| `cat /etc/os-release` | Installed OS/version. Read-only. |
| `plasmashell --version` | Installed Plasma version. Read-only. |
| `printf '%s\n' "$XDG_SESSION_TYPE"` | `wayland` or `x11` for the active desktop. |
| `pacman -Q python pyside6 qt6-base` | Installed package versions. Missing packages are reported. |
| `python -c 'import sqlite3; from PySide6.QtCore import qVersion; print(sqlite3.sqlite_version, qVersion())'` | SQLite and Qt runtime versions. No app data created. |

Python 3.11+, an OS timezone database, system CA certificates and Qt 6.8+
are required. The GUI uses Qt Core, Gui and Widgets. Headless commands use
only the Python standard library. Use the official Arch
[pyside6 package](https://archlinux.org/packages/extra/x86_64/pyside6/)
if needed. Follow normal Garuda upgrade practice for system package changes
and do not perform a partial Arch upgrade. The portable Python distribution
instead declares PySide6 Essentials and the setuptools build backend. The
native publication requires no browser engine, GPU or server.

Run `PYTHONPATH=src python3 -m czi` from the repository root to open the
Front Page. It creates owner-only local CZI data and an initial SQLite schema.
Click **Refresh sources** to start the worker. Closing during a run requests
cancellation. Completed source transactions are retained. Interrupted runs
are marked on the next collection lease acquisition.

## Optional browser publication

Start the read-only loopback bridge. The checkout includes a prebuilt
`web/dist/`, so running it does not need Node.js.

```sh
PYTHONPATH=src python3 -m czi web --port 8765
```

After changing anything under `web/`, rebuild with Node.js/npm and commit the
new `web/dist/` together with its source.

```sh
cd web
npm ci
npm run typecheck
npm run build
```

Open `http://127.0.0.1:8765/`. Stop the server with Ctrl+C. The server reads
the same XDG SQLite database as the native application; it does not refresh
publishers, expose native private notes, or accept writes. It does return your
native tags, saved flag and reading state with each story. A missing `web/dist/`
is an explicit startup error, not a reason to fetch or generate source stories.

For interface development, keep the bridge running and execute `npm run dev`
from `web/`. Open `http://127.0.0.1:5173/`. The Vite proxy rewrites API request
Host headers to the bridge port. `npm run preview` serves a built interface at
`http://127.0.0.1:4173/`, but the production `czi web` server remains the
required API endpoint; preview proxying is not configured.

The production browser registers a shell service worker. API responses are
always network reads and are never service-worker cached. A successful edition
is separately cached for offline recovery. Browser saved/read/theme state uses
browser-local storage and is not synchronized with native notes or review state.

## Verification commands

These commands are release checks, not a record that they have passed. Run them
from the checkout after installing the relevant dependencies. Collection tests
use fixtures and do not contact publishers.

```sh
PYTHONPATH=src python3 -B -m unittest discover -s tests -v
QT_QPA_PLATFORM=offscreen PYTHONPATH=src python3 -B -m unittest discover -s tests -p test_ui.py -v
npm --prefix web run typecheck
npm --prefix web run build
```

Visual verification remains a separate gate: inspect the front page and an open
reader at 1440×900, 1920×1080 and 390×844 in both themes; probe console/page
errors, internal assets, broken images, horizontal overflow, reader measure,
navigation, search, saved reading and offline/error behavior. Do not infer these
results from a successful build.

## Optional desktop installation

Review destinations first. For an upgrade, quit CZI and stop both optional
units with `systemctl --user stop cyberzro-intelligence.timer
cyberzro-intelligence.service`. Stopping only the timer leaves a pending retry
running. Then take a verified backup and move the prior `czi-app/czi` and
`czi-app/web` directories aside.

```sh
install -d -m 0700 "$HOME/.local/share/czi-app"
install -d "$HOME/.local/bin" "${XDG_DATA_HOME:-$HOME/.local/share}/applications"
install -d "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
cp -a src/czi "$HOME/.local/share/czi-app/"
install -d "$HOME/.local/share/czi-app/web"
cp -a web/dist "$HOME/.local/share/czi-app/web/"
install -m 0755 packaging/czi "$HOME/.local/bin/czi"
install -m 0644 packaging/desktop/cyberzro-intelligence.desktop "${XDG_DATA_HOME:-$HOME/.local/share}/applications/"
install -m 0644 packaging/desktop/cyberzro-intelligence.svg "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps/"
```

These commands copy source, browser edition, launcher and icon into the
user's profile. Omit the two `web` lines if you do not use `czi web`. The
launcher uses the system Python in isolated import mode with the installed
CZI directory added to its import path. The desktop entry requires `czi` on
the graphical session's PATH. If missing, use `"$HOME/.local/bin/czi"` or
put its absolute path in the installed entry's `Exec` and `TryExec`. A tray is
optional. Always-on-top is a compositor request, not a Wayland guarantee.

## Scheduling

Enable application-open scheduling in Settings to opt in. It checks
periodically and catches up the same day after wake after 09:30 Central.
A day is consumed once a run collects from at least one source and writes its
digest. Otherwise, including after a cancelled or interrupted run, the open
application tries that day again after 15 minutes. If the network comes up
during a run, sources that had no connection are tried once more at the end.
Publisher backoff still applies. Manual refresh remains available. A scheduled
time is a start target, not a completion guarantee.

The packaged timer is optional and disabled until installed and enabled.
Verify its calendar expression first. The timer selects the most recent due
Central day after a missed invocation. App and timer share a slot and lease
when they use the same `XDG_DATA_HOME`. No user lingering or system-wide
changes are required.

```sh
systemd-analyze calendar '*-*-* 09:30:00 America/Chicago'
install -d "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
install -m 0644 packaging/systemd-user/cyberzro-intelligence.service "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/"
install -m 0644 packaging/systemd-user/cyberzro-intelligence.timer "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/"
systemctl --user daemon-reload
systemctl --user enable --now cyberzro-intelligence.timer
systemctl --user list-timers cyberzro-intelligence.timer
journalctl --user -u cyberzro-intelligence.service --no-pager -n 30
```

Expected results are the next Central 09:30 time, the new user timer entry
and its service outcome after invocation. Enabling the timer can trigger a
persistent catch-up. The service waits up to a minute for DNS before it
starts, which covers a catch-up at login before the network is up. Exit 3
means partial collection and a possible partial digest, and the service
treats it as success. Exit 2 denotes failure or a rejected operation, or that
another collection is already running. The service tries again 10 minutes
later, at most six times in two hours of awake time. Logging out drops a
pending retry, so the timer also checks the due day two minutes after each
login. To retry at once after six failures, run `systemctl --user reset-failed
cyberzro-intelligence.service` and start the service. Offline mode also exits
2, so disable the timer if you intend to stay offline.

## Collection and archive operations

| Command | Output/effect |
| --- | --- |
| `czi status` | JSON with attempted and successful timestamps, source health and backoff. No fetch. |
| `czi refresh` | Bounded live refresh if offline mode is off. Writes local observations and possibly a digest. |
| `czi check` | Quick and foreign-key integrity checks. Expected `ok`. |
| `czi archive --month 2026-12` | Local report and revision IDs. |
| `czi import ./history.md --date 2026-12-02 --provenance "Owner briefing"` | Archives exact original bytes. Imported claims stay unverified. |
| `czi import ./correction.txt --format text --date 2026-12-02 --provenance "Owner correction" --corrects 1` | Adds a correction linked to revision 1 if the date matches. |
| `czi export 1 ./original.md --format original` | Exports a preserved original when present, with no overwrite. |
| `czi export-period --from 2026-12-01 --to 2026-12-31 ./december.json` | Exports all revisions in the range to a new JSON file. |
| `czi backup ./czi-backup.sqlite3` | Writes a consistent integrity-checked SQLite backup to a new owner-only file. |

Single report JSON import uses `czi.report.v1` with an exact date, format
`markdown` or `text`, and a string body. The import uses the explicit
provenance label. Period export `czi.archive.v1` is an archival interchange
format, not a bulk import. CZI shows Markdown literally. Other renderers
have their own permissions and may load resources.

## Failure recovery and rollback

1. Check Source Health or `czi status`. Resolve connectivity using existing
   system controls or wait for publisher backoff. Do not override routing or
   disable TLS. Cache can be moved aside with all instances stopped.
2. Back up before a software update. SQLite backups include the evidence,
   reviews and archive. Optionally preserve `preferences.json` separately.
3. To restore, stop the timer and its service, quit all CZI processes, and
   verify that no instance is active. Move the entire CZI-specific XDG data
   directory aside, including WAL/SHM files. Create a mode-0700 replacement
   directory. Install the backup as `intelligence.sqlite3` with mode 0600
   and run `czi check` before reopening. Never replace a live database.
4. To roll back an incompatible migration, use matching old code and a
   pre-migration backup. For uninstall, remove only installed CZI code,
   launcher, icon and desktop entry. Preserve local data by default.

```sh
systemctl --user disable --now cyberzro-intelligence.timer
systemctl --user stop cyberzro-intelligence.service
rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/cyberzro-intelligence.timer" "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/cyberzro-intelligence.service"
systemctl --user daemon-reload
```

These rollback commands stop and remove only the optional CZI user units.
The GUI and local data remain intact.
