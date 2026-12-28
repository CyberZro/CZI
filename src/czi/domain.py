from dataclasses import asdict, dataclass, field
from enum import StrEnum
import hashlib
import json
from typing import Any


class Track(StrEnum):
    OFFENSIVE = "Offensive Security"
    SECURITY = "Security Intelligence"
    AGI = "Superintelligence / AGI"
    AI_SECURITY = "AI Engineering / AI Security"
    GITHUB = "GitHub Radar"
    OSINT = "OSINT / Investigations"
    EMERGING = "Hacker News / Emerging Technology"


class Emerging(StrEnum):
    COMPUTING = "AI and Computing"
    PHYSICS = "Space and Physics"
    SCIENCE = "Scientific Breakthroughs"
    PROJECTS = "Experimental Projects"
    CULTURE = "Hacker Culture"


PRIORITY = (Track.OFFENSIVE, Track.AGI, Track.EMERGING)


class Evidence(StrEnum):
    VERIFIED = "VERIFIED"
    OBSERVED = "OBSERVED"
    INFERRED = "INFERRED"
    ASSUMED = "ASSUMED"
    UNVERIFIED = "UNVERIFIED"


class Exploitation(StrEnum):
    UNKNOWN = "Unknown"
    KEV = "Government-designated exploited"


@dataclass(frozen=True)
class Claim:
    statement: str
    evidence: Evidence
    qualifier: str
    url: str


@dataclass(frozen=True)
class Observation:
    source_id: str
    source_record_id: str
    event_key: str
    track: Track
    title: str
    summary: str
    publisher: str
    original_url: str
    canonical_url: str
    subtrack: str = ""
    finding_type: str = "Article"
    event_at: str | None = None
    published_at: str | None = None
    updated_at: str | None = None
    source_date: str | None = None
    cve_ids: tuple[str, ...] = ()
    ghsa_ids: tuple[str, ...] = ()
    arxiv_id: str = ""
    doi: str = ""
    repo_id: str = ""
    release_tag: str = ""
    severity: str = "Unspecified"
    exploitation_status: Exploitation = Exploitation.UNKNOWN
    evidence: Evidence = Evidence.UNVERIFIED
    source_version: str = ""
    confidence: str = "Source claim not independently corroborated."
    metadata: dict[str, str] = field(default_factory=dict)
    defensive_actions: tuple[str, ...] = ()
    claims: tuple[Claim, ...] = ()

    def payload(self) -> dict[str, Any]:
        data = asdict(self)
        data["metadata"] = dict(sorted(self.metadata.items()))
        return data

    def digest(self) -> str:
        payload = self.payload()
        # Publisher edit timestamps and tracking URL variants alone are not new evidence.
        for key in ("updated_at", "original_url", "source_record_id"):
            payload.pop(key)
        return digest_json(payload)


# Fields and metadata whose wording or classification CZI chooses, plus links and the edit noise digest() ignores.
_CZI_AUTHORED = frozenset({"confidence", "claims", "evidence", "finding_type", "track", "subtrack", "publisher",
                           "updated_at", "original_url", "canonical_url", "source_record_id"})
_CZI_METADATA = frozenset({"Affected / patched versions", "Vulnerability mechanism",
                           "Platforms and prerequisites"})


def publisher_changed(before: dict[str, Any], after: dict[str, Any]) -> bool:
    """Whether two stored payloads differ in what the publisher said, not in how CZI describes or links it.

    Adapters choose which keys exist, so a key present on one side only is a CZI change.
    """
    fields = (before.keys() & after.keys()) - _CZI_AUTHORED - {"metadata"}
    if before.get("published_at") is None or after.get("published_at") is None:
        # CZI drops a timestamp that is ahead of the local clock, and accepts it once the clock is right.
        fields -= {"published_at"}
    if any(before[name] != after[name] for name in fields):
        return True
    old, new = before["metadata"], after["metadata"]
    return any(old[name] != new[name] for name in (old.keys() & new.keys()) - _CZI_METADATA)


def digest_json(data: Any) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
                          .encode()).hexdigest()
