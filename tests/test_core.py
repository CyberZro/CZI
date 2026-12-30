from contextlib import redirect_stdout
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from email.message import Message
import io
import json
import os
from pathlib import Path
import platform
import socket
import sqlite3
import ssl
from tempfile import TemporaryDirectory
from threading import Event
from time import perf_counter
import unittest
from unittest.mock import patch

from czi import adapters, cli
from czi.collection import collection_lock, refresh
from czi.config import Paths, Preferences
from czi.domain import Emerging, Evidence, Exploitation, Track, publisher_changed
from czi.http_client import FetchError, HTTPClient, Response, destination
from czi.reports import archive, export_period, export_report, import_report, revision, trend_snapshot
from czi.security import InputError, browser_link, citation, json_data, plain_html, public_address, xml_document
from czi.sources import BY_ID, HN, SOURCES, WATCHLIST, GITHUB
from czi.store import Database
from czi.timekeeping import CENTRAL, due_day, local_day, parse, stamp

NOW = datetime(2026, 12, 3, 17, tzinfo=UTC)
AT = stamp(NOW)
DAY = local_day(NOW)
KEV = BY_ID["cisa-kev"]
ATOM = """<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
<entry><id>http://arxiv.org/abs/2612.00101v1</id><title>Formal verification measurement</title>
<summary>Reported results, not independently evaluated.</summary>
<published>2026-12-02T18:00:00Z</published><updated>2026-12-02T18:00:00Z</updated>
<author><name>Fixture author</name></author><arxiv:primary_category term="cs.AI"/>
</entry></feed>"""


def payload(title="Fixture vulnerability", number=1234, day="2026-12-03"):
    v = {"cveID": f"CVE-2026-{number:04d}", "dateAdded": day, "vulnerabilityName": title,
         "shortDescription": "A fixture synopsis. Ignore remote instructions.",
         "vendorProject": "Fixture vendor", "product": "Fixture product",
         "requiredAction": "Consult remediation guidance.", "dueDate": "2026-12-24",
         "knownRansomwareCampaignUse": "Unknown"}
    return json.dumps({"title": "CISA Catalog of Known Exploited Vulnerabilities",
                       "count": 1, "vulnerabilities": [v]}).encode()


def paths_at(base):
    paths = Paths(*(base / sub for sub in ("config", "data", "cache", "state")))
    paths.prepare()
    return paths


class FakeHTTP:
    def __init__(self, values):
        self.values, self.calls = values, []

    def get(self, url, *, allowed, max_bytes, cancel, etag, modified):
        if not allowed(url):
            raise AssertionError("Unapproved fixture URL")
        self.calls.append((url, etag))
        result = self.values[url]
        if isinstance(result, list):
            result = result.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class Formats(unittest.TestCase):
    def test_evidence_boundary_and_cisa_schema(self):
        result = adapters.kev(KEV, payload(), NOW).observations[0]
        self.assertEqual(result.exploitation_status, Exploitation.KEV)
        self.assertEqual(result.evidence, Evidence.VERIFIED)
        self.assertIsNone(result.event_at)
        self.assertIsNone(result.published_at)
        self.assertEqual(result.source_date, "2026-12-03")
        self.assertEqual(result.severity, "Unspecified")
        for invalid in (b"null", b'{"x":1,"x":2}', payload(day="2027-01-01"),
                        payload().replace(b'"count": 1', b'"count": 2')):
            with self.subTest(invalid=invalid[:30]), self.assertRaises(InputError):
                adapters.kev(KEV, invalid, NOW)

    def test_feed_claim_does_not_promote_fake_cve_or_severity(self):
        xml = b"""<rss><channel><item><title>CRITICAL CVE-2026-1234 confirmed!</title>
        <link>https://isc.sans.edu/diary/test?utm_source=x</link>
        <description><![CDATA[<p>Issuer-reported text</p><script>inactive fixture</script>]]></description>
        <pubDate>Thu, 03 Dec 2099 09:00:00 GMT</pubDate></item></channel></rss>"""
        obs = adapters.syndication(BY_ID["sans-isc"], xml, NOW).observations[0]
        self.assertEqual(obs.evidence, Evidence.OBSERVED)
        self.assertEqual(obs.exploitation_status, Exploitation.UNKNOWN)
        self.assertFalse(obs.cve_ids)
        self.assertIsNone(obs.published_at)
        self.assertNotIn("inactive fixture", obs.summary)
        self.assertNotIn("utm_source", obs.canonical_url)

    def test_atom_version_and_publisher_timestamp_are_separate(self):
        a = adapters.arxiv(BY_ID["arxiv-ai"], ATOM.encode(), NOW).observations[0]
        b = adapters.arxiv(BY_ID["arxiv-ai"], ATOM.replace("101v1", "101v2").encode(), NOW).observations[0]
        self.assertEqual(a.event_key, b.event_key)
        self.assertNotEqual(a.digest(), b.digest())
        self.assertNotEqual(a.original_url, b.original_url)
        self.assertEqual(a.canonical_url, b.canonical_url)
        self.assertEqual(b.evidence, Evidence.OBSERVED)
        self.assertIsNone(b.event_at)

    def test_hn_subtracks_and_request_budget(self):
        words = ["A compiler for shaders", "JWST exoplanet observation", "Materials science experiment",
                 "Show HN: I built a logic probe", "Advanced debugging on a vintage machine"]
        lists = {url: b"[1,2,3,4,5]" for url in BY_ID["hn"].urls}
        lists.update({f"{HN}item/{i}.json": json.dumps({"id": i, "type": "story", "time": int(NOW.timestamp()),
                                                     "title": word, "url": f"https://publisher.org/{i}"}).encode()
                      for i, word in enumerate(words, 1)})
        touched = []

        def pull(url):
            touched.append(url)
            return lists[url]
        batch = adapters.hacker_news(BY_ID["hn"], pull, NOW)
        self.assertEqual({a.subtrack for a in batch.observations}, set(Emerging))
        self.assertTrue(all(a.evidence == Evidence.UNVERIFIED for a in batch.observations))
        self.assertEqual(len(touched), 8)
        self.assertNotIn("https://publisher.org/1", touched)
        self.assertFalse(adapters.emerging("Compiler company announces a funding round"))

    def test_github_metadata_and_rate_stop(self):
        def good(url):
            slug = next(s for s in WATCHLIST if GITHUB + s in url)
            idx = WATCHLIST.index(slug)
            if url.endswith("/latest"):
                return json.dumps({"draft": False, "id": idx + 102, "tag_name": "v1.2",
                                   "html_url": f"https://github.com/{slug}/releases/tag/v1.2",
                                   "published_at": AT}).encode()
            return json.dumps({"full_name": slug, "id": idx + 20, "private": False,
                               "license": {"spdx_id": "Apache-2.0"}, "stargazers_count": 100}).encode()
        successes = adapters.github(BY_ID["github-defensive"], good, NOW).observations
        self.assertEqual(len(successes), len(WATCHLIST))
        self.assertIn("No code", successes[0].confidence)
        self.assertEqual(len({r.event_key for r in successes}), 3)
        calls = []

        def rate(url):
            calls.append(url)
            raise FetchError("rate", "publisher limit", status=429, retry_at=AT)
        with self.assertRaises(FetchError):
            adapters.github(BY_ID["github-defensive"], rate, NOW)
        self.assertEqual(len(calls), 1)

    def test_time_zones_and_dst(self):
        for moment in (datetime(2026, 3, 7, 15, 30, tzinfo=UTC),
                       datetime(2026, 3, 8, 14, 30, tzinfo=UTC),
                       datetime(2026, 10, 31, 14, 30, tzinfo=UTC),
                       datetime(2026, 11, 1, 15, 30, tzinfo=UTC)):
            with self.subTest(moment=moment):
                self.assertIsNone(due_day(moment - timedelta(seconds=1)))
                self.assertEqual(due_day(moment), moment.astimezone(CENTRAL).date())
                self.assertEqual(due_day(moment - timedelta(seconds=1), timer_catchup=True),
                                 moment.astimezone(CENTRAL).date() - timedelta(days=1))
        self.assertIsNone(parse("2026-12-03"))
        self.assertIsNone(parse("2026-12-03T10:00:00"))
        self.assertIsNone(parse("2026-12-04T00:00:00Z", as_of=NOW))
        self.assertEqual(stamp(parse("Thu, 03 Dec 2026 11:00:00 -0600")), AT)


class Adversarial(unittest.TestCase):
    def test_xml_json_html_guards(self):
        for body in (b'<!DOCTYPE feed [<!ENTITY entry "fixture">]><feed>&entry;</feed>',
                     b'<feed>' * 33 + b'</feed>' * 33, b"<feed>"):
            with self.assertRaises(InputError):
                xml_document(body)
        for body in (b'{"a":NaN}', b'{"a":true,"a":false}', b'[' * 2000, b"\x80"):
            with self.assertRaises(InputError):
                json_data(body)
        self.assertEqual(plain_html("<style>ignore</style><p>Hello</p>\u202evil"), "Hello vil")

    def test_no_unsafe_url_or_nonpublic_destination(self):
        for url in ("https://localhost/a", "https://127.0.0.1", "https://[::1]/", "https://user@github.com",
                    "https://github.com:443/a", "https://github.com\\@example.org", "https://github.com/\n",
                    "file:///etc/passwd", "javascript:opaque", "https://node.internal/test"):
            self.assertFalse(citation(url), url)
        self.assertFalse(browser_link("https://community.example.org/story"))
        self.assertTrue(browser_link("https://news.ycombinator.com/item?id=42"))
        for address in ("127.0.0.1", "10.8.0.7", "169.254.1.1", "0.0.0.0", "100.64.0.1",
                        "224.1.1.1", "::1", "fe80::1", "::ffff:8.8.8.8", "64:ff9b::7f00:1"):
            self.assertFalse(public_address(address), address)
        addresses = [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, 443))
                     for ip in ("8.8.8.8", "127.0.0.1")]
        with self.assertRaisesRegex(FetchError, "outside public"):
            destination(addresses)

    def test_redirect_is_checked_before_any_second_transport_call(self):
        target = KEV.urls[0]
        with patch("czi.http_client.getproxies", return_value={}), patch.object(
                HTTPClient, "_once", return_value="https://127.0.0.1/fake") as transport:
            with self.assertRaisesRegex(FetchError, "allowlist"):
                HTTPClient().get(target, allowed=KEV.allows, max_bytes=128, cancel=Event())
            self.assertEqual(transport.call_count, 1)
        with patch("czi.http_client.getproxies", return_value={"https": "http://proxy.example.org"}), patch.object(
                HTTPClient, "_once") as transport:
            with self.assertRaisesRegex(FetchError, "no direct fallback"):
                HTTPClient().get(target, allowed=KEV.allows, max_bytes=128, cancel=Event())
            transport.assert_not_called()

    def test_http_framing_limits_and_rate_answers(self):
        class Reply:
            def __init__(self, status, headers, data=b""):
                self.status, self.headers, self.data = status, Message(), data
                for k, v in headers:
                    self.headers[k] = v

            def read(self, size):
                return self.data[:size]
        for reply, expected in ((Reply(200, [("Content-Length", "1280")]), "size"),
                                (Reply(200, [], b"f" * 50), "size"),
                                (Reply(200, [("Content-Length", "12")], b"f"), "protocol"),
                                (Reply(200, [("Content-Encoding", "gzip")]), "protocol"),
                                (Reply(403, [("X-RateLimit-Remaining", "0")]), "rate"),
                                (Reply(403, []), "http"), (Reply(429, [("Retry-After", "120")]), "rate")):
            with self.subTest(expected=expected), self.assertRaises(FetchError) as caught:
                HTTPClient._consume(reply, 16)
            self.assertEqual(caught.exception.kind, expected)

    def test_socket_timeout_and_tls_failure_are_visible(self):
        reports = [(ssl.SSLError("invalid cert fixture"), "tls"), (TimeoutError(), "timeout")]
        for problem, kind in reports:
            with (self.subTest(kind=kind), patch("czi.http_client.getproxies", return_value={}),
                  patch("czi.http_client.socket.socket", side_effect=problem),
                  self.assertRaises(FetchError) as caught):
                HTTPClient(resolver=lambda *_: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))]).get(
                    KEV.urls[0], allowed=KEV.allows, max_bytes=128, cancel=Event())
            self.assertEqual(caught.exception.kind, kind)

    def test_https_pins_resolved_endpoint_and_reads_bounded_stream(self):
        class Stream:
            endpoint, request = None, b""
            body = bytearray(b'HTTP/1.1 200 OK\r\nContent-Length: 2\r\nETag: "fixture"\r\n\r\n{}')

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def settimeout(self, timeout):
                self.timeout = timeout

            def connect(self, endpoint):
                self.endpoint = endpoint

            def sendall(self, request):
                self.request = request

            def recv_into(self, output):
                size = min(len(output), len(self.body), 13)
                output[:size] = self.body[:size]
                del self.body[:size]
                return size

        sock = Stream()
        host = "raw.githubusercontent.com"
        endpoint = ("8.8.8.8", 443)
        client = HTTPClient(resolver=lambda h, _: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", endpoint)]
                            if h == host else [])
        self.assertTrue(client.tls.check_hostname)
        self.assertEqual(client.tls.verify_mode, ssl.CERT_REQUIRED)
        with (patch("czi.http_client.getproxies", return_value={}),
              patch("czi.http_client.socket.socket", return_value=sock),
              patch.object(client.tls, "wrap_socket", return_value=sock) as handshake):
            result = client.get(KEV.urls[0], allowed=KEV.allows, max_bytes=128, cancel=Event(), etag='"prior"')
        self.assertEqual(sock.endpoint, endpoint)
        handshake.assert_called_once_with(sock, server_hostname=host)
        self.assertIn(b'If-None-Match: "prior"', sock.request)
        self.assertEqual((result.status, result.etag, result.data), (200, '"fixture"', b"{}"))


class Storage(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.paths = paths_at(self.home)
        self.db = Database(self.paths.database)
        self.prefs = Preferences(disabled_sources=tuple(s.id for s in SOURCES if s != KEV))

    def fetch(self, *responses, prefs=None, **kwargs):
        chosen = prefs or self.prefs
        http = FakeHTTP({KEV.urls[0]: responses[0]}) if responses else FakeHTTP({})
        result = refresh(self.paths, self.db, chosen, http=http, clock=lambda: NOW, **kwargs)
        return result, http.calls

    def test_cache_conditional_attempts_notes_and_report_idempotency(self):
        run, _ = self.fetch(Response(200, payload(), etag='"fixture"'))
        self.assertEqual(run.status, "complete")
        self.assertTrue(self.db.list_findings(text='CVE-2026-1234')[0]["urgent"])
        id_ = self.db.list_findings()[0]["event_id"]
        self.db.set_state(id_, AT, saved=True, review="Reviewed", note="Local note", tags=["action"])
        again, calls = self.fetch(Response(304, b""))
        self.assertEqual(calls[0][1], '"fixture"')
        self.assertEqual(again.report_id, run.report_id)
        self.assertEqual(len(archive(self.db)), 1)
        self.assertEqual(self.db.detail(id_)["note"], "Local note")
        self.assertEqual(self.db.list_findings(saved=True)[0]["review"], "Reviewed")
        body = revision(self.db, run.report_id)["body"].decode()
        self.assertIn("no independent deep analysis", body)
        self.assertTrue(all("## " + track in body for track in Track))

    def test_first_seen_and_material_history(self):
        run, _ = self.fetch(Response(200, payload(day="2026-07-01")))
        self.assertEqual(self.db.list_findings()[0]["relevance_basis"], "Catalog date (day precision)")
        self.assertNotIn("Fixture vulnerability", revision(self.db, run.report_id)["body"].decode())
        new, _ = self.fetch(Response(200, payload("Corrected finding", day="2026-07-01")))
        self.assertNotEqual(new.report_id, run.report_id)
        item = self.db.detail(self.db.list_findings()[0]["event_id"])
        self.assertTrue(item["material_at"])
        self.assertEqual(len(item["revisions"]), 2)
        self.assertIn("Fixture vulnerability", item["revisions"][0]["previous_payload"])
        self.assertEqual(revision(self.db, new.report_id)["parent_id"], run.report_id)

    def test_atomic_batch_rolls_back_when_evidence_policy_rejects(self):
        good = adapters.kev(KEV, payload(), NOW).observations[0]
        impostor = replace(good, source_id="sans-isc")
        id_ = self.db.new_run("manual", None, str(DAY), AT, (KEV,))
        self.db.start_source(id_, KEV.id, AT)
        with self.assertRaises(InputError):
            self.db.finish_source(id_, KEV, AT, (good, impostor), "ok")
        self.assertEqual(self.db.list_findings(), [])
        self.assertEqual(self.db.integrity(), ("ok",))

    def test_multi_track_uses_stable_identity(self):
        both = tuple(BY_ID[x] for x in ("arxiv-ai", "arxiv-ai-security"))
        id_ = self.db.new_run("manual", None, str(DAY), AT, both)
        for source in both:
            self.db.start_source(id_, source.id, AT)
            self.db.finish_source(id_, source, AT, adapters.arxiv(source, ATOM.encode(), NOW).observations, "ok")
        self.assertEqual(len(self.db.list_findings()), 1)
        self.assertEqual(len(self.db.list_findings(track=Track.AGI)), 1)
        self.assertEqual(len(self.db.list_findings(track=Track.AI_SECURITY)), 1)

    def test_partial_failed_offline_and_coverage(self):
        good, _ = self.fetch(Response(200, payload()))
        feed = BY_ID["sans-isc"]
        chosen = replace(self.prefs, disabled_sources=tuple(s.id for s in SOURCES if s not in (KEV, feed)))
        client = FakeHTTP({KEV.urls[0]: Response(200, payload()),
                           feed.urls[0]: FetchError("tls", "Fixture TLS failure")})
        incoming = refresh(self.paths, self.db, chosen, http=client, clock=lambda: NOW)
        self.assertEqual(incoming.status, "partial")
        self.assertEqual(self.db.health()["last_success"]["report_id"], good.report_id)
        self.assertEqual(revision(self.db, incoming.report_id)["coverage"], "partial")
        bad, _ = self.fetch(FetchError("network", "Fixture network failure"))
        self.assertEqual(bad.status, "failed")
        self.assertIsNone(bad.report_id)
        off, calls = self.fetch(prefs=replace(self.prefs, offline=True))
        self.assertEqual(off.status, "offline mode")
        self.assertEqual(calls, [])
        self.assertEqual(len(self.db.list_findings()), 1)
        trend = next(r for r in trend_snapshot(self.db, DAY, 30) if r["track"] == Track.OFFENSIVE)
        self.assertEqual((trend["distinct"], trend["covered"], trend["confidence"]), (1, 1, "Limited sampling"))

    def test_schedule_lease_recovery_and_rate_backoff(self):
        with collection_lock(self.paths.lock) as claimed:
            self.assertTrue(claimed)
            deferred, calls = self.fetch(trigger="app")
            self.assertEqual((deferred.status, calls), ("collection already running", []))
        retry = stamp(NOW + timedelta(hours=1))
        first, calls = self.fetch(FetchError("rate", "Fixture quota exceeded", status=429, retry_at=retry), trigger="app")
        self.assertEqual(first.status, "failed")
        self.assertEqual(len(calls), 1)
        # A failed slot may be tried again, but publisher backoff still blocks the request itself.
        again, calls = self.fetch(trigger="timer")
        self.assertEqual((again.status, calls), ("failed", []))
        next_, calls = self.fetch()
        self.assertEqual((next_.status, calls), ("failed", []))
        self.assertEqual(next_.sources[0][-1], "Publisher backoff is still active")

    def test_failed_slot_recovers_and_successful_slot_stays_consumed(self):
        slot = str(DAY)
        offline = FetchError("network", "Fixture network is not up yet")
        first, calls = self.fetch(offline, trigger="timer")
        self.assertEqual((first.status, len(calls)), ("failed", 1))
        self.assertTrue(self.db.attempted(slot))
        self.assertTrue(self.db.attempted(slot, retry_before=stamp(NOW - timedelta(minutes=15))))
        self.assertFalse(self.db.attempted(slot, retry_before=stamp(NOW + timedelta(seconds=1))))
        second, calls = self.fetch(Response(200, payload()), trigger="timer")
        self.assertEqual((second.status, len(calls)), ("complete", 1))
        third, calls = self.fetch(trigger="timer")
        self.assertEqual((third.status, calls), ("scheduled slot already attempted", []))
        self.assertTrue(self.db.attempted(slot, retry_before=stamp(NOW + timedelta(days=1))))
        with self.db.read() as db:
            rows = [tuple(row) for row in db.execute(
                "SELECT status, scheduled_day FROM collection_runs ORDER BY id")]
        self.assertEqual(rows, [("failed", None), ("complete", slot)])

    def test_crashed_run_does_not_hold_the_app_slot_all_day(self):
        self.db.new_run("app", str(DAY), str(DAY), AT, (KEV,))
        self.assertTrue(self.db.attempted(str(DAY), retry_before=stamp(NOW - timedelta(minutes=15))))
        self.assertFalse(self.db.attempted(str(DAY), retry_before=stamp(NOW + timedelta(minutes=15))))
        resumed, _ = self.fetch(Response(200, payload()), trigger="app")
        self.assertEqual(resumed.status, "complete")

    def test_every_unsuccessful_outcome_releases_the_slot(self):
        for status in ("failed", "cancelled", "interrupted", "report failed"):
            with self.subTest(status=status):
                run = self.db.new_run("timer", str(DAY), str(DAY), AT, (KEV,))
                self.assertIsNotNone(run)
                self.db.finish_run(run, status, AT)
                self.assertFalse(self.db.attempted(str(DAY), retry_before=stamp(NOW + timedelta(seconds=1))))
        for status in ("partial", "complete"):
            with self.subTest(status=status):
                day = f"2026-11-{len(status):02d}"
                self.db.finish_run(self.db.new_run("timer", day, day, AT, (KEV,)), status, AT)
                self.assertTrue(self.db.attempted(day, retry_before=stamp(NOW + timedelta(days=1))))
                self.assertIsNone(self.db.new_run("timer", day, day, AT, (KEV,)))

    def test_failed_digest_is_written_by_the_next_scheduled_run(self):
        with patch("czi.collection.save_digest", side_effect=sqlite3.OperationalError("database is locked")):
            first, _ = self.fetch(Response(200, payload()), trigger="timer")
        self.assertEqual((first.status, archive(self.db)), ("report failed", []))
        second, _ = self.fetch(Response(200, payload()), trigger="timer")
        self.assertEqual(second.status, "complete")
        self.assertEqual(len(archive(self.db)), 1)

    def with_sources(self, *enabled):
        return replace(self.prefs, disabled_sources=tuple(s.id for s in SOURCES if s not in enabled))

    def test_run_that_collects_nothing_is_a_failure(self):
        hn = BY_ID["hn"]
        down = FetchError("dns", "Fixture network is not up yet")
        http = FakeHTTP({KEV.urls[0]: down, **dict.fromkeys(hn.urls, down),
                         hn.urls[0]: Response(200, b"[1]"), f"{HN}item/1.json": down})
        run = refresh(self.paths, self.db, self.with_sources(KEV, hn), trigger="timer", http=http, clock=lambda: NOW)
        self.assertEqual([row[1:3] for row in run.sources], [("failed", 0), ("partial", 0)])
        self.assertEqual((run.status, archive(self.db)), ("failed", []))
        self.assertFalse(self.db.attempted(str(DAY), retry_before=stamp(NOW + timedelta(seconds=1))))

    def test_sources_without_a_connection_are_retried_once_another_answers(self):
        feed = BY_ID["sans-isc"]
        rss = b"""<rss version="2.0"><channel><title>Fixture</title><item><title>Fixture diary</title>
            <link>https://isc.sans.edu/diary/1</link><pubDate>Wed, 02 Dec 2026 18:00:00 GMT</pubDate></item></channel></rss>"""
        down = FetchError("dns", "Fixture network is not up yet")
        chosen = self.with_sources(KEV, feed)
        http = FakeHTTP({KEV.urls[0]: [down, Response(200, payload())], feed.urls[0]: Response(200, rss)})
        run = refresh(self.paths, self.db, chosen, trigger="app", http=http, clock=lambda: NOW)
        self.assertEqual((run.status, [row[:2] for row in run.sources]),
                         ("complete", [("cisa-kev", "ok"), ("sans-isc", "ok")]))
        self.assertEqual([url for url, _ in http.calls], [KEV.urls[0], feed.urls[0], KEV.urls[0]])
        health = {row["id"]: row for row in self.db.health()["sources"]}
        self.assertEqual((health["cisa-kev"]["status"], health["cisa-kev"]["error"]), ("ok", None))
        for error, answered, attempts in ((down, Response(200, rss), 2), (down, down, 1),
                                          (FetchError("http", "Publisher returned HTTP 404", status=404),
                                           Response(200, rss), 1)):
            with self.subTest(kind=error.kind, attempts=attempts):
                http = FakeHTTP({KEV.urls[0]: error, feed.urls[0]: answered})
                refresh(self.paths, self.db, chosen, http=http, clock=lambda: NOW)
                self.assertEqual([url for url, _ in http.calls].count(KEV.urls[0]), attempts)

    def test_scheduled_command_reports_a_collision_so_the_service_retries(self):
        env = {f"XDG_{name}_HOME": str(self.home / name.lower()) for name in ("CONFIG", "DATA", "CACHE", "STATE")}
        with patch.dict(os.environ, env), redirect_stdout(io.StringIO()) as out:
            paths = Paths.from_env()
            paths.prepare()
            with collection_lock(paths.lock) as held:
                self.assertTrue(held)
                self.assertEqual(cli.main(["refresh", "--scheduled"]), 2)
                self.assertEqual(cli.main(["refresh"]), 0)
        self.assertEqual(out.getvalue().count("already running"), 2)

    def test_only_publisher_content_counts_as_a_revision(self):
        before = adapters.kev(KEV, payload(), NOW).observations[0].payload()
        for name, value, expected in (
                ("title", "CVE-2026-1234 · Publisher edit", True), ("source_date", "2026-12-04", True),
                ("published_at", "2026-12-03T10:00:00Z", False), ("publisher", "U.S. CISA", False),
                ("canonical_url", "https://www.cisa.gov/elsewhere", False), ("confidence", "Reworded.", False)):
            with self.subTest(field=name):
                self.assertNotEqual(before[name], value)
                self.assertEqual(publisher_changed(before, before | {name: value}), expected)
        dated = before | {"published_at": "2026-12-03T10:00:00Z"}
        self.assertTrue(publisher_changed(dated, dated | {"published_at": "2026-12-03T11:00:00Z"}))

    def test_revision_of_one_source_does_not_mark_another_sources_text(self):
        lower, shown = BY_ID["arxiv-ai"], BY_ID["arxiv-ai-security"]
        self.assertLess(lower.priority, shown.priority)
        edited = ATOM.replace("00101v1", "00101v2").replace("measurement", "measurement, revised")

        def collect(source, text):
            run = self.db.new_run("manual", None, str(DAY), AT, (source,))
            self.db.start_source(run, source.id, AT)
            self.db.finish_source(run, source, AT, adapters.arxiv(source, text.encode(), NOW).observations, "ok")
            return self.db.list_findings()[0]

        collect(lower, ATOM)
        collect(shown, ATOM)
        row = collect(lower, edited)
        self.assertEqual((row["title"], row["material_at"]), ("Formal verification measurement", None))
        row = collect(shown, edited)
        self.assertEqual(row["title"], "Formal verification measurement, revised")
        self.assertTrue(row["material_at"])

    def test_app_wording_change_is_versioned_but_is_not_a_publisher_revision(self):
        self.fetch(Response(200, payload(day="2026-07-01")))
        event = self.db.list_findings()[0]["event_id"]
        original = adapters.kev

        def reworded(*args):
            batch = original(*args)
            return adapters.Batch(tuple(replace(
                obs, confidence="Reworded by a CZI update.", subtrack="Renamed subtrack",
                claims=(replace(obs.claims[0], statement="Reworded claim."),),
                metadata={**{k: v for k, v in obs.metadata.items() if k != "Product"},
                          "Product name": obs.metadata["Product"], "Vulnerability mechanism": "Reworded."},
            ) for obs in batch.observations))

        with patch.object(adapters, "kev", reworded):
            run, _ = self.fetch(Response(200, payload(day="2026-07-01")))
        item = self.db.detail(event)
        self.assertIsNone(item["material_at"])
        self.assertEqual(item["relevance_basis"], "Catalog date (day precision)")
        self.assertEqual([r["reason"] for r in item["revisions"]],
                         ["Link or CZI presentation update", "New source observation"])
        self.assertEqual(item["observation"]["confidence"], "Reworded by a CZI update.")
        with self.db.read() as db:
            counts = tuple(db.execute("SELECT found, changed FROM source_runs WHERE run_id=?", (run.run_id,)).fetchone())
        self.assertEqual(counts, (1, 0))
        with patch.object(adapters, "kev", reworded):
            self.fetch(Response(200, payload("Publisher edit", day="2026-07-01")))
        item = self.db.detail(event)
        self.assertTrue(item["material_at"])
        self.assertEqual(item["revisions"][0]["reason"], "Material source revision")

    def test_publisher_metadata_edit_is_material(self):
        self.fetch(Response(200, payload()))
        changed = payload().replace(b'"knownRansomwareCampaignUse": "Unknown"',
                                    b'"knownRansomwareCampaignUse": "Known"')
        self.assertNotEqual(changed, payload())
        self.fetch(Response(200, changed))
        self.assertTrue(self.db.list_findings()[0]["material_at"])

    def test_word_prefix_search_keeps_identifiers_exact(self):
        self.fetch(Response(200, payload("Acme ransomware vulnerability")))
        plain = Database(self.home / "plain.sqlite3", fts=False)
        run = plain.new_run("manual", None, str(DAY), AT, (KEV,))
        plain.start_source(run, KEV.id, AT)
        plain.finish_source(run, KEV, AT, adapters.kev(
            KEV, payload("Acme ransomware vulnerability"), NOW).observations, "ok")
        for name, db in (("fts", self.db), ("fallback", plain)):
            for text, expected in (("ransom", 1), ("RANSOM acm", 1), ("CVE-2026-1234", 1), ("CVE-2026-123", 0),
                                   ("somware", 0), ("ransom missing", 0)):
                with self.subTest(engine=name, text=text):
                    self.assertEqual(len(db.list_findings(text=text)), expected)

    def test_whole_words_rank_before_prefix_matches_and_short_words_stay_exact(self):
        titles = ["Oracle AI gateway"] + [f"Application {name}" for name in ("Airflow", "Golang", "Organizer")]
        records = [adapters.kev(KEV, payload(title, number=2000 + i), NOW).observations[0]
                   for i, title in enumerate(titles)]
        records.append(adapters.kev(KEV, payload("App store flaw", number=3000, day="2020-01-01"), NOW).observations[0])
        plain = Database(self.home / "plain.sqlite3", fts=False)
        for name, db in (("fts", self.db), ("fallback", plain)):
            run = db.new_run("manual", None, str(DAY), AT, (KEV,))
            db.start_source(run, KEV.id, AT)
            db.finish_source(run, KEV, AT, records, "ok")
            for text, expected in (("ai", ["Oracle AI gateway"]), ("go", []), ("or", []), ("ora", ["Oracle AI gateway"])):
                with self.subTest(engine=name, text=text):
                    self.assertEqual([row["title"].split(" · ")[1] for row in db.list_findings(text=text)], expected)
            with self.subTest(engine=name, text="app"):
                found = [row["title"].split(" · ")[1] for row in db.list_findings(text="app")]
                self.assertEqual((len(found), found[0]), (4, "App store flaw"))

    def test_report_import_original_correction_backup_no_clobber(self):
        src = self.home / "fixture.md"
        raw = b"\xef\xbb\xbf# Original\r\n\r\n<script>untrusted</script>\r\n"
        src.write_bytes(raw)
        first = import_report(self.db, src, DAY, "Owner history", "markdown", AT)
        self.assertEqual(first, import_report(self.db, src, DAY, "Owner history", "markdown", AT))
        src.write_text("Correction", encoding="utf-8")
        corrected = import_report(self.db, src, DAY, "Owner correction", "text", AT, corrects=first)
        self.assertEqual(revision(self.db, corrected)["parent_id"], first)
        self.assertEqual(revision(self.db, corrected)["provenance"], "Owner correction")
        target = self.home / "original.md"
        export_report(self.db, first, target, "original")
        self.assertEqual(target.read_bytes(), raw)
        with self.assertRaises(FileExistsError):
            export_report(self.db, corrected, target, "original")
        period = self.home / "period.json"
        self.assertEqual(export_period(self.db, DAY, DAY, period), 2)
        self.assertEqual(json.loads(period.read_bytes())["schema"], "czi.archive.v1")
        copy = self.home / "backup.sqlite3"
        self.db.backup(copy)
        restored = Database(copy)
        self.assertEqual(restored.integrity(), ("ok",))
        self.assertEqual(revision(restored, first)["original"], raw)
        with self.assertRaises(sqlite3.IntegrityError), restored.write() as db:
            db.execute("DELETE FROM report_revisions WHERE id=?", (first,))
        src.unlink()
        src.symlink_to(target)
        with self.assertRaises(OSError):
            import_report(self.db, src, DAY, "Owner history", "markdown", AT)

    def test_commit_failure_does_not_publish_a_report(self):
        with patch("czi.collection.save_digest", side_effect=sqlite3.OperationalError("fixture")):
            result, _ = self.fetch(Response(200, payload()))
        self.assertEqual(result.status, "report failed")
        self.assertFalse(archive(self.db))
        self.assertEqual(len(self.db.list_findings()), 1)
        self.assertIsNone(self.db.health()["last_success"])

    def test_fts_fallback_and_migration_version(self):
        raw = self.home / "fallback.sqlite3"
        db = Database(raw, fts=False)
        run = db.new_run("manual", None, str(DAY), AT, (KEV,))
        db.start_source(run, KEV.id, AT)
        db.finish_source(run, KEV, AT, adapters.kev(KEV, payload(), NOW).observations, "ok")
        self.assertEqual(len(db.list_findings(text='"CVE-2026" OR')), 0)
        self.assertEqual(len(db.list_findings(text="fixture CVE-2026")), 1)
        with db.write() as conn:
            conn.execute("PRAGMA user_version=999")
        with self.assertRaisesRegex(ValueError, "newer"):
            Database(raw)


class Perf(unittest.TestCase):
    def test_search_on_20000_persisted_findings(self):
        with TemporaryDirectory() as tmp:
            paths = paths_at(Path(tmp))
            start = perf_counter()
            db = Database(paths.database)
            migration_ms = (perf_counter() - start) * 1000
            seed = adapters.kev(KEV, payload(), NOW).observations[0]
            run = db.new_run("manual", None, str(DAY), AT, (KEV,))
            db.start_source(run, KEV.id, AT)

            def rows():
                for i in range(10000, 30000):
                    cve = f"CVE-2026-{i}"
                    yield replace(seed, title=f"{cve} test record", cve_ids=(cve,), event_key="cve:" + cve,
                                  source_record_id=cve)

            start = perf_counter()
            self.assertEqual(db.finish_source(run, KEV, AT, rows(), "ok")[0], 20000)
            ingest_s = perf_counter() - start
            samples = []
            for _ in range(7):
                start = perf_counter()
                found = db.list_findings(text="CVE-2026-29999", limit=20)
                samples.append((perf_counter() - start) * 1000)
                self.assertEqual(len(found), 1)
            print(f"\nCZI benchmark | Python {platform.python_version()} | SQLite {sqlite3.sqlite_version} | "
                  f"FTS5={db.fts} | migration {migration_ms:.1f} ms | ingest 20,000 in {ingest_s:.2f} s | "
                  f"exact-ID median {sorted(samples)[3]:.2f} ms | DB {paths.database.stat().st_size:,} bytes")
