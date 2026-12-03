from dataclasses import dataclass
from datetime import timedelta
import http.client
import io
import queue
import re
import socket
import ssl
from threading import Event, Lock, Thread
from time import monotonic
from typing import Callable
from urllib.parse import urljoin, urlsplit
from urllib.request import getproxies

from . import VERSION
from .security import citation, public_address
from .timekeeping import now_utc, parse, stamp

_DNS_SLOT = Lock()
_HEADROOM = 128 * 1024
_MAX_RESPONSE = 4 * 1024 * 1024
_REDIRECTS = {301, 302, 303, 307, 308}


class FetchError(Exception):
    def __init__(self, kind: str, message: str, *, status: int | None = None, retry_at: str | None = None):
        super().__init__(message)
        self.kind, self.status, self.retry_at = kind, status, retry_at


class Deadline:
    def __init__(self, seconds: float, cancel: Event):
        self.end, self.cancel = monotonic() + seconds, cancel

    def remaining(self) -> float:
        if self.cancel.is_set():
            raise FetchError("cancelled", "Collection cancelled")
        left = self.end - monotonic()
        if left <= 0:
            raise FetchError("timeout", "Request time budget exhausted")
        return left


def resolve(host: str, check: Deadline):
    """Bound caller wait for platform DNS. At most one abandoned lookup can linger."""
    if not _DNS_SLOT.acquire(blocking=False):
        raise FetchError("dns", "Previous platform resolver lookup is still pending")
    outcome = queue.Queue(maxsize=1)

    def lookup():
        try:
            result = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
        except OSError:
            result = []
        finally:
            _DNS_SLOT.release()
        outcome.put(result)

    try:
        Thread(target=lookup, daemon=True, name="czi-dns").start()
    except RuntimeError:
        _DNS_SLOT.release()
        raise
    while True:
        try:
            return outcome.get(timeout=min(0.25, check.remaining()))
        except queue.Empty:
            continue


def destination(addresses):
    if not addresses:
        raise FetchError("dns", "No DNS answer was available for the approved source")
    for family, _, _, _, endpoint in addresses:
        if family not in (socket.AF_INET, socket.AF_INET6) or not public_address(endpoint[0]):
            raise FetchError("policy", "DNS answer includes an address outside public destination policy")
        if endpoint[1] != 443 or (family == socket.AF_INET6 and endpoint[3] != 0):
            raise FetchError("policy", "Unexpected DNS service port or interface scope")
    return addresses[0]


class _Wire(io.RawIOBase):
    def __init__(self, sock: ssl.SSLSocket, clock: Deadline, max_wire: int):
        super().__init__()
        self.sock, self.clock, self.left = sock, clock, max_wire

    def readable(self):
        return True

    def readinto(self, buffer):
        if self.left < 0:
            raise FetchError("size", "HTTP wire budget exceeded")
        view = memoryview(buffer)[:self.left + 1]
        self.sock.settimeout(min(4.0, self.clock.remaining()))
        count = self.sock.recv_into(view)
        self.left -= count
        if self.left < 0:
            raise FetchError("size", "HTTP wire budget exceeded")
        return count

    def makefile(self, mode):
        if mode != "rb":
            raise ValueError("Read-only HTTP stream")
        return io.BufferedReader(self)


@dataclass(frozen=True)
class Response:
    status: int
    data: bytes
    etag: str = ""
    modified: str = ""
    retry_at: str | None = None


def _header(value: object) -> str:
    return value if (isinstance(value, str) and len(value) <= 512
                     and all(32 <= ord(ch) < 127 for ch in value)) else ""


def retry_after(headers) -> str:
    moment = now_utc()
    delay = _header(headers.get("Retry-After"))
    reset = _header(headers.get("X-RateLimit-Reset"))
    if re.fullmatch(r"[0-9]{1,9}", delay):
        return stamp(moment + timedelta(seconds=max(1, int(delay))))
    dated = parse(delay)
    if dated and dated > moment:
        return stamp(dated)
    if re.fullmatch(r"[0-9]{1,10}", reset):
        seconds = int(reset) - int(moment.timestamp())
        if seconds > 0:
            return stamp(moment + timedelta(seconds=seconds))
    return stamp(moment + timedelta(hours=1))


class HTTPClient:
    def __init__(self, *, resolver=resolve):
        self.resolver = resolver
        # Use the OS trust store without enabling environment-driven TLS key logging.
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self.tls.load_default_certs(ssl.Purpose.SERVER_AUTH)
        self.tls.minimum_version = ssl.TLSVersion.TLSv1_2
        self.limits: dict[str, str] = {}

    def get(self, url: str, *, allowed: Callable[[str], bool], max_bytes: int, cancel: Event,
            etag: str = "", modified: str = "") -> Response:
        proxies = getproxies()
        if proxies.get("https") or proxies.get("all"):
            raise FetchError("policy", "Explicit HTTPS proxy is unsupported; no direct fallback attempted")
        clock = Deadline(12.0, cancel)
        max_bytes = min(_MAX_RESPONSE, max(1, max_bytes))
        for hop in range(3):
            if not citation(url) or not allowed(url) or urlsplit(url).fragment:
                raise FetchError("policy", "Initial or redirected request is not in the source allowlist")
            host = urlsplit(url).hostname
            limit = self.limits.get(host)
            if limit and limit > stamp(now_utc()):
                raise FetchError("rate", "Publisher request budget is paused", retry_at=limit)
            result = self._once(url, clock, max_bytes, etag=etag, modified=modified)
            if isinstance(result, Response):
                if result.retry_at:
                    self.limits[host] = result.retry_at
                return result
            if hop == 2:
                raise FetchError("policy", "Redirect hop budget exceeded")
            url, etag, modified = urljoin(url, result), "", ""
        raise AssertionError("Unreachable redirect path")

    def _once(self, url, clock, max_bytes, *, etag, modified):
        parts = urlsplit(url)
        request_path = parts.path or "/"
        if parts.query:
            request_path += "?" + parts.query
        headers = {"Host": parts.hostname, "User-Agent": f"CyberZro-Intelligence/{VERSION}",
                   "Connection": "close", "Accept-Encoding": "identity",
                   "Accept": "application/json, application/atom+xml, application/rss+xml, text/xml, */*;q=0.1"}
        if _header(etag):
            headers["If-None-Match"] = etag
        if _header(modified):
            headers["If-Modified-Since"] = modified
        request = ("GET " + request_path + " HTTP/1.1\r\n"
                   + "".join(f"{k}: {v}\r\n" for k, v in headers.items()) + "\r\n").encode("ascii")
        try:
            family, socktype, proto, _, endpoint = destination(self.resolver(parts.hostname, clock))
            # No second DNS resolution or automatic retries. TLS still verifies the hostname.
            with socket.socket(family, socktype, proto) as raw:
                raw.settimeout(min(4.0, clock.remaining()))
                raw.connect(endpoint)
                raw.settimeout(min(4.0, clock.remaining()))
                with self.tls.wrap_socket(raw, server_hostname=parts.hostname) as secure:
                    secure.settimeout(min(4.0, clock.remaining()))
                    secure.sendall(request)
                    reply = http.client.HTTPResponse(_Wire(secure, clock, max_bytes + _HEADROOM), method="GET")
                    try:
                        reply.begin()
                        return self._consume(reply, max_bytes)
                    finally:
                        reply.close()
        except ssl.SSLError as err:
            raise FetchError("tls", "TLS validation or negotiation failed") from err
        except TimeoutError as err:
            raise FetchError("timeout", "Connection or read timed out") from err
        except http.client.HTTPException as err:
            raise FetchError("protocol", "Incomplete or unsupported HTTP response") from err
        except OSError as err:
            raise FetchError("network", "Network connection to the approved source failed") from err

    @staticmethod
    def _consume(reply, max_bytes):
        status, headers = reply.status, reply.headers
        remaining = _header(headers.get("X-RateLimit-Remaining"))
        paused = retry_after(headers) if remaining == "0" else None
        if status in _REDIRECTS:
            target = _header(headers.get("Location"))
            if not target or len(headers.get_all("Location", [])) != 1:
                raise FetchError("policy", "Redirect lacks a single safe target", status=status)
            return target
        if status == 429 or (status in {403, 503} and (paused or headers.get("Retry-After") is not None)):
            raise FetchError("rate", "Publisher rate limit or Retry-After", status=status,
                             retry_at=paused or retry_after(headers))
        if status not in {200, 304}:
            raise FetchError("http", f"Publisher returned HTTP {status}", status=status)
        etag, changed = _header(headers.get("ETag")), _header(headers.get("Last-Modified"))
        if status == 304:
            return Response(status, b"", etag, changed, paused)
        enc, transfer = headers.get_all("Content-Encoding", []), headers.get_all("Transfer-Encoding", [])
        lengths = headers.get_all("Content-Length", [])
        if ([s.lower() for s in enc] not in ([], ["identity"])
                or [s.lower() for s in transfer] not in ([], ["chunked"])
                or (transfer and lengths) or len(lengths) > 1
                or (lengths and not re.fullmatch(r"[0-9]{1,12}", lengths[0]))):
            raise FetchError("protocol", "Unexpected HTTP response framing", status=status)
        if lengths and int(lengths[0]) > max_bytes:
            raise FetchError("size", "Declared response exceeds source limit", status=status)
        content = reply.read(max_bytes + 1)
        if len(content) > max_bytes:
            raise FetchError("size", "Stream exceeds source limit", status=status)
        if lengths and len(content) != int(lengths[0]):
            raise FetchError("protocol", "Truncated HTTP response body", status=status)
        return Response(status, content, etag, changed, paused)
