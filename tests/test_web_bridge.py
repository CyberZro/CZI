from http.client import HTTPConnection
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from czi.adapters import kev
from czi.newsroom import story_payload
from czi.sources import BY_ID
from czi.store import Database
from czi.timekeeping import stamp
from czi.web_bridge import default_static_dir, make_server
from test_core import NOW, paths_at, payload


class WebBridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.paths = paths_at(root / "state")
        self.db = Database(self.paths.database)
        source = BY_ID["cisa-kev"]
        run = self.db.new_run("manual", None, "2026-12-03", stamp(NOW), (source,))
        self.db.start_source(run, source.id, stamp(NOW))
        record = kev(source, payload(), NOW).observations[0]
        self.db.finish_source(run, source, stamp(NOW), (record,), "ok")
        self.db.finish_run(run, "complete", stamp(NOW))
        self.event_id = self.db.list_findings()[0]["event_id"]
        self.db.set_state(self.event_id, stamp(NOW), saved=False, review="Unread", note="Native private note", tags=[])
        static = root / "dist"
        (static / "assets").mkdir(parents=True)
        (static / "index.html").write_text('<html><head><script src="/assets/app.js"></script></head><body>CZI</body></html>', encoding="utf-8")
        (static / "assets" / "app.js").write_text("document.body.dataset.ready = 'true';", encoding="utf-8")
        (root / "secret.txt").write_text("not public", encoding="utf-8")
        self.server = make_server(self.db, static_dir=static, port=0)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join, 2)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def test_server_can_restart_on_the_same_port_at_once(self):
        port = self.server.server_port
        self.assertEqual(self.request("GET", "/api/edition")[0], 200)
        with self.assertRaises(OSError):
            make_server(self.db, static_dir=self.server.static_dir, port=port)
        self.server.shutdown()
        self.server.server_close()
        make_server(self.db, static_dir=self.server.static_dir, port=port).server_close()

    def test_default_static_dir_covers_checkout_and_installed_layouts(self):
        root = Path(self.tmp.name)
        for name, module, assets in (("checkout", "src/czi/web_bridge.py", "web/dist"),
                                     ("installed", "czi-app/czi/web_bridge.py", "czi-app/web/dist")):
            with self.subTest(layout=name):
                base = root / name
                (base / module).parent.mkdir(parents=True)
                self.assertFalse((default_static_dir(base / module) / "index.html").exists())
                (base / assets).mkdir(parents=True)
                (base / assets / "index.html").write_text("CZI", encoding="utf-8")
                self.assertEqual(default_static_dir(base / module), (base / assets).resolve())
        self.assertTrue((default_static_dir() / "index.html").is_file(), "The checkout ships a prebuilt web/dist")

    def request(self, method, path, *, host=None, origin=None):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        headers = {}
        if host is not None:
            headers["Host"] = host
        if origin is not None:
            headers["Origin"] = origin
        connection.request(method, path, headers=headers)
        response = connection.getresponse()
        body = response.read()
        headers = dict(response.getheaders())
        status = response.status
        connection.close()
        return status, headers, body

    def test_health_edition_and_story_are_read_only_json(self):
        status, headers, body = self.request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(json.loads(body), {"status": "ok", "schema": "czi.edition.v1", "mode": "read-only"})
        status, _, body = self.request("GET", "/api/edition")
        self.assertEqual(status, 200)
        edition = json.loads(body)
        self.assertEqual(edition["schema"], "czi.edition.v1")
        self.assertEqual(edition["stories"][0]["id"], self.event_id)
        status, _, body = self.request("GET", f"/api/story?id={self.event_id}")
        self.assertEqual(status, 200)
        story = json.loads(body)["story"]
        self.assertEqual(story["id"], self.event_id)
        self.assertNotIn("note", story)
        self.assertNotIn("note", story_payload(self.db, self.event_id))
        self.assertEqual(self.request("GET", "/api/story?id=999999")[0], 404)
        self.assertEqual(self.request("GET", "/api/story?id=0")[0], 400)
        self.assertEqual(self.request("GET", "/api/story?id=999999999999999999999999999")[0], 400)
        self.assertEqual(self.request("GET", "/api/edition?refresh=1")[0], 400)

    def test_mutation_methods_are_rejected_without_collection(self):
        previous_run = self.db.health()["latest"]["id"]
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            with self.subTest(method=method):
                status, _, body = self.request(method, "/api/edition")
                self.assertEqual(status, 405)
                self.assertIn("policy", json.loads(body)["error"])
        self.assertEqual(self.db.health()["latest"]["id"], previous_run)

    def test_loopback_host_and_origin_policy(self):
        self.assertEqual(self.request("GET", "/api/health", host="evil.example")[0], 403)
        self.assertEqual(self.request("GET", "/api/health", origin="https://evil.example")[0], 403)
        self.assertEqual(self.request("GET", "/api/health", origin="http://localhost:bad")[0], 403)
        self.assertEqual(self.request("GET", "/api/health", origin="http://evil@localhost:5173")[0], 403)
        self.assertEqual(self.request("POST", "/api/edition", origin="http://localhost:bad")[0], 403)
        self.assertEqual(self.request("GET", "/api/health", origin="http://localhost:5173")[0], 200)
        expected = f"127.0.0.1:{self.server.server_port}"
        self.assertEqual(self.request("GET", "/api/health", host=expected)[0], 200)

    def test_database_read_failure_returns_a_controlled_error(self):
        with patch("czi.web_bridge.edition_json", side_effect=sqlite3.OperationalError("fixture read failure")):
            status, _, body = self.request("GET", "/api/edition")
        self.assertEqual(status, 500)
        self.assertNotIn("fixture read failure", json.loads(body)["error"])

    def test_static_csp_and_traversal_rejection(self):
        status, headers, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"CZI", body)
        self.assertIn("script-src 'self'", headers["Content-Security-Policy"])
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(self.request("GET", "/assets/app.js")[0], 200)
        self.assertEqual(self.request("GET", "/..%2Fsecret.txt")[0], 400)
        self.assertEqual(self.request("GET", "/%5Csecret.txt")[0], 400)
        self.assertEqual(self.request("GET", "/missing.js")[0], 404)
        self.assertEqual(self.request("GET", "/api/not-real")[0], 404)
