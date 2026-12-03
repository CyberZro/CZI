"""Bounded normalization of public publisher metadata. No related URL is fetched."""
from dataclasses import dataclass
from datetime import datetime, timedelta
import re
from typing import Callable
from xml.etree.ElementTree import Element

from .domain import Claim, Emerging, Evidence, Exploitation, Observation
from .http_client import FetchError
from .security import InputError, citation, json_data, one_line, plain_html, xml_document
from .sources import GITHUB, HN, KEV_CITATION, WATCHLIST, Source
from .timekeeping import epoch, iso_day, local_day, parse, stamp

CVE = re.compile(r"CVE-[0-9]{4}-[0-9]{4,12}", re.ASCII)
_PAPER = re.compile(r"https?://arxiv\.org/abs/((?:[0-9]{4}\.[0-9]{4,5}|[a-z-]+(?:\.[A-Z]{2})?/[0-9]{7}))"
                    r"(v[1-9][0-9]{0,4})?", re.ASCII)
_DOI = re.compile(r"10\.[0-9]{4,9}/[!-~]{1,200}", re.ASCII)


@dataclass(frozen=True)
class Batch:
    observations: tuple[Observation, ...]
    issues: tuple[FetchError, ...] = ()


def _time(value: object, now: datetime) -> str | None:
    parsed = parse(value, as_of=now)
    return stamp(parsed) if parsed else None


def _text(element: Element, child: str) -> str:
    item = element.find(child)
    return "".join(item.itertext()) if item is not None else ""


def kev(source: Source, data: bytes, now: datetime) -> Batch:
    doc = json_data(data)
    if not isinstance(doc, dict) or doc.get("title") != "CISA Catalog of Known Exploited Vulnerabilities":
        raise InputError("Unexpected CISA KEV catalog identity")
    records = doc.get("vulnerabilities")
    if (not isinstance(records, list) or not 1 <= len(records) <= 10000
            or type(doc.get("count")) is not int or doc["count"] != len(records)):
        raise InputError("Invalid CISA KEV record count")
    items, seen = [], set()
    for record in records:
        if not isinstance(record, dict):
            raise InputError("Non-object CISA KEV record")
        cve = record.get("cveID")
        added = iso_day(record.get("dateAdded"))
        name = one_line(record.get("vulnerabilityName"))
        if (not isinstance(cve, str) or not CVE.fullmatch(cve) or cve in seen
                or not added or added > local_day(now) or not name):
            raise InputError("Invalid or duplicate CISA KEV record")
        seen.add(cve)
        url = KEV_CITATION + "?search_api_fulltext=" + cve
        action = plain_html(record.get("requiredAction"), 1200)
        metadata = {"Vendor": one_line(record.get("vendorProject"), 160),
                    "Product": one_line(record.get("product"), 160),
                    "KEV date added": added.isoformat(),
                    "CISA action due date": str(iso_day(record.get("dueDate")) or "Unknown"),
                    "Known ransomware use": one_line(record.get("knownRansomwareCampaignUse"), 100),
                    "Affected / patched versions": "Consult the vendor advisory. Not independently collected.",
                    "Vulnerability mechanism": "Only the CISA synopsis was collected."}
        items.append(Observation(
            source.id, cve, f"cve:{cve}", source.track, f"{cve} · {name}",
            plain_html(record.get("shortDescription"), 1600), source.publisher, url, url,
            subtrack="Known exploited vulnerabilities", finding_type="KEV designation",
            source_date=added.isoformat(), cve_ids=(cve,), exploitation_status=Exploitation.KEV,
            evidence=Evidence.VERIFIED,
            confidence="Verified CISA catalog entry. Exploitation designation is attributed to CISA.",
            metadata=metadata, defensive_actions=(action,) if action else (),
            claims=(Claim("CISA includes this CVE in its Known Exploited Vulnerabilities catalog.",
                          Evidence.VERIFIED, "Government-designated exploited", url),),
        ))
    return Batch(tuple(items))


def syndication(source: Source, data: bytes, now: datetime) -> Batch:
    root = xml_document(data)
    if root.tag == "rss" and (channel := root.find("channel")) is not None:
        entries = channel.findall("item")
    elif root.tag == "feed":
        entries = root.findall("entry")
    elif root.tag == "RDF":
        entries = root.findall("item")
    else:
        raise InputError("Expected RSS or Atom, not a webpage")
    items, seen = [], set()
    invalid = 0
    for elm in entries[:100]:
        title = plain_html(_text(elm, "title"), 360)
        raw = _text(elm, "link").strip()
        if not raw:
            raw = next((link.get("href", "") for link in elm.findall("link")
                        if link.get("rel", "alternate") == "alternate"), "")
        if raw.startswith("http://") and citation("https://" + raw[7:]) and any(
                raw.startswith("http://" + h + "/") for h in ("isc.sans.edu", "www.bellingcat.com")):
            raw = "https://" + raw[7:]
        url = citation(raw)
        record = citation(url, canonical=True)
        if not record or not title:
            invalid += 1
            continue
        if record in seen:
            continue
        seen.add(record)
        summary = plain_html(_text(elm, "summary") or _text(elm, "description"), 1600)
        items.append(Observation(
            source.id, record, "url:" + record, source.track, title, summary, source.publisher, url, record,
            published_at=_time(_text(elm, "pubDate") or _text(elm, "published") or _text(elm, "date"), now),
            updated_at=_time(_text(elm, "updated"), now),
            evidence=Evidence.OBSERVED,
            confidence="Publisher's synopsis observed. Incident, severity and attribution claims are unverified.",
            claims=(Claim("The publisher feed listed this item.", Evidence.OBSERVED, "Publisher-reported", url),),
        ))
    issues = (FetchError("format", "Some syndication records lacked a valid title or citation"),) if invalid else ()
    if entries and not items:
        raise InputError("No valid articles in nonempty feed")
    return Batch(tuple(items), issues)


def arxiv(source: Source, data: bytes, now: datetime) -> Batch:
    root = xml_document(data)
    if root.tag != "feed":
        raise InputError("Expected arXiv Atom response")
    items, invalid = [], 0
    seen: set[str] = set()
    for elm in root.findall("entry")[:32]:
        identifier = _PAPER.fullmatch(_text(elm, "id").strip())
        title = one_line(_text(elm, "title"), 360)
        if not identifier or not title:
            invalid += 1
            continue
        paper, version = identifier.groups()
        if paper in seen:
            invalid += 1
            continue
        seen.add(paper)
        canonical = f"https://arxiv.org/abs/{paper}"
        url = canonical + (version or "")
        raw_doi = _text(elm, "doi").strip().lower()
        category = next((one_line(e.get("term"), 60) for e in elm.findall("primary_category")), "")
        items.append(Observation(
            source.id, paper, f"arxiv:{paper}", source.track, title, one_line(_text(elm, "summary"), 1750),
            source.publisher, url, canonical, subtrack=category, finding_type="Preprint",
            published_at=_time(_text(elm, "published"), now), updated_at=_time(_text(elm, "updated"), now),
            arxiv_id=paper, doi=raw_doi if _DOI.fullmatch(raw_doi) else "",
            evidence=Evidence.OBSERVED, source_version=version or "",
            confidence="Preprint metadata was observed. Results are author-reported, not independently reproduced.",
            metadata={"Authors": one_line(", ".join(_text(e, "name") for e in elm.findall("author")), 400),
                      "Version": version or "Unspecified", "Category": category},
            claims=(Claim("arXiv lists this preprint and its metadata.", Evidence.OBSERVED, "Preliminary", url),),
        ))
    if invalid and not items:
        raise InputError("No valid papers in nonempty arXiv response")
    return Batch(tuple(items), (FetchError("format", "Some arXiv entries were invalid"),) if invalid else ())


_EMERGING = (
    (Emerging.PHYSICS, r"\b(astronom\w*|astrophys\w*|nasa|jwst|telescope|exoplanet|physics|spacecraft|planetary|cosmolog\w*)\b"),
    (Emerging.SCIENCE, r"\b(experiment|scientists|battery chemistry|materials science|biotechnolog\w*|fusion energy|climate model)\b"),
    (Emerging.COMPUTING, r"\b(computing|compiler\w*|kernel|chip|processor|quantum|neuromorphic|distributed|inference|transformer|llm|gpu)\b"),
    (Emerging.PROJECTS, r"\b(show hn|prototype|i built|we built|microcontroller|simulator|retrocomputing)\b"),
    (Emerging.CULTURE, r"\b(debugg\w*|reverse engineer\w*|museum|emulat\w*|hacker\w*|disassembl\w*)\b"),
)
_PROMOTION = re.compile(r"\b(series [a-g]|fundraising|raises \$|funding round|sponsored|our pricing)\b", re.I)


def emerging(title: str) -> str:
    if _PROMOTION.search(title):
        return ""
    return next((kind for kind, pattern in _EMERGING if re.search(pattern, title, re.I)), "")


def hacker_news(source: Source, fetch: Callable[[str], bytes], now: datetime) -> Batch:
    selected, items, issues = set(), [], []
    successes = 0
    for url in source.urls:
        try:
            ids = json_data(fetch(url))
            if not isinstance(ids, list):
                raise InputError("Expected Hacker News story list")
            successes += 1
        except (InputError, FetchError) as err:
            if isinstance(err, FetchError) and err.kind in {"cancelled", "rate"}:
                raise
            issues.append(err if isinstance(err, FetchError) else FetchError("format", str(err)))
            continue
        for item_id in ids[:5]:
            if type(item_id) is not int or not 1 <= item_id < 10**16 or item_id in selected:
                continue
            selected.add(item_id)
            try:
                found = json_data(fetch(f"{HN}item/{item_id}.json"))
                if found is None:
                    continue
                if not isinstance(found, dict) or found.get("id") != item_id:
                    raise InputError("Unexpected Hacker News item identity")
            except (InputError, FetchError) as err:
                if isinstance(err, FetchError) and err.kind in {"cancelled", "rate"}:
                    raise
                issues.append(err if isinstance(err, FetchError) else FetchError("format", str(err)))
                continue
            if found.get("type") != "story" or found.get("dead") or found.get("deleted"):
                continue
            title = plain_html(found.get("title"), 360)
            category = emerging(title)
            if not category:
                continue
            discussion = f"https://news.ycombinator.com/item?id={item_id}"
            url = citation(found.get("url")) or discussion
            pub = epoch(found.get("time"), as_of=now)
            canonical = citation(url, canonical=True)
            items.append(Observation(
                source.id, str(item_id), "url:" + canonical, source.track, title, "", source.publisher,
                url, canonical, subtrack=category, finding_type="Community discovery",
                published_at=stamp(pub) if pub else None,
                confidence="A Hacker News submission. The linked article was not fetched or independently assessed.",
                metadata={"Discussion": discussion},
                claims=(Claim("Hacker News displayed this submission.", Evidence.OBSERVED, "Discovery record", discussion),),
            ))
    if not successes:
        raise issues[0]
    return Batch(tuple(items), tuple(issues))


def github(source: Source, fetch: Callable[[str], bytes], now: datetime) -> Batch:
    items, issues, successes = [], [], 0
    for slug in WATCHLIST:
        try:
            root = GITHUB + slug
            repo = json_data(fetch(root))
            rel = json_data(fetch(root + "/releases/latest"))
            if (not isinstance(repo, dict) or not isinstance(rel, dict)
                    or repo.get("full_name", "").casefold() != slug.casefold()
                    or repo.get("private") is not False or rel.get("draft") is not False
                    or type(repo.get("id")) is not int or repo["id"] <= 0
                    or type(rel.get("id")) is not int or rel["id"] <= 0):
                raise InputError("Unexpected GitHub repository or release identity")
            pub = _time(rel.get("published_at"), now)
            tag = one_line(rel.get("tag_name"), 160)
            home = "https://github.com/" + slug
            release = citation(rel.get("html_url"))
            if not pub or not tag or not release.startswith(home + "/releases/tag/"):
                raise InputError("Release lacks a confirmed publication time, tag or upstream URL")
        except (InputError, FetchError, AttributeError) as err:
            if isinstance(err, FetchError) and err.kind == "cancelled":
                raise
            issues.append(err if isinstance(err, FetchError) else FetchError("format", "Invalid GitHub release metadata"))
            if isinstance(err, FetchError) and err.kind == "rate":
                break
            if isinstance(err, FetchError) and err.status == 403:
                issues[-1] = FetchError("http", "GitHub denied the public request; remaining requests were skipped",
                                        status=403, retry_at=stamp(now + timedelta(minutes=1)))
                break
            continue
        successes += 1
        repo_id = str(repo["id"])
        license_info = repo.get("license")
        items.append(Observation(
            source.id, repo_id + ":" + str(rel["id"]), f"github:{repo_id}:{rel['id']}", source.track,
            f"{slug} · {tag}", one_line(repo.get("description"), 700), source.publisher, release, release,
            finding_type="Upstream release", published_at=pub, repo_id=repo_id, release_tag=tag,
            evidence=Evidence.VERIFIED, source_version=tag,
            confidence="Upstream release existence verified. No code, dependencies, signatures or safety were assessed.",
            metadata={"Repository": home, "Repository created": _time(repo.get("created_at"), now) or "Unknown",
                      "Latest verified release activity": pub,
                      "Declared license": one_line(license_info.get("spdx_id"), 60)
                      if isinstance(license_info, dict) else "Unknown",
                      "Maintenance": "Archived" if repo.get("archived") is True else "Not marked archived",
                      "Platforms and prerequisites": "Consult upstream documentation. Not assessed."},
            claims=(Claim("The upstream repository published this release.", Evidence.VERIFIED, "Release metadata", release),),
        ))
    if not successes:
        raise issues[0]
    return Batch(tuple(items), tuple(issues))


def collect(source: Source, fetch: Callable[[str], bytes], now: datetime) -> Batch:
    if source.adapter == "hn":
        return hacker_news(source, fetch, now)
    if source.adapter == "github":
        return github(source, fetch, now)
    adapter = {"kev": kev, "feed": syndication, "arxiv": arxiv}[source.adapter]
    return adapter(source, fetch(source.urls[0]), now)
