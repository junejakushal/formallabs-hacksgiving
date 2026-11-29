"""Tests for the worker's source flow: extraction, the flow choice, the engine and agent calls and the alert.

- Extraction uses real GitHub tarballs from codeload: madler/zlib at a28e8d5 (no links) and
  libexpat/libexpat at 3050ac8 (`README.md` is a symlink); the caps are lowered as parameters.
- The flow choice, the pilot gate, every engine status, the engine's environment and the alert
  use a fake `formallabs-verify` and replaced GitHub calls. The investigation queued after an
  unproven verdict uses the same script as a fake `formallabs-investigate`, or none at all.

NOTE. The fake commands and the replaced calls are provisional stand-ins. Each run downloads three
      archives from codeload, one of them cut at 1 MiB.
"""
import io
import json
import os
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app  # noqa: E402
import verifier  # noqa: E402

ZLIB_ARCHIVE_URL = "https://codeload.github.com/madler/zlib/legacy.tar.gz/a28e8d5acad59823917e4e556a87584a803ac15e"
EXPAT_ARCHIVE_URL = "https://codeload.github.com/libexpat/libexpat/legacy.tar.gz/3050ac82db88a48c373525ad18d15770146ccd61"
FAKE_ENGINE_SCRIPT = """#!/usr/bin/env python3
import json, os, subprocess, sys, time
from pathlib import Path
here = Path(sys.argv[0]).parent
behaviour = json.loads((here / "behaviour.json").read_text())
child = subprocess.Popen(["sleep", "60"], stdout=subprocess.DEVNULL)  # a compiler left running
job = json.loads(Path(sys.argv[2]).read_text()) if sys.argv[1] == "--job" else None  # the agent's job file
(here / "call.json").write_text(json.dumps({"argv": sys.argv[1:], "environment": dict(os.environ),
                                            "cwd": os.getcwd(), "child": child.pid, "job": job}))
time.sleep(behaviour.get("sleep", 0))
sys.stdout.write(behaviour["stdout"])
sys.exit(behaviour.get("exit", 0))
"""
UNPROVEN_SITE = {"harness": "inflate", "file": "inflate.c", "line": 42, "function": "inflate",
        "kind": "out-of-bounds write", "detail": "the write can leave its buffer"}
archives = {}


def setUpModule():
    archives["zlib"] = app.fetch(ZLIB_ARCHIVE_URL, timeout=60, max_bytes=app.SOURCE_ARCHIVE_LIMIT)
    archives["expat"] = app.fetch(EXPAT_ARCHIVE_URL, timeout=60, max_bytes=app.SOURCE_ARCHIVE_LIMIT)


def engine_output(status="ok", counts=(12, 0, 0), unproven=(), message=""):
    return json.dumps({"schema": 1, "status": status, "message": message,
                       "counts": dict(zip(("proved", "unproven", "unknown"), counts)),
                       "harnesses": [], "unproven": list(unproven)})


class Extraction(unittest.TestCase):
    def setUp(self):
        self.destination = Path(self.enterContext(tempfile.TemporaryDirectory())) / "archive"

    def test_real_tarball_extracts_in_full(self):
        tree = verifier.extract_source(archives["zlib"], self.destination)
        extracted = {str(path.relative_to(self.destination)) for path in tree.rglob("*") if path.is_file()}
        with tarfile.open(fileobj=io.BytesIO(archives["zlib"])) as bundle:
            regular = {member.name for member in bundle if member.isreg()}
        self.assertEqual((len(extracted), extracted, tree.name), (275, regular, "madler-zlib-a28e8d5"))

    def test_limits_refuse_the_real_tarball(self):
        for limits, reason in (({"entry_limit": 100}, "The commit's archive has more than 100 entries."),
                               ({"size_limit": 2 ** 20}, "The commit has more than 1 MiB of files.")):
            with self.assertRaises(verifier.SourceRejected) as raised:
                verifier.extract_source(archives["zlib"], self.destination, **limits)
            self.assertEqual(str(raised.exception), reason)
        self.assertFalse(self.destination.exists())

    def test_symlink_is_refused(self):
        with self.assertRaises(verifier.SourceRejected) as raised:
            verifier.extract_source(archives["expat"], self.destination)
        self.assertEqual(str(raised.exception),
                         "The commit contains a link, README.md, which FormalLabs does not extract.")
        self.assertFalse(self.destination.exists())


class SourceFlow(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "bin").mkdir()
        engine = self.root / "bin" / "formallabs-verify"
        engine.write_text(FAKE_ENGINE_SCRIPT)
        engine.chmod(0o755)
        self.files = {app.RECIPE: b"{}"}
        self.fetched = []
        patches = {"FORMA_ROOT": str(self.root), "FORMA_REPO_ID": 0, "LOCAL": False,
                   "snapshot": lambda run, path, limit: self.fetched.append(path) or self.files.get(path),
                   "commit_archive": lambda run: archives["zlib"], "FormaVerifier": self.fake_vir_verifier}
        for name, value in patches.items():
            self.enterContext(mock.patch.object(app, name, value))
        self.submitted_run = {"repo": "madler/zlib", "repo_id": 7, "sha": "a" * 40, "github_token": "ghs_secret"}

    def fake_vir_verifier(self, root, revision):
        return mock.Mock(verify=lambda run, files, emit: {"vir": files[app.VIR]})

    def verify(self, run_id=None, **behaviour):
        (self.root / "bin" / "behaviour.json").write_text(json.dumps(behaviour))
        return app.verify({**self.submitted_run, **({"run": run_id} if run_id else {})}, lambda message: None)

    def test_download_cap_refuses_the_real_tarball(self):
        app.commit_archive = lambda run: app.fetch(ZLIB_ARCHIVE_URL, timeout=60, max_bytes=app.SOURCE_ARCHIVE_LIMIT)
        with mock.patch.object(app, "SOURCE_ARCHIVE_LIMIT", 2 ** 20):
            self.assertEqual(self.verify()["summary"], "The commit's archive exceeds 1 MiB.")

    def test_flow_choice(self):
        self.assertEqual(self.verify(stdout=engine_output())["verdict"], "Proved")
        self.files = {app.VIR: b"[]"}
        self.assertEqual(self.verify(), {"vir": b"[]"})
        self.files = {}
        self.assertEqual(self.verify()["summary"], "No .formallabs/build.json or .formallabs/vir.json at this commit.")

    def test_pilot_gate_applies_to_both_flows(self):
        app.FORMA_REPO_ID = 8
        for files in ({app.RECIPE: b"{}"}, {app.VIR: b"[]"}):
            self.files = files
            self.assertEqual(self.verify()["summary"], "Forma is not enabled for this repository.")
        self.assertEqual(self.fetched, [])
        app.FORMA_REPO_ID = 7
        self.assertEqual(self.verify(stdout=engine_output()), {"vir": b"[]"})
        self.assertEqual(self.fetched, [app.RECIPE, app.VIR])

    def test_every_engine_status(self):
        sites = [{**UNPROVEN_SITE, "line": line, "solver_ms": 5} for line in range(1, 102)]
        cases = [
            ({"stdout": engine_output(counts=(3, 101, 0), unproven=sites)}, "Unproven",
             "3 proved, 101 unproven, 0 inconclusive. The first 100 unproven sites are listed."),
            ({"stdout": engine_output()}, "Proved", "12 proved, 0 unproven, 0 inconclusive."),
            ({"stdout": engine_output(counts=(2, 0, 1))}, "Inconclusive", "2 proved, 0 unproven, 1 inconclusive."),
            ({"stdout": engine_output(counts=(0, 0, 0))}, "Inconclusive", "0 proved, 0 unproven, 0 inconclusive."),
            ({"stdout": engine_output("deadline", (5, 0, 0))}, "Inconclusive",
             "5 proved, 0 unproven, 0 inconclusive. Forma stopped at its deadline."),
            ({"stdout": engine_output("deadline", (0, 1, 4), unproven=[UNPROVEN_SITE])}, "Unproven",
             "0 proved, 1 unproven, 4 inconclusive. Forma stopped at its deadline."),
            ({"stdout": engine_output("recipe_error", (0, 0, 0), message="Unknown key: flags.")}, None,
             "The build recipe was rejected: Unknown key: flags."),
            ({"stdout": engine_output("build_error", (0, 0, 0), message="src/a.c did not compile.")}, None,
             "The project did not build: src/a.c did not compile."),
            ({"stdout": engine_output("engine_error", (0, 0, 0), message="internal detail")}, None, verifier.ENGINE_ERROR),
            ({"stdout": engine_output(), "exit": 3}, None, verifier.ENGINE_ERROR),
            ({"stdout": "not json"}, None, verifier.ENGINE_ERROR),
            ({"stdout": json.dumps({"schema": 1, "status": "ok", "message": ""})}, None, verifier.ENGINE_ERROR),
            ({"stdout": engine_output(counts=(0, 1, 0), unproven=[{**UNPROVEN_SITE, "line": "42"}])}, None, verifier.ENGINE_ERROR),
            ({"stdout": engine_output(counts=(3, 0, 0), unproven=[UNPROVEN_SITE])}, None, verifier.ENGINE_ERROR),
            ({"stdout": engine_output().replace('"schema": 1', '"schema": true')}, None, verifier.ENGINE_ERROR),
        ]
        for behaviour, verdict, summary in cases:
            with self.subTest(summary=summary, behaviour=str(behaviour)[:80]):
                result = self.verify(**behaviour)
                self.assertEqual((result.get("verdict"), result["summary"]), (verdict, summary))
                self.assertEqual(result.get("input_error", False), verdict is None)
        unproven = self.verify(**cases[0][0])
        self.assertEqual((unproven["flagged"], unproven["obligations"], unproven["evidence"][0]),
                         (True, {"proved": 3, "unproven": 101, "unknown": 0}, {**UNPROVEN_SITE, "line": 1}))

    def investigate_unproven_run(self, **agent_behaviour):
        """Verify a dispatched run with one unproven site, then run its queued investigation; returns the post."""
        posted_requests = []
        self.enterContext(mock.patch.object(app, "request",
                                            lambda *arguments, **options: posted_requests.append(arguments)))
        result = self.verify(stdout=engine_output(counts=(3, 1, 0), unproven=[{**UNPROVEN_SITE, "solver_ms": 5}]),
                             run_id="c" * 24)
        queued_investigation = app.INVESTIGATION_QUEUE.get_nowait()
        self.assertEqual((result["report"], queued_investigation["unproven"]), ("investigating", [UNPROVEN_SITE]))
        self.assertTrue((queued_investigation["source_tree"] / "zlib.h").is_file())  # the tree outlives the verdict
        (self.root / "bin" / "behaviour.json").write_text(json.dumps(agent_behaviour))
        app.run_investigation(queued_investigation)
        self.assertFalse(queued_investigation["work_directory"].exists())
        url, body, headers = posted_requests[0]
        self.assertEqual((url, body["run"], headers), (f"{app.BASE}/internal/report", "c" * 24,
                                                         {"Authorization": f"Bearer {app.WORKER_KEY}"}))
        return body

    def test_without_an_agent_the_report_is_the_labelled_unproven_list(self):
        body = self.investigate_unproven_run()
        self.assertEqual((body["status"], body["report"].splitlines()[-1]),
                         ("ready", "- inflate.c:42 in inflate: out-of-bounds write. the write can leave its buffer"))
        self.assertTrue(body["report"].startswith("No investigation agent is installed on this worker."))
        self.assertIsNone(body["details"])

    def test_agent_gets_the_job_and_no_secrets(self):
        agent_command = self.root / "bin" / "formallabs-investigate"
        agent_command.write_text(FAKE_ENGINE_SCRIPT)
        agent_command.chmod(0o755)
        self.enterContext(mock.patch.dict(os.environ, {"ANTHROPIC_BASE_URL": "http://127.0.0.1:9", "ANTHROPIC_API_KEY": "placeholder"}))
        self.enterContext(mock.patch.object(app, "WORKER_KEY", "worker_secret"))
        body = self.investigate_unproven_run(stdout=json.dumps({"status": "failed", "report": "Not reproduced.", "findings": [], "investigation": []}))
        self.assertEqual((body["status"], body["report"], body["details"]), ("failed", "Not reproduced.", {"findings": [], "investigation": []}))
        recorded_call = json.loads((self.root / "bin" / "call.json").read_text())
        job = recorded_call["job"]
        self.assertEqual((recorded_call["argv"][0], recorded_call["argv"][2]), ("--job", "--deadline"))
        self.assertTrue(0 < job["deadline_s"] == int(recorded_call["argv"][3]) <= app.INVESTIGATION_BUDGET_SECONDS)
        self.assertEqual({**job, "deadline_s": None, "source_dir": None},
                         {"repo": "madler/zlib", "sha": "a" * 40, "recipe": {}, "source_dir": None,
                          "unproven": [UNPROVEN_SITE], "deadline_s": None})
        self.assertEqual(sorted(recorded_call["environment"]),
                         ["ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "HOME", "LANG", "PATH", "TMPDIR"])
        self.assertNotIn("secret", json.dumps(recorded_call["environment"]))

    def test_report_is_posted_without_a_structured_copy_that_fails_its_check(self):
        agent_command = self.root / "bin" / "formallabs-investigate"
        agent_command.write_text(FAKE_ENGINE_SCRIPT)
        agent_command.chmod(0o755)
        body = self.investigate_unproven_run(stdout=json.dumps({"status": "ready", "report": "Text.", "findings": [{"line": "9"}], "investigation": []}))
        self.assertEqual((body["status"], body["report"], body["details"]), ("ready", "Text.", None))

    def test_engine_call_is_scrubbed_and_cleaned_up(self):
        with mock.patch.object(app, "ENGINE_DEADLINE_SECONDS", 1), mock.patch.object(verifier, "COMMAND_GRACE_SECONDS", 1):
            self.assertEqual(self.verify(stdout=engine_output(), sleep=10)["summary"], verifier.ENGINE_ERROR)
        recorded_call = json.loads((self.root / "bin" / "call.json").read_text())
        tree = Path(recorded_call["argv"][1])
        self.assertEqual(recorded_call["argv"], ["--source", str(tree), "--recipe", str(tree / app.RECIPE), "--deadline", "1"])
        self.assertEqual(sorted(recorded_call["environment"]), ["HOME", "LANG", "PATH", "TMPDIR"])
        self.assertEqual(recorded_call["environment"]["TMPDIR"], recorded_call["cwd"])
        self.assertNotIn("ghs_secret", json.dumps(recorded_call["environment"]))
        self.assertFalse(Path(recorded_call["cwd"]).parent.exists())
        # The engine's child was killed with its group: gone, or a zombie awaiting its reaper.
        child_status = Path(f"/proc/{recorded_call['child']}/stat")
        self.assertTrue(not child_status.exists() or child_status.read_text().split(") ")[1][0] == "Z")


class Dashboard(unittest.TestCase):
    def test_flagged_run_without_a_recipient_is_recorded(self):
        flagged_result = {"engine": "Forma SMT", "flagged": True, "verdict": "Flagged", "summary": "1 flagged."}
        patches = {"DB": str(Path(self.enterContext(tempfile.TemporaryDirectory())) / "runs.sqlite"),
                   "WORKER_URL": "", "verify": lambda run, emit: flagged_result}
        for name, value in patches.items():
            self.enterContext(mock.patch.object(app, name, value))
        self.enterContext(mock.patch.object(app.github, "commit_email", lambda repo, sha, token: None))
        self.enterContext(mock.patch.dict(os.environ, {"RESEND_API_KEY": "", "RESEND_TO": ""}))
        app.init()
        with app.db() as conn:
            conn.execute("INSERT INTO runs(id,repo,ref,sha,job,attempt,status) VALUES (?,?,?,?,1,1,'running')",
                         ("a" * 24, app.REPO, "refs/heads/main", "b" * 40))
            run = conn.execute("SELECT * FROM runs").fetchone()
        app.process(run)
        with app.db() as conn:
            self.assertEqual(tuple(conn.execute("SELECT status, notification FROM runs").fetchone()),
                             ("completed", "Disabled"))


if __name__ == "__main__":
    unittest.main()
