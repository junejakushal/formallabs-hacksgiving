"""Tests for the report path: the dashboard's `/internal/report`, its expiry, and the Sprite hold.

- The dashboard runs as a real HTTP server on a loopback port with a scratch database. The
  worker's dispatch reply is replaced, so a report can be posted before the verdict is recorded.
- The hold runs curl against a fake Tasks API on a Unix socket in a scratch directory.

NOTE. The replaced dispatch and the fake socket are provisional stand-ins. The real Tasks API is
      on the Sprite only (`/.sprite/api.sock`).
"""
import http.client
import json
import socketserver
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app  # noqa: E402

WORKER_KEY = "worker-key"
UNPROVEN_RESULT = {"engine": "Forma SMT", "flagged": True, "verdict": "Unproven", "summary": "0 proved, 1 unproven."}


class ReportRoute(unittest.TestCase):
    def setUp(self):
        scratch = Path(self.enterContext(tempfile.TemporaryDirectory()))
        patches = {"DB": str(scratch / "runs.sqlite"), "WORKER_KEY": WORKER_KEY, "WORKER_ONLY": False,
                   "WORKER_URL": "http://worker.invalid"}
        for name, value in patches.items():
            self.enterContext(mock.patch.object(app, name, value))
        app.init()
        server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_port
        self.enterContext(mock.patch.object(app, "BASE", f"http://127.0.0.1:{self.port}"))

    def add_run(self, run_id, status, report_status=None, finished=None):
        with app.db() as conn:
            conn.execute("INSERT INTO runs(id,repo,ref,sha,job,attempt,status,finished,report_status) "
                         "VALUES (?,?,'refs/heads/main',?,?,1,?,?,?)",
                         (run_id, app.REPO, "b" * 40, int(run_id, 16) % 2 ** 31, status, finished, report_status))

    def stored(self, run_id):
        with app.db() as conn:
            return tuple(conn.execute("SELECT status, report_status, report FROM runs WHERE id=?", (run_id,)).fetchone())

    def post(self, body, key=WORKER_KEY, length=None):
        """POST to /internal/report; returns the status code. `length` sends only a Content-Length header."""
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        payload = json.dumps(body).encode()
        headers = {"Authorization": f"Bearer {key}", "Content-Length": str(length or len(payload))}
        connection.request("POST", "/internal/report", body=None if length else payload, headers=headers)
        status = connection.getresponse().status
        connection.close()
        return status

    def test_report_that_arrives_before_the_verdict_is_kept(self):
        self.add_run("a" * 24, "running")
        real_request = app.request

        def dispatch(url, data=None, headers=None, timeout=12, max_bytes=None):
            if url.endswith("/internal/report"):
                return real_request(url, data, headers, timeout)
            app.post_report(data["run"], "ready", "Reported before the verdict.")  # the worker posts first
            return {"result": UNPROVEN_RESULT, "events": [], "report": "investigating"}

        with mock.patch.object(app, "request", dispatch), app.db() as conn:
            app.process(conn.execute("SELECT * FROM runs WHERE id=?", ("a" * 24,)).fetchone())
        self.assertEqual(self.stored("a" * 24), ("completed", "ready", "Reported before the verdict."))

    def test_report_for_a_run_awaiting_one_is_stored_once(self):
        self.add_run("c" * 24, "completed", "investigating", app.now())
        app.post_report("c" * 24, "ready", "é" * app.REPORT_LIMIT)  # escaped as JSON, three times its UTF-8 size
        status, report_status, report = self.stored("c" * 24)
        self.assertEqual((report_status, report.endswith("é\n\n(Report cut to fit 64 KiB.)")), ("ready", True))
        self.assertEqual(self.post({"run": "c" * 24, "status": "failed", "report": "again"}), 409)

    def test_refused_reports(self):
        self.add_run("d" * 24, "completed")  # finished without awaiting a report
        self.add_run("e" * 24, "completed", "investigating", app.now())
        report = {"run": "e" * 24, "status": "ready", "report": "text"}
        cases = [({**report, "run": "f" * 24}, {}, 404), ({**report, "run": "d" * 24}, {}, 409),
                 (report, {"key": "wrong"}, 401), ({**report, "report": "x" * (app.REPORT_LIMIT + 1)}, {}, 400),
                 (report, {"length": app.REPORT_BODY_LIMIT + 1}, 400), ({**report, "status": "done"}, {}, 400)]
        for body, options, code in cases:
            with self.subTest(code=code, options=options, run=body["run"][0]):
                self.assertEqual(self.post(body, **options), code)
        self.assertEqual(self.stored("e" * 24), ("completed", "investigating", None))

    def test_reports_not_back_in_45_minutes_time_out(self):
        def finished(minutes):
            return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat(timespec="seconds")
        self.add_run("1" * 24, "completed", "investigating", finished(46))
        self.add_run("2" * 24, "completed", "investigating", finished(44))
        with app.db() as conn:
            app.expire_reports(conn)
        self.assertEqual([self.stored(run_id)[1] for run_id in ("1" * 24, "2" * 24)], ["timed out", "investigating"])
        self.assertEqual(self.post({"run": "1" * 24, "status": "ready", "report": "late"}), 409)


class FakeTasksApi(BaseHTTPRequestHandler):
    def do_PUT(self):
        self.record(200)

    def do_DELETE(self):
        self.record(204)

    def record(self, status):
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        self.server.calls.append((self.command, self.path, json.loads(body) if body else None))
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *arguments):
        pass  # a Unix socket has no client address to log


class SpriteHold(unittest.TestCase):
    def test_hold_is_renewed_and_deleted(self):
        socket_path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "api.sock"
        server = socketserver.ThreadingUnixStreamServer(str(socket_path), FakeTasksApi)
        server.calls = []
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with mock.patch.object(app, "SPRITE_API_SOCKET", socket_path), mock.patch.object(app, "HOLD_REFRESH_SECONDS", 0.2):
            with app.held("formallabs-investigation"):
                time.sleep(0.5)
        renewal = ("PUT", "/v1/tasks/formallabs-investigation", {"expire": "5m"})
        self.assertEqual((server.calls[:2], server.calls[-1]),
                         ([renewal, renewal], ("DELETE", "/v1/tasks/formallabs-investigation", None)))
        self.assertTrue(all(call == renewal for call in server.calls[:-1]))


if __name__ == "__main__":
    unittest.main()
