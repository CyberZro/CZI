# CyberZro Intelligence (CZI)

CZI is a native, local-first intelligence workstation for Linux. It organizes public
research, defensive advisories and release metadata across seven tracks. The dashboard,
saved findings and report archive work offline. An observed source claim is not
independent verification, and a collection digest is not a technical investigation.

**Start from a checkout** with Python 3.11+ and PySide6 available.

```sh
PYTHONPATH=src python -m czi
```

No sources are contacted on first launch. Click **Refresh sources** when ready.
The application-open scheduler is opt-in. Optional `systemd --user` artifacts
are never installed or enabled by CZI.

- [Operation, installation and recovery](docs/OPERATION.md)
- [Architecture and source policy](docs/ARCHITECTURE.md)
- [Threat model and security review](docs/SECURITY.md)
- [Acceptance matrix and measured verification](docs/ACCEPTANCE.md)

**Release scope:** 0.1.0 baseline. CZI is a passive public-intelligence reader.
It has no target scanner, exploit execution, plugin execution, model endpoint,
account integration, cloud sync or telemetry. This repository contains source code,
not private reports, collected intelligence or notes. No license has been selected.
