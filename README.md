# CyberZro Intelligence (CZI)

CZI is a native, local-first daily news reader for Linux. It organizes public
research, defensive advisories and release metadata across seven tracks. The front page,
saved stories and report archive work offline. An observed source claim is not
independent verification, and a collection digest is not a technical investigation.

Open the front page for a lead story and a chronological wire. Choose a desk under **Sections**, open a headline for its source brief, or browse dated digests under **Archive**. [News selection and reader behavior](docs/NEWS.md).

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
