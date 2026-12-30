import json
import os
import stat
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import APP_ID


def _xdg(variable: str, default: str) -> Path:
    value = Path(os.environ.get(variable, ""))
    return (value if value.is_absolute() else Path.home() / default) / APP_ID


def private_dir(path: Path) -> None:
    path.mkdir(parents=True, mode=0o700, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise OSError("CZI requires an owner-only, non-symlink application directory")


def private_file(path: Path) -> None:
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or info.st_uid != os.getuid() or info.st_mode & 0o077):
            raise OSError("CZI requires an owner-only regular file")
    else:
        os.close(fd)


def atomic_bytes(path: Path, data: bytes, *, replace_existing: bool) -> None:
    """Durably publish an owner-only regular file, with no-clobber for exports."""
    stage = None
    try:
        with NamedTemporaryFile(dir=path.parent, prefix=".czi-", delete=False) as out:
            stage = Path(out.name)
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        if replace_existing:
            os.replace(stage, path)
        else:
            os.link(stage, path, follow_symlinks=False)
        fd = os.open(path.parent, os.O_DIRECTORY | os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        if stage is not None:
            stage.unlink(missing_ok=True)


@dataclass(frozen=True)
class Paths:
    config: Path
    data: Path
    cache: Path
    state: Path

    @classmethod
    def from_env(cls) -> "Paths":
        return cls(_xdg("XDG_CONFIG_HOME", ".config"), _xdg("XDG_DATA_HOME", ".local/share"),
                   _xdg("XDG_CACHE_HOME", ".cache"), _xdg("XDG_STATE_HOME", ".local/state"))

    def prepare(self) -> None:
        for folder in (self.config, self.data, self.cache, self.state):
            private_dir(folder)

    @property
    def database(self) -> Path:
        return self.data / "intelligence.sqlite3"

    @property
    def prefs(self) -> Path:
        return self.config / "preferences.json"

    @property
    def lock(self) -> Path:
        # Derived from the DB directory so app and timer sharing a DB share a lock.
        return self.data / "collection.lock"


@dataclass(frozen=True)
class Preferences:
    offline: bool = False
    schedule: bool = False
    notifications: bool = False
    compact_on_top: bool = False
    density: str = "comfortable"
    theme: str = "dark"
    accent: str = "violet"
    disabled_sources: tuple[str, ...] = ()
    optional_sources: tuple[str, ...] = ()
    weights: tuple[int, int, int] = (5, 3, 2)
    geometry: str = field(default="", repr=False)
    compact_geometry: str = field(default="", repr=False)

    @classmethod
    def load(cls, path: Path) -> "Preferences":
        try:
            path.lstat()
        except FileNotFoundError:
            return cls()
        private_file(path)
        with path.open("rb") as reader:
            data = reader.read(32769)
        try:
            doc = json.loads(data) if len(data) <= 32768 else None
            if not isinstance(doc, dict):
                raise ValueError
            defaults = cls()
            return replace(
                defaults,
                **{key: doc.get(key, False) is True for key in
                   ("offline", "schedule", "notifications", "compact_on_top")},
                density=doc.get("density") if doc.get("density") in ("comfortable", "compact") else "comfortable",
                theme=doc.get("theme") if doc.get("theme") in ("dark", "light") else "dark",
                accent=doc.get("accent") if doc.get("accent") in ("violet", "blue", "green") else "violet",
                disabled_sources=tuple(x for x in _list(doc.get("disabled_sources"))[:64]
                                       if isinstance(x, str) and len(x) <= 64),
                optional_sources=tuple(x for x in _list(doc.get("optional_sources"))[:64]
                                       if isinstance(x, str) and len(x) <= 64),
                weights=_weights(doc.get("weights")),
                geometry=_geometry(doc.get("geometry")),
                compact_geometry=_geometry(doc.get("compact_geometry")),
            )
        except (ValueError, UnicodeError, RecursionError):
            raise ValueError("Invalid CZI preferences. Repair the file or move it aside.") from None

    def save(self, path: Path) -> None:
        atomic_bytes(path, (json.dumps(asdict(self), indent=2) + "\n").encode(), replace_existing=True)


def _list(value: object) -> list:
    return value if isinstance(value, list) else []


def _weights(value: object) -> tuple[int, int, int]:
    if isinstance(value, list) and len(value) == 3 and all(type(x) is int and 1 <= x <= 10 for x in value):
        return value[0], value[1], value[2]
    return (5, 3, 2)


def _geometry(value: object) -> str:
    return value if isinstance(value, str) and len(value) <= 2048 else ""
