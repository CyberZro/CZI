# CyberZro Intelligence (CZI)

CZI is a local-first daily cybersecurity, threat-intelligence and AI-security
publication for Linux. It organizes public research, defensive advisories and
release metadata across seven tracks in a native PySide6 broadsheet, with an
optional browser edition backed by the same SQLite store. Saved reading and the
report archive work offline. An observed source claim is not independent
verification, and a collection digest is not a technical investigation.

**Open the native publication from a checkout** with Python 3.11+ and PySide6 6.8+.

```sh
PYTHONPATH=src python3 -m czi
```

**Open the optional browser edition.** The browser server is read-only and binds
only to `127.0.0.1`. A prebuilt `web/dist/` is included. Node.js and npm are needed
only to rebuild it after changing `web/`.

```sh
PYTHONPATH=src python3 -m czi web
```

Open `http://127.0.0.1:8765/`. For browser development, keep that bridge running
and use `npm run dev` in `web/`; Vite serves the interface at
`http://127.0.0.1:5173/` and proxies read-only API reads to the bridge. Browser
saved/read/theme state stays in that browser. Native private notes do not cross
the browser API.

No sources are contacted on first launch or by browser edition synchronization.
Click **Refresh sources** in the native application, or use the existing CLI, when
ready to collect. The application-open scheduler is opt-in. Optional
`systemd --user` artifacts are never installed or enabled by CZI.

- [Operation, installation and recovery](docs/OPERATION.md)
- [Architecture and source policy](docs/ARCHITECTURE.md)
- [Threat model and security review](docs/SECURITY.md)
- [Acceptance matrix and measured verification](docs/ACCEPTANCE.md)

**Release scope:** 0.1.0 baseline. CZI is a passive public-intelligence reader.
It has no target scanner, exploit execution, plugin execution, model endpoint,
account integration, cloud sync or telemetry. This repository contains source code,
not private reports, collected intelligence or notes. No license has been selected.
