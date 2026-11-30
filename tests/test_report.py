"""Tests for the report path: the dashboard's `/internal/report`, its structured copy, its expiry, and the Sprite holds;
and the run page's access check with each session's visible repositories cached.

- The dashboard runs as a real HTTP server on a loopback port with a scratch database. The
  worker's dispatch reply is replaced, so a report can be posted before the verdict is recorded.
- The hold runs curl against a fake Tasks API on a Unix socket in a scratch directory.
- The investigation's hold is taken by `queue_investigation` and released by `run_investigation`, with
  the agent and the report's post replaced, on a fresh queue of two.
- The access check replaces GitHub's repository listing (`github_access.repositories`) with a function.

NOTE. The replaced dispatch and the fake socket are provisional stand-ins. The real Tasks API is
      on the Sprite only (`/.sprite/api.sock`).
"""
import http.client
import json
import os
import queue
import socketserver
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from cryptography.fernet import Fernet

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app  # noqa: E402

WORKER_KEY = "worker-key"
UNPROVEN_RESULT = {"engine": "Forma SMT", "flagged": True, "verdict": "Unproven", "summary": "0 proved, 1 unproven."}
# Values from the agent's real output on the kvrec demo repository at its bug commit, a finding and a group cut short.
FINDING = {"file": "src/kvrec.c", "line": 39, "verdict": "confirmed", "poc_hex": "4b5652310110", "claim": None,
           "patch_checks": {"scope": "passed"}, "patch_checked": True, "usd": 0.2724}
GROUP = {"group": 3, "file": "src/kvrec.c", "lines": [39], "status": "investigated",
         "entry": {"cause": "likely bug", "confidence": 0.95, "lines": ["src/kvrec.c:39"]}}


class ReportRoute(unittest.TestCase):
    def setUp(self):
        scratch_directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        patches = {"DB": str(scratch_directory / "runs.sqlite"), "WORKER_KEY": WORKER_KEY, "WORKER_ONLY": False,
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

    def add_run(self, run_id, status, report_status=None, finished_at=None):
        with app.db() as conn:
            conn.execute("INSERT INTO runs(id,repo,ref,sha,job,attempt,status,finished,report_status) "
                         "VALUES (?,?,'refs/heads/main',?,?,1,?,?,?)",
                         (run_id, app.REPO, "b" * 40, int(run_id, 16) % 2 ** 31, status, finished_at, report_status))

    def stored_report(self, run_id):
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
        original_request = app.request

        def dispatch(url, data=None, headers=None, timeout=12, max_bytes=None):
            if url.endswith("/internal/report"):
                return original_request(url, data, headers, timeout)
            app.post_report(data["run"], "ready", "Reported before the verdict.")  # the worker posts first
            return {"result": UNPROVEN_RESULT, "events": [], "report": "investigating"}

        with mock.patch.object(app, "request", dispatch), app.db() as conn:
            app.process(conn.execute("SELECT * FROM runs WHERE id=?", ("a" * 24,)).fetchone())
        self.assertEqual(self.stored_report("a" * 24), ("completed", "ready", "Reported before the verdict."))

    def test_report_for_a_run_awaiting_one_is_stored_once(self):
        self.add_run("c" * 24, "completed", "investigating", app.now())
        app.post_report("c" * 24, "ready", "é" * app.REPORT_LIMIT)  # escaped as JSON, three times its UTF-8 size
        status, report_status, report = self.stored_report("c" * 24)
        self.assertEqual((report_status, report.endswith("é\n\n(Report cut to fit 64 KiB.)")), ("ready", True))
        self.assertEqual(self.post({"run": "c" * 24, "status": "failed", "report": "again"}), 409)

    def test_refused_reports(self):
        self.add_run("d" * 24, "completed")  # finished without awaiting a report
        self.add_run("e" * 24, "completed", "investigating", app.now())
        report = {"run": "e" * 24, "status": "ready", "report": "text"}
        refusal_cases = [({**report, "run": "f" * 24}, {}, 404), ({**report, "run": "d" * 24}, {}, 409),
                         (report, {"key": "wrong"}, 401), ({**report, "report": "x" * (app.REPORT_LIMIT + 1)}, {}, 400),
                         (report, {"length": app.REPORT_BODY_LIMIT + 1}, 400), ({**report, "status": "done"}, {}, 400)]
        for body, options, expected_status in refusal_cases:
            with self.subTest(expected_status=expected_status, options=options, run=body["run"][0]):
                self.assertEqual(self.post(body, **options), expected_status)
        self.assertEqual(self.stored_report("e" * 24), ("completed", "investigating", None))

    def run_page(self, run_id):
        """The run detail that the run page reads, for a signed-in user who can see the run's repository."""
        with app.db() as conn:
            conn.execute("UPDATE runs SET repo_id=1 WHERE id=?", (run_id,))
        with mock.patch.object(app.Handler, "github_session_repos", lambda handler: {1: app.REPO}):
            connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
            connection.request("GET", f"/api/ui/runs/{run_id}")
            run = json.loads(connection.getresponse().read())["run"]
            connection.close()
        return run["report"], run["report_details"]

    def test_structured_copy_keeps_the_documented_keys_and_reaches_the_run_page(self):
        self.add_run("7" * 24, "completed", "investigating", app.now())
        self.add_run("8" * 24, "completed", "investigating", app.now())
        details = {"findings": [{**FINDING, "patch_checks": {"scope": "passed", "lint": "passed"}, "extra": 1}],
                   "investigation": [{**GROUP, "entry": {**GROUP["entry"], "extra": 1}}], "usd": 1.1, "status": "ready"}
        self.assertEqual(self.post({"run": "7" * 24, "status": "ready", "report": "text", "details": details}), 200)
        self.assertEqual(self.run_page("7" * 24), ("text", {"findings": [FINDING], "investigation": [GROUP], "usd": 1.1}))
        self.assertEqual(self.post({"run": "8" * 24, "status": "ready", "report": "older worker"}), 200)
        self.assertEqual(self.run_page("8" * 24), ("older worker", None))

    def test_structured_copies_of_a_wrong_type_or_size_are_refused(self):
        self.add_run("9" * 24, "completed", "investigating", app.now())
        refused_copies = [[], {"findings": []}, {"investigation": []}] + [{"findings": [], "investigation": [], **invalid_field} for invalid_field in (
            {"findings": {}}, {"findings": [{**FINDING, "line": "39"}]}, {"usd": True}, {"wall_s": float("nan")},  # with both keys,
            {"findings": [{**FINDING, "patch_checks": {"scope": True}}]}, {"investigation": [{**GROUP, "entry": {"confidence": "high"}}]},
            {"findings": [{**FINDING, "claim": "x" * app.REPORT_DETAILS_LIMIT}]})]  # so each is refused for its own fault
        for details in refused_copies:
            with self.subTest(details=str(details)[:80]):
                self.assertEqual(self.post({"run": "9" * 24, "status": "ready", "report": "text", "details": details}), 400)
        self.assertEqual(self.stored_report("9" * 24), ("completed", "investigating", None))

    def test_run_page_access_is_unchanged_with_each_sessions_repositories_cached(self):
        self.add_run("6" * 24, "completed")
        self.enterContext(mock.patch.dict(os.environ, {"FORMALLABS_SESSION_KEY": Fernet.generate_key().decode()}))
        self.enterContext(mock.patch.object(app.github, "ENABLED", True))
        self.enterContext(mock.patch.dict(app.SESSION_REPOSITORIES, clear=True))
        lookups = []

        def repositories(token):  # the session named "failing" cannot be checked with GitHub
            lookups.append(token)
            if token == "failing":
                raise OSError("GitHub did not answer")
            return {1: app.REPO} if token == "owner" else {2: "someone/else"}

        def refresh(**fields):  # slow, so that two requests at once would both reach it without the lookup lock
            time.sleep(0.3)
            refreshes.append(fields["refresh_token"])
            return {"access_token": "owner", "expires_in": 3600}

        refreshes = []
        self.enterContext(mock.patch.object(app.github, "repositories", repositories))
        self.enterContext(mock.patch.object(app.github, "user_token", refresh))
        with app.db() as conn:
            conn.execute("UPDATE runs SET repo_id=1 WHERE id=?", ("6" * 24,))
            for session in ("owner", "other", "failing", "expiring"):  # each session's token is its name
                credential = json.dumps({"access_token": session, "refresh_token": session, "email": "",
                                         "expires_at": time.time() + (0 if session == "expiring" else 3600)})
                conn.execute("INSERT INTO github_sessions VALUES (?,?,?)",
                             (app.digest(session), app.github.cipher().encrypt(credential.encode()), int(time.time()) + 600))

        def status(method, path, session):
            connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
            connection.request(method, path, headers={"Cookie": f"__Host-fl-session={session}", "Origin": app.BASE})
            response_status = connection.getresponse().status
            connection.close()
            return response_status

        run_page = f"/api/ui/runs/{'6' * 24}"
        with mock.patch.object(app, "SESSION_REPOSITORIES_SECONDS", 0):  # kept no time, so each request asks GitHub
            self.assertEqual([status("GET", run_page, "other") for _ in range(2)], [404, 404])
        self.assertEqual([status("GET", run_page, session) for session in ("owner", "owner", "other", "failing", "failing", "none")],
                         [200, 200, 404, 401, 401, 401])
        with ThreadPoolExecutor(2) as pool:  # two requests at once from a session whose token must be refreshed
            self.assertEqual(list(pool.map(lambda _: status("GET", run_page, "expiring"), range(2))), [200, 200])
        self.assertEqual(refreshes, ["expiring"])  # the refresh token is spent once
        # One lookup a session while it is kept, and one for the refreshed token; a failure is not kept
        self.assertEqual(lookups, ["other", "other", "owner", "other", "failing", "failing", "owner"])
        self.assertEqual(status("POST", "/github/logout", "owner"), 303)
        self.assertEqual((status("GET", run_page, "owner"), app.digest("owner") in app.SESSION_REPOSITORIES), (401, False))
        with app.db() as conn:  # a session that expires while its repositories are still kept
            conn.execute("DELETE FROM github_sessions WHERE id=?", (app.digest("other"),))
        self.assertEqual((status("GET", run_page, "other"), app.digest("other") in app.SESSION_REPOSITORIES), (401, True))

    def test_reports_not_back_in_45_minutes_time_out(self):
        def finished_minutes_ago(minutes):
            return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat(timespec="seconds")
        self.add_run("1" * 24, "completed", "investigating", finished_minutes_ago(46))
        self.add_run("2" * 24, "completed", "investigating", finished_minutes_ago(44))
        with app.db() as conn:
            app.expire_reports(conn)
        self.assertEqual([self.stored_report(run_id)[1] for run_id in ("1" * 24, "2" * 24)],
                         ["timed out", "investigating"])
        self.assertEqual(self.post({"run": "1" * 24, "status": "ready", "report": "late"}), 409)


class FakeTasksApi(BaseHTTPRequestHandler):
    def do_PUT(self):
        self.record(200)

    def do_DELETE(self):
        self.record(204)

    def record(self, status):
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        self.server.recorded_requests.append((self.command, self.path, json.loads(body) if body else None))
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *arguments):
        pass  # a Unix socket has no client address to log


def fake_tasks_api(test_case):
    """Start the fake Tasks API for one test and point the app's socket at it; returns the server."""
    socket_path = Path(test_case.enterContext(tempfile.TemporaryDirectory())) / "api.sock"
    server = socketserver.ThreadingUnixStreamServer(str(socket_path), FakeTasksApi)
    server.recorded_requests = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    test_case.addCleanup(server.server_close)
    test_case.addCleanup(server.shutdown)
    test_case.enterContext(mock.patch.object(app, "SPRITE_API_SOCKET", socket_path))
    return server


class SpriteHold(unittest.TestCase):
    def test_hold_is_renewed_and_deleted(self):
        server = fake_tasks_api(self)
        with mock.patch.object(app, "HOLD_REFRESH_SECONDS", 0.2):
            with app.held("formallabs-investigation"):
                time.sleep(0.5)
        expected_renewal = ("PUT", "/v1/tasks/formallabs-investigation", {"expire": "5m"})
        self.assertEqual((server.recorded_requests[:2], server.recorded_requests[-1]),
                         ([expected_renewal, expected_renewal], ("DELETE", "/v1/tasks/formallabs-investigation", None)))
        self.assertTrue(all(recorded_request == expected_renewal for recorded_request in server.recorded_requests[:-1]))


INVESTIGATION_TASK_PUT = ("PUT", "/v1/tasks/formallabs-investigation", {"expire": "5m"})
INVESTIGATION_TASK_DELETE = ("DELETE", "/v1/tasks/formallabs-investigation", None)


class InvestigationHold(unittest.TestCase):
    def setUp(self):
        self.server = fake_tasks_api(self)
        self.scratch_directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.object(app, "INVESTIGATION_QUEUE", queue.Queue(maxsize=2)))
        self.enterContext(mock.patch.object(app, "investigate", lambda investigation: ("ready", "Report.", None)))
        self.posted_reports = []  # each posted report's run, with the Tasks API calls made before it was posted
        self.enterContext(mock.patch.object(app, "post_report", lambda run_id, *report: self.posted_reports.append(
            (run_id, list(self.server.recorded_requests)))))
        self.addCleanup(self.run_queued_investigations)  # so a failed test leaves no holder to the next one

    def queue_investigation(self, run_id):
        """Queue an investigation as an unproven verdict does; returns "investigating" or "skipped"."""
        work_directory = Path(tempfile.mkdtemp(dir=self.scratch_directory))
        return app.queue_investigation({"run": run_id, "repo": app.REPO, "sha": "b" * 40}, b"{}",
                                       work_directory / "archive", [], work_directory)

    def run_queued_investigations(self):
        """Run the queued investigations in order, as the investigator thread does."""
        while not app.INVESTIGATION_QUEUE.empty():
            app.run_investigation(app.INVESTIGATION_QUEUE.get_nowait())

    def test_queueing_an_investigation_puts_the_task_before_it_returns(self):
        self.assertEqual(self.queue_investigation("a" * 24), "investigating")
        self.assertEqual(self.server.recorded_requests, [INVESTIGATION_TASK_PUT])

    def test_overlapping_investigations_delete_the_task_once_after_the_second(self):
        self.queue_investigation("a" * 24)
        self.queue_investigation("b" * 24)  # queued while the first still holds the task
        app.run_investigation(app.INVESTIGATION_QUEUE.get_nowait())
        self.assertEqual(self.server.recorded_requests, [INVESTIGATION_TASK_PUT])  # the second still holds it
        app.run_investigation(app.INVESTIGATION_QUEUE.get_nowait())
        self.assertEqual(self.server.recorded_requests, [INVESTIGATION_TASK_PUT, INVESTIGATION_TASK_DELETE])
        # Each report was posted while the task was live
        self.assertEqual(self.posted_reports, [("a" * 24, [INVESTIGATION_TASK_PUT]), ("b" * 24, [INVESTIGATION_TASK_PUT])])

    def test_full_queue_leaves_no_hold_behind(self):
        self.assertEqual([self.queue_investigation(run_id * 24) for run_id in "abc"],
                         ["investigating", "investigating", "skipped"])
        self.assertEqual(self.server.recorded_requests, [INVESTIGATION_TASK_PUT])  # the skipped run made no call
        self.run_queued_investigations()
        self.assertEqual(self.server.recorded_requests, [INVESTIGATION_TASK_PUT, INVESTIGATION_TASK_DELETE])
        self.assertEqual([run_id for run_id, _ in self.posted_reports], ["a" * 24, "b" * 24])


if __name__ == "__main__":
    unittest.main()
