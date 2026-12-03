"""Deterministic relevance estimates. None of these weights changes evidence."""
from dataclasses import dataclass
import re
from typing import Any

from .domain import Evidence, Exploitation, Observation, Track

_METHOD = re.compile(r"\b(evaluation|formal verification|interpretability|generalization|benchmark|"
                     r"dataset|replication|provenance|measurement|architecture|analysis|detection)\b", re.I)
_MARKETING = re.compile(r"\b(funding round|sponsored|sign up today|press release|series [a-g] funding)\b", re.I)


@dataclass(frozen=True)
class Assessment:
    urgency: int
    significance: int
    opportunity: int
    rationale: str
    qualifies: bool


def assess(obs: Observation) -> Assessment:
    material = obs.title + " " + obs.summary
    if obs.exploitation_status is Exploitation.KEV:
        return Assessment(10, 7, 10, "CISA designation and an identifiable defensive response", True)
    if _MARKETING.search(material):
        return Assessment(0, 1, 1, "Promotional language, excluded from the daily shortlist", False)
    if obs.track == Track.GITHUB:
        live = obs.metadata.get("Maintenance") != "Archived"
        return Assessment(2, 6 if live else 3, 7 if live else 3,
                          "Identifiable upstream defensive release, no code audit", live)
    if obs.track in (Track.AGI, Track.AI_SECURITY, Track.OSINT) and obs.arxiv_id:
        highlighted = bool(_METHOD.search(material))
        return Assessment(1 if obs.track == Track.AGI else 2, 7 if highlighted else 4, 5,
                          "Author-reported preprint; method/relevance cue only" if highlighted
                          else "Author-reported preprint; no method/relevance cue detected", True)
    if obs.track == Track.EMERGING:
        return Assessment(0, 5, 3, "Technical discovery based on headline classification only", bool(obs.subtrack))
    significant = bool(_METHOD.search(material))
    return Assessment(3 if obs.track == Track.SECURITY else 1, 6 if significant else 4, 4,
                      "Publisher synopsis; no independent assessment of severity or attribution", True)


@dataclass(frozen=True)
class Action:
    headline: str
    action: str
    acceptance: str
    citation: str
    event_id: int


def opportunities(rows: list[dict[str, Any]]) -> list[Action]:
    selected = []
    seen: set[str] = set()
    for row in rows:
        obs = row["observation"]
        if obs["exploitation_status"] == Exploitation.KEV:
            method = "patch"
            action = "Check approved asset inventory against the vendor's affected and fixed versions."
            done = "Record affected asset count, remediation owner and vendor citation, or evidence of non-exposure."
        elif obs["arxiv_id"]:
            method = "paper"
            action = "Review the original paper's evaluation protocol and stated limitations."
            done = "Record one measurable claim, its baseline, and what evidence would disconfirm it."
        elif obs["repo_id"]:
            method = "repo"
            action = "Read the upstream release notes and assess relevance for an isolated defensive evaluation."
            done = "Record applicable use case, compatibility, license and remaining supply-chain checks."
        elif obs["track"] == Track.OSINT:
            method = "provenance"
            action = "Check provenance and distinguish first-hand evidence from reporting."
            done = "Record original references, reproducibility constraints and any competing interpretation."
        else:
            continue
        if method not in seen:
            seen.add(method)
            selected.append(Action(obs["title"], action, done, obs["canonical_url"], row["event_id"]))
        if len(selected) == 3:
            break
    return selected


def relationships(rows: list[dict[str, Any]]) -> list[dict]:
    """Only shared, structured identifiers support an automatic association."""
    pairs = []
    for idx, a in enumerate(rows[:25]):
        left = a["observation"]
        for b in rows[idx + 1:25]:
            right = b["observation"]
            if left["track"] == right["track"] or left["publisher"] == right["publisher"]:
                continue
            common = sorted(set(left["cve_ids"]) & set(right["cve_ids"]))
            same_doi = left["doi"] and left["doi"] == right["doi"]
            if common or same_doi:
                pairs.append({"left": left, "right": right, "identity": ", ".join(common) or left["doi"],
                              "evidence": Evidence.INFERRED, "basis": "Shared structured identifier",
                              "implication": "Compare how the two domains describe the same technical subject.",
                              "uncertainty": "Shared identifiers do not establish mechanism or causality.",
                              "test": "Compare the evidence linked by both publishers against the canonical record."})
                if len(pairs) == 2:
                    return pairs
    return pairs
