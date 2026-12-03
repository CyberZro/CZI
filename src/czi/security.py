import ipaddress
import json
import re
import unicodedata
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from xml.etree.ElementTree import Element
from xml.parsers import expat

_HOST = re.compile(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
                   r"[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?", re.ASCII)
_LOCAL = (".localhost", ".local", ".internal", ".onion", ".invalid", ".test", ".example", ".arpa")
_V6_TRANSLATION = tuple(map(ipaddress.ip_network, ("64:ff9b::/96", "64:ff9b:1::/48", "2002::/16",
                                                  "2001::/32")))
_OPEN_HOSTS = frozenset({"www.cisa.gov", "cisa.gov", "arxiv.org", "github.com",
                         "isc.sans.edu", "www.bellingcat.com", "news.ycombinator.com",
                         "api.github.com", "raw.githubusercontent.com", "hacker-news.firebaseio.com",
                         "export.arxiv.org"})


class InputError(ValueError):
    """Input failed a format or policy assertion. Messages contain no source data."""


def _url(value: object):
    if (not isinstance(value, str) or not 1 <= len(value) <= 2048 or not value.isascii()
            or any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 or ch in '\\<>"\x60{}' for ch in value)):
        raise InputError("Invalid HTTPS URL syntax")
    try:
        parts = urlsplit(value)
    except ValueError as err:
        raise InputError("Invalid HTTPS URL syntax") from err
    host = parts.hostname or ""
    if (not value.startswith("https://") or parts.netloc.lower() != host or not _HOST.fullmatch(host)
            or host.endswith(_LOCAL)):
        raise InputError("Only public HTTPS hostnames and the default port are allowed")
    return parts


def citation(value: object, *, canonical: bool = False) -> str:
    try:
        parts = _url(value)
    except InputError:
        return ""
    query = parts.query
    if canonical:
        try:
            fields = parse_qsl(query, keep_blank_values=True, max_num_fields=96)
            keep = [(k, v) for k, v in fields if not k.lower().startswith("utm_")]
            if len(fields) != len(keep):
                query = urlencode(keep)
        except ValueError:
            pass
    return urlunsplit(("https", parts.hostname, parts.path or "/", query, "" if canonical else parts.fragment))


def browser_link(value: object) -> str:
    """External hand-off is limited to known publisher origins, never auto-opened."""
    safe = citation(value)
    return safe if safe and urlsplit(safe).hostname in _OPEN_HOSTS else ""


def public_address(value: str) -> bool:
    try:
        addr = ipaddress.ip_address(value)
    except ValueError:
        return False
    if not addr.is_global or addr.is_multicast or addr.is_reserved:
        return False
    if isinstance(addr, ipaddress.IPv6Address):
        return not (addr.ipv4_mapped is not None or addr.scope_id
                    or any(addr in net for net in _V6_TRANSLATION))
    return addr not in ipaddress.IPv4Network("192.0.0.0/24")


def one_line(value: object, limit: int = 500) -> str:
    if not isinstance(value, str):
        return ""
    value = unicodedata.normalize("NFC", value[:limit * 4])
    value = "".join(" " if ch.isspace() else ch for ch in value
                    if ch.isspace() or unicodedata.category(ch) not in {"Cc", "Cf", "Cs"})
    return " ".join(value.split())[:limit]


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden: list[str] = []
        self.fragments: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "template", "iframe"}:
            self.hidden.append(tag)
        elif not self.hidden and tag in {"p", "br", "li", "div", "blockquote"}:
            self.fragments.append(" ")

    def handle_endtag(self, tag):
        if self.hidden and self.hidden[-1] == tag:
            self.hidden.pop()
        elif not self.hidden and tag in {"p", "li", "div", "blockquote"}:
            self.fragments.append(" ")

    def handle_data(self, data):
        if not self.hidden:
            self.fragments.append(data)


def plain_html(value: object, limit: int = 5000) -> str:
    if not isinstance(value, str):
        return ""
    parser = _Text()
    parser.feed(value[:limit * 4])
    parser.close()
    return one_line("".join(parser.fragments), limit)


def json_data(data: bytes):
    def distinct(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise InputError("Duplicate JSON property")
            result[key] = value
        return result

    def nonfinite(_):
        raise InputError("Non-finite JSON value")

    try:
        return json.loads(data.decode("utf-8-sig"), object_pairs_hook=distinct, parse_constant=nonfinite)
    except (ValueError, UnicodeError, RecursionError) as err:
        raise InputError("Invalid or unsupported JSON") from err


def xml_document(data: bytes) -> Element:
    """Use Expat callbacks that reject all DTDs/entities before expansion."""
    parser = expat.ParserCreate(namespace_separator="}")
    stack: list[Element] = []
    root = None
    elements = 0

    def prohibited(*_):
        raise InputError("XML DTDs and external entities are prohibited")

    def start(name, attrs):
        nonlocal root, elements
        elements += 1
        if len(stack) >= 32 or elements > 20000 or len(attrs) > 32:
            raise InputError("XML structure limit exceeded")
        elm = Element(name.split("}")[-1], {k.split("}")[-1]: v for k, v in attrs.items()})
        if stack:
            stack[-1].append(elm)
        else:
            root = elm
        stack.append(elm)

    def text(data):
        if not stack:
            return
        elm = stack[-1]
        target = elm[-1] if len(elm) else elm
        attr = "tail" if len(elm) else "text"
        previous = getattr(target, attr) or ""
        if len(previous) < 24000:
            setattr(target, attr, (previous + data)[:24000])

    parser.StartDoctypeDeclHandler = prohibited
    parser.EntityDeclHandler = prohibited
    parser.ExternalEntityRefHandler = prohibited
    parser.SkippedEntityHandler = prohibited
    parser.StartElementHandler = start
    parser.EndElementHandler = lambda _: stack.pop()
    parser.CharacterDataHandler = text
    try:
        parser.Parse(data, True)
    except expat.ExpatError as err:
        raise InputError("Malformed XML document") from err
    if root is None:
        raise InputError("Missing XML root")
    return root
