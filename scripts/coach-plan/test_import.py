"""Checks for import.py with made-up data. Needs PyMuPDF installed, no PDF and no server."""
import copy
import importlib.util
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
from urllib.error import HTTPError

spec = importlib.util.spec_from_file_location("coach_import", Path(__file__).with_name("import.py"))
coach = importlib.util.module_from_spec(spec)
spec.loader.exec_module(coach)


def row(name, videos=(), **extra):
    return dict(name=name, sets=3, target="8-10", load="20", warm=False, notes=[], videos=list(videos), **extra)


DAYS = [{"title": "Push", "rows": [row("Peck Deck", ["https://youtu.be/a", "https://youtu.be/a"]),
                                   row("Made Up Press", ["https://youtu.be/b"])]},
        {"title": "Pull", "rows": [row("Barbell Curl")]}]


class MergeTest(unittest.TestCase):
    def test_second_import_adds_nothing(self):
        state = {"unit": "kg"}
        self.assertEqual(coach.merge(state, DAYS, "Block 1 Week 1"), (2, 2))
        before = copy.deepcopy(state)
        self.assertEqual(coach.merge(state, DAYS, "block 1 week 1"), (0, 0))
        self.assertEqual(state, before)

    def test_counts_hold_no_plan_contents(self):
        self.assertEqual(coach.counts(DAYS), [{"exercises": 2, "videos": 2}, {"exercises": 1, "videos": 0}])


class ServerTest(unittest.TestCase):
    def url(self, value):
        with TemporaryDirectory() as empty, mock.patch.object(coach, "CONFIG", Path(empty)), \
                mock.patch.dict(os.environ, {"OPENGYM_URL": value}):
            return coach.server_url()

    def test_only_https_or_this_machine(self):
        self.assertEqual(self.url("https://gym.example.com:8443/\n"), "https://gym.example.com:8443")
        self.assertEqual(self.url("http://127.0.0.1:18080"), "http://127.0.0.1:18080")
        for bad in ("", "gym.example.com", "http://gym.example.com", "http://localhost.example.com", "file:///x"):
            with self.assertRaises(ValueError, msg=bad):
                self.url(bad)

    def test_saved_file_is_used(self):
        with TemporaryDirectory() as folder, mock.patch.object(coach, "CONFIG", Path(folder)), \
                mock.patch.dict(os.environ, {"OPENGYM_URL": ""}):
            Path(folder, "url").write_text("https://gym.example.com\n")
            self.assertEqual(coach.server_url(), "https://gym.example.com")

    def test_token_does_not_follow_a_redirect(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.path)
                self.send_response(302)
                self.send_header("Location", "/elsewhere")
                self.end_headers()

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with mock.patch.dict(os.environ, {"OPENGYM_URL": f"http://127.0.0.1:{server.server_port}"}), \
                    self.assertRaises(HTTPError):
                coach.api("ogt_test", "me")
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(seen, ["/api/token/me"])


if __name__ == "__main__":
    unittest.main()
