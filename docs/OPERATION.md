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
instead declares PySide6 Essentials and the setuptools build backend. No
browser engine, GPU or server is required.

Run `PYTHONPATH=src python -m czi` from the repository root to open the
dashboard. It creates owner-only local CZI data and an initial SQLite schema.
Click **Refresh sources** to start the worker. Closing during a run requests
cancellation. Completed source transactions are retained. Interrupted runs
are marked on the next collection lease acquisition.

## Optional desktop installation

Review destinations first. For an upgrade, quit CZI, stop the optional timer,
take a verified backup and move the prior `czi-app/czi` directory aside.

```sh
install -d -m 0700 "$HOME/.local/share/czi-app"
install -d "$HOME/.local/bin" "${XDG_DATA_HOME:-$HOME/.local/share}/applications"
install -d "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
cp -a src/czi "$HOME/.local/share/czi-app/"
install -m 0755 packaging/czi "$HOME/.local/bin/czi"
install -m 0644 packaging/desktop/cyberzro-intelligence.desktop "${XDG_DATA_HOME:-$HOME/.local/share}/applications/"
install -m 0644 packaging/desktop/cyberzro-intelligence.svg "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps/"
```

These commands copy source, launcher and icon into the user's profile. The
launcher uses the system Python in isolated import mode with the installed
CZI directory added to its import path. The desktop entry requires `czi` on
the graphical session's PATH. If missing, use `"$HOME/.local/bin/czi"` or
put its absolute path in the installed entry's `Exec` and `TryExec`. A tray is
optional. Always-on-top is a compositor request, not a Wayland guarantee.

## Scheduling

Enable application-open scheduling in Settings to opt in. It checks
periodically and catches up the same day after wake after 09:30 Central.
A failed scheduled attempt is not retried automatically. Manual refresh
remains available. A scheduled time is a start target, not a completion
guarantee.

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
persistent catch-up. Exit 3 means partial collection and a possible partial
digest. Exit 2 denotes failure or a rejected operation.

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
