from dataclasses import dataclass
import re
from urllib.parse import urlencode

from .domain import Track

KEV_URL = ("https://raw.githubusercontent.com/cisagov/kev-data/develop/"
           "known_exploited_vulnerabilities.json")
KEV_CITATION = "https://www.cisa.gov/known-exploited-vulnerabilities-catalog"
HN = "https://hacker-news.firebaseio.com/v0/"
GITHUB = "https://api.github.com/repos/"
WATCHLIST = ("SigmaHQ/sigma", "Velocidex/velociraptor", "osquery/osquery")
_HN_ITEM = re.compile(re.escape(HN) + r"item/[1-9][0-9]{0,15}\.json", re.ASCII)


def arxiv_query(query: str) -> str:
    params = urlencode({"search_query": query, "start": 0, "max_results": 32,
                        "sortBy": "lastUpdatedDate", "sortOrder": "descending"})
    return "https://export.arxiv.org/api/query?" + params


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    publisher: str
    track: Track
    adapter: str
    urls: tuple[str, ...]
    priority: int
    confidence: str
    max_bytes: int = 512 * 1024
    budget: int = 1
    default_enabled: bool = True

    def allows(self, url: str) -> bool:
        return url in self.urls or (self.id == "hn" and _HN_ITEM.fullmatch(url) is not None)


SOURCES = (
    Source("cisa-kev", "CISA KEV", "CISA", Track.OFFENSIVE, "kev", (KEV_URL,),
           100, "Primary catalog for exploitation designation", 4 * 1024 * 1024),
    Source("sans-isc", "Internet Storm Center", "SANS ISC", Track.SECURITY, "feed",
           ("https://isc.sans.edu/rssfeed.xml",), 70, "Publisher-reported diary headlines", 512 * 1024),
    Source("arxiv-ai", "arXiv AI and learning", "arXiv", Track.AGI, "arxiv",
           (arxiv_query("cat:cs.AI OR cat:cs.LG"),), 65, "Author-reported preprints"),
    Source("arxiv-ai-security", "arXiv AI security", "arXiv", Track.AI_SECURITY, "arxiv",
           (arxiv_query('cat:cs.CR AND (abs:"large language model" OR abs:"AI agent" OR abs:"machine learning")'),),
           70, "Author-reported preprints"),
    Source("github-defensive", "Defensive project releases", "GitHub", Track.GITHUB, "github",
           tuple(GITHUB + slug + suffix for slug in WATCHLIST for suffix in ("", "/releases/latest")),
           65, "Upstream release metadata, no code evaluation", budget=len(WATCHLIST) * 2),
    Source("arxiv-provenance", "arXiv digital provenance", "arXiv", Track.OSINT, "arxiv",
           (arxiv_query('abs:"media provenance" OR abs:"digital provenance" OR abs:"digital forensics"'),),
           65, "Author-reported preprints"),
    Source("bellingcat", "Bellingcat publishing feed", "Bellingcat", Track.OSINT, "feed",
           ("https://www.bellingcat.com/feed/",), 55, "Publisher-reported, endpoint awaiting live validation",
           default_enabled=False),
    Source("hn", "Hacker News", "Y Combinator Hacker News", Track.EMERGING, "hn",
           tuple(HN + sort + "stories.json" for sort in ("top", "new", "best")),
           40, "Discovery only", 256 * 1024, 18),
)
BY_ID = {source.id: source for source in SOURCES}


def enabled_sources(disabled: tuple[str, ...], optional: tuple[str, ...] = ()) -> tuple[Source, ...]:
    return tuple(s for s in SOURCES if (s.default_enabled or s.id in optional) and s.id not in disabled)
