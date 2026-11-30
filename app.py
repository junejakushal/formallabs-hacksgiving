"""FormalLabs: the dashboard (Fly Machine) and the worker (Fly Sprite), in one file.

- Dashboard (default): takes runs from GitHub Actions, dispatches each to the worker with a
  per-repository App token, and stores and serves the verdicts, events and reports. `/internal/report`
  takes a report, with the agent's checked structured copy for the run page, only for a run awaiting one,
  and reports not back in 45 minutes are marked timed out.
- Worker (`FORMALLABS_WORKER_ONLY=1`): `/internal/verify` runs forma's private engine on the
  pushed commit's source when it has `.formallabs/build.json`, proves `.formallabs/vir.json` when
  it has only that, and skips it otherwise. A source run with unproven sites is queued for the
  private agent and run one at a time, and its report is posted to the dashboard. A Sprite hold is
  taken before the verdict is sent and kept until the last queued investigation has posted its report.

NOTE. The private commands live under `FORMALLABS_FORMA_ROOT/bin`; verifier.py runs them.
NOTE. `FORMALLABS_LOCAL_FIXTURE=1` reads the commit from the worker's working directory.
NOTE. On the worker, `FORMALLABS_URL` is the dashboard's URL, where reports are posted.
"""
import base64
import hashlib
import hmac
import json
import math
import mimetypes
import os
import queue
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode
from urllib.request import Request, urlopen

from http.cookies import SimpleCookie
from urllib.error import HTTPError
from urllib.parse import urlsplit

import github_access as github
import verifier
from verifier import FormaVerifier

REPO = os.getenv("FORMALLABS_REPO", "demo/formallabs-hacksgiving").lower()
DB = os.getenv("FORMALLABS_DB", "runs.sqlite")
BASE = os.getenv("FORMALLABS_URL", "http://localhost:8080").rstrip("/")
ADMIN = os.getenv("FORMALLABS_ADMIN_PASSWORD", "")
LEGACY_REPO_ID = int(os.getenv("FORMALLABS_LEGACY_REPO_ID", "0"))
WORKER_ONLY = os.getenv("FORMALLABS_WORKER_ONLY") == "1"
WORKER_URL = os.getenv("FORMALLABS_WORKER_URL", "").rstrip("/")
WORKER_KEY = os.getenv("FORMALLABS_WORKER_KEY", "")
LOCAL = os.getenv("FORMALLABS_LOCAL_FIXTURE") == "1"
WAKE = threading.Event()
CSRF = secrets.token_urlsafe(32)
FORMA_ROOT = os.getenv("FORMALLABS_FORMA_ROOT")
FORMA_REVISION = os.getenv("FORMALLABS_FORMA_REVISION", "")
FORMA_REPO_ID = int(os.getenv("FORMALLABS_FORMA_REPO_ID", "0"))
ALERT_REPO_ID = int(os.getenv("FORMALLABS_ALERT_REPO_ID", "0"))
VIR = ".formallabs/vir.json"
VIR_LIMIT = 256 * 1024
RECIPE = ".formallabs/build.json"
RECIPE_LIMIT = 64 * 1024
SOURCE_ARCHIVE_LIMIT = 64 * 1024 ** 2
ENGINE_DEADLINE_SECONDS = 25  # with the engine's grace, the call ends well inside the dashboard's 50 s wait
RUN_ID_PATTERN = re.compile(r"[a-f0-9]{24}")
REPORT_LIMIT = 64 * 1024  # UTF-8 bytes of one report
REPORT_DETAILS_LIMIT = 256 * 1024  # the report's structured copy as JSON with non-ASCII escaped, as it is sent
REPORT_BODY_LIMIT = REPORT_LIMIT + REPORT_DETAILS_LIMIT + 1024  # the /internal/report body: both, the run id and the status
REPORT_WAIT_SECONDS = 45 * 60  # a report not back this long after the verdict is marked timed out
INVESTIGATION_BUDGET_SECONDS = 40 * 60  # from the verdict, so the report is posted before the dashboard stops waiting
INVESTIGATION_QUEUE = queue.Queue(maxsize=4)  # waiting investigations; a run beyond them is skipped
SPRITE_API_SOCKET = Path("/.sprite/api.sock")
HOLD_REFRESH_SECONDS = 60
FRONTEND_DIST = Path(__file__).resolve().parent / "frontend" / "dist"
SESSION_REPOSITORIES_SECONDS = 90  # a session's visible repositories are reused this long before GitHub is asked again
SESSION_REPOSITORIES = {}  # session digest: (time.monotonic() deadline, {repository id: full name})
SESSION_REPOSITORIES_LOCK = threading.Lock()
SESSION_LOOKUP_LOCK = threading.Lock()  # one GitHub lookup at a time, so two requests never spend one refresh token
# The structured copy of the agent's output that the run page lays out: the keys formallabs-investigate documents.
# A type is a JSON scalar, a tuple lists alternatives, a list holds items of one shape, a dict is an object.
NULL = type(None)
NUMBER, OPTIONAL_TEXT = (int, float), (str, NULL)
FINDING_SHAPE = {"harness": str, "file": str, "line": int, "function": str, "kind": str, "detail": str, "verdict": str,
                 "poc_hex": OPTIONAL_TEXT, "sanitizer": OPTIONAL_TEXT, "patch": OPTIONAL_TEXT, "patch_checked": bool,
                 "patch_checks": dict.fromkeys(("scope", "builds", "poc", "engine"), str), "claim": OPTIONAL_TEXT,
                 "session": str, "submits": int, "usd": NUMBER, "wall_s": NUMBER}
ENTRY_SHAPE = {"cause": str, "confidence": NUMBER, "obligation": str, "code": str, "path": str, "cause_detail": str,
               "lines": [str]}
INVESTIGATION_SHAPE = {"group": int, "harness": str, "file": str, "function": str, "kind": str, "lines": [int],
                       "entry": (ENTRY_SHAPE, NULL), "status": str}
NOT_INVESTIGATED_SHAPE = {"harness": OPTIONAL_TEXT, "file": OPTIONAL_TEXT, "line": (int, NULL), "kind": OPTIONAL_TEXT,
                          "reason": str}
REPORT_DETAILS_SHAPE = {"findings": [FINDING_SHAPE], "investigation": [INVESTIGATION_SHAPE],
                        "not_investigated": [NOT_INVESTIGATED_SHAPE], "usd": NUMBER, "wall_s": NUMBER}


@contextmanager
def db():
    with closing(sqlite3.connect(DB, timeout=10)) as conn, conn:
        conn.row_factory = sqlite3.Row
        yield conn


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def event(conn, run, message):
    conn.execute("INSERT INTO events(run, time, message) VALUES (?, ?, ?)", (run, now(), message))


def init():
    with db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS keys (
            id INTEGER PRIMARY KEY, digest TEXT UNIQUE, repo TEXT, label TEXT, revoked INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS runs (
            id TEXT PRIMARY KEY, repo TEXT, ref TEXT, sha TEXT, job INTEGER, attempt INTEGER,
            status TEXT, created TEXT, started TEXT, finished TEXT, result TEXT,
            notification TEXT DEFAULT 'Pending evaluation', UNIQUE(repo,job,attempt));
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY, run TEXT, time TEXT, message TEXT);
        """)
        columns = {column[1] for column in conn.execute("PRAGMA table_info(runs)")}
        for column, column_type in (("repo_id", "INTEGER"), ("report", "TEXT"), ("report_status", "TEXT"),
                                     ("report_details", "TEXT")):
            if column not in columns:
                conn.execute(f"ALTER TABLE runs ADD COLUMN {column} {column_type}")
        conn.executescript("""
        CREATE UNIQUE INDEX IF NOT EXISTS runs_repo_identity ON runs(repo_id,job,attempt);
        CREATE TABLE IF NOT EXISTS github_sessions (
            id TEXT PRIMARY KEY, credential BLOB, expires INTEGER);
        CREATE TABLE IF NOT EXISTS ci_polls (
            digest TEXT PRIMARY KEY, run TEXT, expires INTEGER);
        CREATE TABLE IF NOT EXISTS repo_contacts (
            repo_id INTEGER PRIMARY KEY, email TEXT, updated TEXT);
        """)
        if LEGACY_REPO_ID:
            conn.execute("UPDATE runs SET repo_id=? WHERE repo=? AND repo_id IS NULL", (LEGACY_REPO_ID, REPO))
        for row in conn.execute("SELECT id FROM runs WHERE status='running'").fetchall():
            event(conn, row["id"], "Interrupted worker, retrying")
        conn.execute("UPDATE runs SET status='queued', started=NULL WHERE status='running'")


def fetch(url, data=None, headers=None, timeout=12, max_bytes=128 * 1024, unredirected_headers=None):
    payload = json.dumps(data).encode() if data is not None else None
    req = Request(url, data=payload, headers={"Content-Type": "application/json", **(headers or {})})
    for header_name, header_value in (unredirected_headers or {}).items():
        req.add_unredirected_header(header_name, header_value)  # sent to this URL only, never on to a redirect's target
    with urlopen(req, timeout=timeout) as response:
        body = response.read(max_bytes + 1)
    if len(body) > max_bytes:
        raise ValueError("API response exceeds limit")
    return body


def request(url, data=None, headers=None, timeout=12, max_bytes=128 * 1024):
    return json.loads(fetch(url, data, headers, timeout, max_bytes))


def snapshot(run, path, limit):
    if token := run.get("github_token"):
        root = f"{github.API}/repos/{run['repo']}"
        headers = {"Authorization": f"Bearer {token}", "User-Agent": "FormalLabs/1.0"}
        request(f"{root}/git/commits/{run['sha']}", headers=headers)
        try:
            body = request(f"{root}/contents/{path}?" + urlencode({"ref": run["sha"]}), headers=headers, max_bytes=2 * limit + 8192)
        except HTTPError as error:
            if error.code == 404:
                return None
            raise
        if body.get("type") != "file" or body.get("encoding") != "base64" or body["size"] > limit:
            raise ValueError("Unsupported fixture")
        return base64.b64decode(body["content"])
    if LOCAL:
        return Path(path).read_bytes() if Path(path).exists() else None
    raise ValueError("Repository credentials are required")


def resolve_recipient(run, token=None):
    if email := github.commit_email(run["repo"], run["sha"], token):
        return email
    if run.get("repo_id"):
        with db() as conn:
            row = conn.execute("SELECT email FROM repo_contacts WHERE repo_id=?", (run["repo_id"],)).fetchone()
            if row and row["email"]:
                return row["email"]
    return os.getenv("RESEND_TO", "")


def notify(run, recipient=None):
    key = os.getenv("RESEND_API_KEY")
    sender = os.getenv("RESEND_FROM") or "FormalLabs <alerts@formallabsai.xyz>"
    if "formallabsai.xyz" not in sender:
        sender = "FormalLabs <alerts@formallabsai.xyz>"
    target = recipient or resolve_recipient(run)
    if not all((key, sender, target)):
        return "Disabled"
    try:
        request("https://api.resend.com/emails",
                {"from": sender, "to": [target], "subject": "FormalLabs run needs attention",
                 "text": f"Run {run['id']} for {run['repo']} needs attention.\n{BASE}/runs/{run['id']}"},
                {"Authorization": f"Bearer {key}", "Idempotency-Key": f"formallabs/{run['id']}",
                 "User-Agent": "FormalLabs/1.0"})
        return f"Accepted by Resend ({target})"
    except Exception:
        return "Delivery failed"


def call_tasks_api(http_method, task_name, request_body=None):
    """One Tasks API call on the Sprite's own socket. A failure goes to the service log, and the caller goes on."""
    arguments = ["curl", "-fsS", "--max-time", "5", "--unix-socket", str(SPRITE_API_SOCKET), "-X", http_method,
                 "-o", os.devnull, f"http://sprite/v1/tasks/{task_name}"]
    if request_body is not None:
        arguments += ["-H", "Content-Type: application/json", "-d", json.dumps(request_body)]
    try:
        subprocess.run(arguments, stdin=subprocess.DEVNULL, check=False)
    except OSError as error:  # curl could not start: a failed call like any other
        print(f"Tasks API call failed: {error}", file=sys.stderr)


class SpriteHold:
    """A Tasks API task that keeps the Sprite awake while it has holders: PUT at the first acquire and every
    HOLD_REFRESH_SECONDS, DELETEd at the last release. Off a Sprite, only the holders are counted."""

    def __init__(self, task_name):
        self.task_name = task_name
        self.holders = 0
        self.lock = threading.Lock()  # one transition at a time, so a DELETE never lands after a newer PUT
        self.release_requested = threading.Event()  # ends the renewal thread
        self.renewal_thread = None  # set while the task exists

    def renew_task(self):
        while not self.release_requested.wait(HOLD_REFRESH_SECONDS):
            call_tasks_api("PUT", self.task_name, {"expire": "5m"})  # PUT creates the task or renews its expiry

    def acquire(self):
        with self.lock:
            self.holders += 1
            if self.holders == 1 and SPRITE_API_SOCKET.exists():  # the first holder on a Sprite creates the task
                call_tasks_api("PUT", self.task_name, {"expire": "5m"})  # done before acquire returns
                self.release_requested.clear()
                self.renewal_thread = threading.Thread(target=self.renew_task, daemon=True)
                self.renewal_thread.start()

    def release(self):
        with self.lock:
            self.holders -= 1
            if self.holders == 0 and self.renewal_thread:  # the last holder stops the renewals and deletes the task
                self.release_requested.set()
                self.renewal_thread.join()
                self.renewal_thread = None
                call_tasks_api("DELETE", self.task_name)


@contextmanager
def held(task_name):
    """Keep the Sprite awake for the block, with a hold of the block's own on the task."""
    hold = SpriteHold(task_name)
    hold.acquire()
    try:
        yield
    finally:
        hold.release()


INVESTIGATION_HOLD = SpriteHold("formallabs-investigation")  # one holder per queued or running investigation


def commit_archive(run):
    """The commit's source as a gzipped tarball, at the exact SHA."""
    if token := run.get("github_token"):
        # GitHub redirects to codeload.github.com; as with curl, the token goes to GitHub's API only.
        return fetch(f"{github.API}/repos/{run['repo']}/tarball/{run['sha']}", timeout=15,
                     headers={"User-Agent": "FormalLabs/1.0"}, unredirected_headers={"Authorization": f"Bearer {token}"},
                     max_bytes=SOURCE_ARCHIVE_LIMIT)
    archive = subprocess.run(["git", "archive", "--format=tar.gz", "--prefix=source/", run["sha"]],
                             capture_output=True, check=True, timeout=15).stdout
    if len(archive) > SOURCE_ARCHIVE_LIMIT:
        raise ValueError("Archive exceeds limit")
    return archive


def engine_environment(work_directory):
    """The private commands' environment: an allowlist with no token and no worker key."""
    scratch_directory = str(work_directory / "tmp")
    return {"PATH": os.environ.get("PATH", os.defpath), "LANG": "C.UTF-8",
            "HOME": scratch_directory, "TMPDIR": scratch_directory}


def verify_source(run, emit, recipe_bytes):
    """Prove the commit's tree with forma's private engine, which reads the tree's recipe; the probed `recipe_bytes` go only to the agent's job."""
    work_directory = Path(tempfile.mkdtemp(prefix="formallabs-"))  # holds archive/ (the tree) and tmp/ (scratch)
    (work_directory / "tmp").mkdir()
    investigation_queued = False
    try:
        emit("Downloading the commit's source")
        try:
            archive = commit_archive(run)
        except ValueError:
            raise verifier.SourceRejected(f"The commit's archive exceeds {SOURCE_ARCHIVE_LIMIT >> 20} MiB.") from None
        source_tree = verifier.extract_source(archive, work_directory / "archive")
        emit("Proving the commit's sources with Forma SMT")
        engine_output = verifier.run_private(Path(FORMA_ROOT, "bin", "formallabs-verify"),
                                             ["--source", str(source_tree), "--recipe", str(source_tree / RECIPE)],
                                             ENGINE_DEADLINE_SECONDS, engine_environment(work_directory),
                                             work_directory / "tmp")
        result = verifier.source_result(engine_output, FORMA_REVISION)
        if result.get("flagged") and "run" in run:  # a dispatched run with unproven sites gets a report
            result["report"] = queue_investigation(run, recipe_bytes, source_tree,
                                                   verifier.unproven_sites(engine_output), work_directory)
            investigation_queued = result["report"] == "investigating"  # the queued item now owns the work directory
            emit("Investigation queued" if investigation_queued
                 else "Investigation skipped: the worker's queue is full")
        return result
    except verifier.SourceRejected as error:
        return verifier.error_result(str(error), FORMA_REVISION)
    except verifier.PrivateCommandFailed as error:
        print(f"Forma engine failed for {run['repo']}@{run['sha']}: {error}", file=sys.stderr)
        return verifier.error_result(verifier.ENGINE_ERROR, FORMA_REVISION)
    finally:
        if not investigation_queued:
            shutil.rmtree(work_directory)


def queue_investigation(run, recipe_bytes, source_tree, unproven_sites, work_directory):
    """Queue the agent's investigation of a run's unproven sites; "investigating", or "skipped" when full. A queued
    investigation holds INVESTIGATION_HOLD from before the verdict is sent until run_investigation releases it."""
    investigation = {"run": run["run"], "repo": run["repo"], "sha": run["sha"], "recipe": recipe_bytes,
                     "source_tree": source_tree, "unproven": unproven_sites, "work_directory": work_directory,
                     "queued_at": time.monotonic()}
    INVESTIGATION_HOLD.acquire()  # before the item can be taken, so its release never comes first
    try:
        INVESTIGATION_QUEUE.put_nowait(investigation)
    except queue.Full:
        INVESTIGATION_HOLD.release()  # a skipped run holds nothing
        return "skipped"
    return "investigating"


def agent_environment(work_directory):
    """The agent's environment: the engine's allowlist, the real HOME (Claude Code's login) and the model endpoint."""
    environment = {**engine_environment(work_directory), "HOME": os.environ.get("HOME", "")}
    for variable_name in ("ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY"):  # passed only when the service sets them
        if variable_name in os.environ:
            environment[variable_name] = os.environ[variable_name]
    return environment


def unproven_report(unproven_sites):
    """The report when the runtime has no agent: the engine's unproven list, labelled as such."""
    report_lines = ["No investigation agent is installed on this worker. This report is the engine's list of "
                    "unproven obligations, not an investigation. An unproven obligation is not a confirmed bug.", ""]
    report_lines += [f"- {site['file']}:{site['line']} in {site['function']}: {site['kind']}. {site['detail']}"
                     for site in unproven_sites]
    return "\n".join(report_lines)


def checked(value, shape):
    """`value` with only the keys `shape` documents; ValueError when a value has another type."""
    if isinstance(shape, tuple):  # the first alternative that fits
        for alternative in shape:
            try:
                return checked(value, alternative)
            except ValueError:
                continue
    elif isinstance(shape, type):  # the exact type, so a bool is not taken for a number
        if type(value) is shape and (shape is not float or math.isfinite(value)):
            return value
    elif isinstance(shape, list) and type(value) is list:
        return [checked(item, shape[0]) for item in value]
    elif isinstance(shape, dict) and type(value) is dict:  # undocumented keys are dropped
        return {key: checked(value[key], key_shape) for key, key_shape in shape.items() if key in value}
    raise ValueError(f"a {type(value).__name__} where the report's structured copy has another type")


def report_details(agent_output):
    """The structured copy of the agent's output, checked against REPORT_DETAILS_SHAPE and REPORT_DETAILS_LIMIT."""
    details = checked(agent_output, REPORT_DETAILS_SHAPE)
    if not {"findings", "investigation"} <= details.keys() or len(json.dumps(details)) > REPORT_DETAILS_LIMIT:
        raise ValueError(f"the report's structured copy lacks its findings or investigation, or is over {REPORT_DETAILS_LIMIT >> 10} KiB")
    return details


def investigate(investigation):
    """Run the private agent on one queued run; returns (status, report, the report's structured copy or None)."""
    agent_command = Path(FORMA_ROOT, "bin", "formallabs-investigate")
    if not agent_command.exists():
        return "ready", unproven_report(investigation["unproven"]), None
    # The time left of the budget, which started at the verdict, when the investigation was queued.
    remaining_seconds = int(INVESTIGATION_BUDGET_SECONDS - (time.monotonic() - investigation["queued_at"]))
    if remaining_seconds <= 0:
        return "failed", "The investigation waited too long in the worker's queue to start.", None
    try:
        job_file = investigation["work_directory"] / "job.json"
        job_file.write_text(json.dumps({
            "repo": investigation["repo"], "sha": investigation["sha"], "recipe": json.loads(investigation["recipe"]),
            "source_dir": str(investigation["source_tree"]), "unproven": investigation["unproven"],
            "deadline_s": remaining_seconds}))
        agent_output = verifier.run_private(agent_command, ["--job", str(job_file)], remaining_seconds,
                                            agent_environment(investigation["work_directory"]),
                                            investigation["work_directory"] / "tmp")
        if agent_output.get("status") not in ("ready", "failed") or not isinstance(agent_output.get("report"), str):
            raise verifier.PrivateCommandFailed(f"{agent_command.name} wrote no status and report")
    except (verifier.PrivateCommandFailed, OSError, ValueError) as error:
        print(f"Investigation failed for {investigation['repo']}@{investigation['sha']}: {error}", file=sys.stderr)
        return "failed", "The investigation could not finish.", None
    try:  # without the structured copy, the run page shows the markdown report
        details = report_details(agent_output)
    except ValueError as error:
        print(f"Structured report not posted for {investigation['repo']}@{investigation['sha']}: {error}", file=sys.stderr)
        details = None
    return agent_output["status"], agent_output["report"], details


def post_report(run_id, status, report, details=None):
    """Post a report and its structured copy to the dashboard, the report cut to fit REPORT_LIMIT as sent: JSON with
    non-ASCII escaped."""
    if len(json.dumps(report)) > REPORT_LIMIT:  # the escaped form is never shorter than the UTF-8 one
        cut_notice = "\n\n(Report cut to fit 64 KiB.)"
        escaped_budget, escaped_size = REPORT_LIMIT - len(json.dumps(cut_notice)), 0
        for index, character in enumerate(report):
            escaped_size += len(json.dumps(character)) - 2  # the character's escaped length, without the quotes
            if escaped_size > escaped_budget:
                report = report[:index] + cut_notice
                break
    request(f"{BASE}/internal/report", {"run": run_id, "status": status, "report": report, "details": details},
            {"Authorization": f"Bearer {WORKER_KEY}"}, timeout=20)


def run_investigation(investigation):
    """Investigate one queued run, remove its tree, and post its report; then release the hold it took when queued."""
    try:
        try:
            status, report, details = investigate(investigation)
        finally:
            shutil.rmtree(investigation["work_directory"])
        post_report(investigation["run"], status, report, details)  # before the release, so the Sprite is awake for it
    except Exception:  # keep serving the queue; the dashboard marks this run's report timed out
        traceback.print_exc()
    finally:
        INVESTIGATION_HOLD.release()  # the last holder's release deletes the task


def investigator():
    while True:
        run_investigation(INVESTIGATION_QUEUE.get())


def verify(run, emit):
    if not FORMA_ROOT or (FORMA_REPO_ID and not LOCAL and run.get("repo_id") != FORMA_REPO_ID):
        return {"engine": "Forma SMT", "skipped": True, "flagged": False,
                "summary": "Forma is not enabled for this repository."}
    if not run.get("github_token") and not LOCAL:
        return verifier.error_result("The worker has no access to this repository.", FORMA_REVISION)
    try:
        recipe = snapshot(run, RECIPE, RECIPE_LIMIT)
    except ValueError:  # not a regular file, or over the limit
        return verifier.error_result(f"The build recipe {RECIPE} is not a file of at most {RECIPE_LIMIT >> 10} KiB.", FORMA_REVISION)
    if recipe is not None:
        return verify_source(run, emit, recipe)
    try:
        artifact = snapshot(run, VIR, VIR_LIMIT)
    except ValueError:
        artifact = b""
    if artifact is None:
        emit("No build recipe or VIR artifact at this commit")
        return {"engine": "Forma SMT", "skipped": True, "flagged": False,
                "summary": f"No {RECIPE} or {VIR} at this commit."}
    if not artifact or len(artifact) > VIR_LIMIT:
        return {"engine": "Forma SMT", "revision": FORMA_REVISION, "flagged": False,
                "input_error": True, "summary": "The VIR artifact is malformed or exceeds 256 KiB."}
    return FormaVerifier(FORMA_ROOT, FORMA_REVISION).verify(run, {VIR: artifact}, emit)


def process(run):
    def emit(message):
        with db() as conn:
            event(conn, run["id"], message)

    status = "completed"
    gh_token = None
    report_status = None
    try:
        if WORKER_URL:
            emit("Dispatching verification to Fly Sprite")
            payload = {"run": run["id"], "repo": run["repo"], "repo_id": run["repo_id"], "sha": run["sha"]}
            if run["repo_id"] and github.ENABLED:
                installation = github.installation(run["repo"], run["repo_id"])
                gh_token = github.mint(installation, run["repo_id"])
                payload["github_token"] = gh_token
            response = request(f"{WORKER_URL}/internal/verify", payload,
                               {"Authorization": f"Bearer {WORKER_KEY}"}, timeout=50)
            for message in response["events"]:
                emit(message)
            result = response["result"]
            report_status = response.get("report") if response.get("report") in ("investigating", "skipped") else None
        else:
            result = verify(dict(run), emit)
        if result.get("input_error"):
            status = "errored"
            emit(result["summary"])
        elif result.get("verdict"):
            status = "inconclusive" if result["verdict"] == "Inconclusive" else "completed"
            emit(f"Forma SMT: {result['verdict']}")
        elif result.get("skipped"):
            status = "skipped"
    except Exception:
        status = "errored"
        result = {"engine": "Forma SMT", "summary": "Could not retrieve or verify this commit."}
        emit(result["summary"])
    should_notify = result.get("verdict") == "Flagged" and (not ALERT_REPO_ID or run["repo_id"] == ALERT_REPO_ID or run["repo_id"] is not None)
    recipient = resolve_recipient(dict(run), gh_token) if should_notify else ""
    notification = notify(dict(run), recipient) if should_notify else "Not needed"
    with db() as conn:
        # A report can arrive before this update (see receive_report); never overwrite the status it set.
        conn.execute("UPDATE runs SET status=?, finished=?, result=?, notification=?, "
                     "report_status=COALESCE(report_status, ?) WHERE id=?",
                     (status, now(), json.dumps(result), notification, report_status, run["id"]))
        event(conn, run["id"], f"Notification: {notification}")


def expire_reports(conn):
    """Mark reports not back within REPORT_WAIT_SECONDS of the verdict timed out."""
    cutoff = datetime.fromtimestamp(time.time() - REPORT_WAIT_SECONDS, timezone.utc).isoformat(timespec="seconds")
    conn.execute("UPDATE runs SET report_status='timed out' WHERE report_status='investigating' AND finished < ?", (cutoff,))


def worker():
    while True:
        WAKE.clear()
        with db() as conn:
            expire_reports(conn)
            run = conn.execute("SELECT * FROM runs WHERE status='queued' ORDER BY rowid LIMIT 1").fetchone()
            if run:
                conn.execute("UPDATE runs SET status='running', started=? WHERE id=?", (now(), run["id"]))
                event(conn, run["id"], "Worker started")
        if not run:
            WAKE.wait(2)
            continue
        with held("formallabs"):
            process(run)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def table(headers, rows):
    head = "".join(f"<th>{escape(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


class Handler(BaseHTTPRequestHandler):
    def log_request(self, code="-", size="-"):
        self.log_message("%s %s %s", self.command, urlsplit(self.path).path, code)

    def reply(self, status, body, kind="application/json", headers=None):
        payload = (json.dumps(body) if kind == "application/json" else body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(payload)

    def dashboard(self, title, body, refresh=False):
        meta = '<meta http-equiv="refresh" content="3">' if refresh else ""
        if getattr(self, "github_signed_in", False):
            navigation = '<form method="post" action="/github/logout"><button>Sign out</button></form>'
        elif github.ENABLED:
            navigation = '<a href="/github/login">Sign in with GitHub</a>'
        else:
            navigation = '<a href="/keys">API Keys</a>'
        self.reply(200, f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">{meta}
<title>{title} · FormalLabs</title><style>
*{{box-sizing:border-box}}body{{background:#0b1714;color:#e4f1ea;font:16px system-ui;margin:0}}
header{{padding:22px max(5vw,20px);border-bottom:1px solid #294039;display:flex;gap:26px;align-items:center}}
strong,a{{color:#77ebad}}main{{max-width:1120px;margin:52px auto;padding:0 24px}}
h1{{font-size:clamp(32px,6vw,48px);margin:0 0 12px}}p,th{{color:#afc4bb}}
table{{width:100%;border-collapse:collapse;background:#13241e}}th,td{{padding:16px;text-align:left;border-bottom:1px solid #294039}}
section{{overflow:auto;margin:24px 0}}pre{{white-space:pre-wrap;background:#13241e;padding:20px}}
button,input{{font:inherit;padding:9px;margin:4px;border-radius:6px}}button{{background:#77ebad;color:#0b1714;border:0}}
</style><header><strong>FORMALLABS</strong><a href="/">Runs</a>{'<a href="/setup">Setup</a>' if github.ENABLED else ''}{navigation}</header>
<main><h1>{title}</h1>{body}</main></html>""", "text/html")

    def check_admin(self):
        encoded = base64.b64encode(f"admin:{ADMIN}".encode()).decode()
        supplied = self.headers.get("Authorization", "").encode()
        return hmac.compare_digest(supplied, f"Basic {encoded}".encode())

    def admin(self):
        if self.check_admin():
            return True
        self.reply(401, {"error": "Admin sign-in required"}, headers={"WWW-Authenticate": 'Basic realm="FormalLabs"'})
        return False

    def serve_spa(self, asset_path=None):
        target = FRONTEND_DIST / (asset_path.lstrip("/") if asset_path else "index.html")
        if not target.exists() or not target.is_file():
            target = FRONTEND_DIST / "index.html"
        if not target.exists():
            return False
        mime, _ = mimetypes.guess_type(str(target))
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", (mime or "application/octet-stream") + ("; charset=utf-8" if (mime or "").startswith("text/") else ""))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)
        return True

    def serialize_run(self, row, repo_name=None, include_report=False):
        res = json.loads(row["result"] or "null")
        return {
            # The report and its structured copy go to the run page only, not to the runs list.
            **{column: value for column, value in dict(row).items() if column not in ("report", "report_details")},
            **({"report": row["report"], "report_details": json.loads(row["report_details"] or "null")}
               if include_report else {}),
            "repo": repo_name or row["repo"],
            "result": res,
            "duration": duration(row),
            "engine": (res or {}).get("engine", "Pending")
        }

    def github_session_repos(self):
        if not github.ENABLED:
            return None
        sid = digest(self.cookie("__Host-fl-session"))
        with db() as conn:
            session = conn.execute("SELECT credential FROM github_sessions WHERE id=? AND expires>?",
                                   (sid, int(time.time()))).fetchone()
        if not session:  # checked on every request, so a signed-out or expired session never reaches the cache
            return None
        with SESSION_REPOSITORIES_LOCK:
            deadline, repos = SESSION_REPOSITORIES.get(sid, (0, None))
        if deadline > time.monotonic():
            return repos
        with SESSION_LOOKUP_LOCK:
            return self.looked_up_repositories(sid)

    def looked_up_repositories(self, sid):
        """The session's repositories from GitHub, unless the lookup just before this one kept them; the session is read
        again, since that lookup may have refreshed its token."""
        with db() as conn:
            session = conn.execute("SELECT credential FROM github_sessions WHERE id=?", (sid,)).fetchone()
        with SESSION_REPOSITORIES_LOCK:
            deadline, repos = SESSION_REPOSITORIES.get(sid, (0, None))
        if not session or deadline > time.monotonic():
            return repos if session else None
        try:
            credential = json.loads(github.cipher().decrypt(session["credential"]))
            if credential["expires_at"] <= time.time() + 30:
                credential = {**github.user_token(grant_type="refresh_token", refresh_token=credential["refresh_token"]),
                              "email": credential.get("email", "")}  # the email from sign-in is kept
                credential["expires_at"] = int(time.time()) + credential["expires_in"]
                with db() as conn:
                    conn.execute("UPDATE github_sessions SET credential=? WHERE id=?",
                                 (github.cipher().encrypt(json.dumps(credential).encode()), sid))
            repos = github.repositories(credential["access_token"])
            if credential.get("email") and repos:  # the email is looked up once, at sign-in
                with db() as conn:
                    for rid in repos:
                        conn.execute("INSERT OR REPLACE INTO repo_contacts(repo_id, email, updated) VALUES (?,?,?)",
                                     (rid, credential["email"], now()))
            with SESSION_REPOSITORIES_LOCK:  # only a lookup that succeeded is kept; expired ones are dropped
                for expired in [key for key, (expiry, _) in SESSION_REPOSITORIES.items() if expiry <= time.monotonic()]:
                    del SESSION_REPOSITORIES[expired]
                SESSION_REPOSITORIES[sid] = (time.monotonic() + SESSION_REPOSITORIES_SECONDS, repos)
            return repos
        except Exception:
            return None

    def ui_state_get(self, parsed_path):
        gh_repos = self.github_session_repos()
        base_meta = {
            "github_enabled": github.ENABLED,
            "github_signed_in": gh_repos is not None,
            "repo": "",
            "github_slug": github.SLUG or "formallabs",
            "workflow_publisher": github.PUBLISHER,
            "workflow_release": github.RELEASE or "f18286ebf66bd6ec97c66de9b29fc55635811938"
        }
        if gh_repos is None:
            return self.reply(200, {**base_meta, "authenticated": False, "runs": [], "repos": {}})
        selected = parse_qs(parsed_path.query).get("repo", [""])[0]
        selected_id = int(selected) if selected.isdigit() and int(selected) in gh_repos else None
        visible = []
        with db() as conn:
            if selected_id is not None:
                rows = conn.execute("SELECT * FROM runs WHERE repo_id=? ORDER BY rowid DESC LIMIT 100", (selected_id,)).fetchall()
                visible = [self.serialize_run(r, gh_repos.get(selected_id)) for r in rows]
            else:
                visible_repos = set(gh_repos.keys())
                for r in conn.execute("SELECT * FROM runs ORDER BY rowid DESC"):
                    if r["repo_id"] in visible_repos:
                        visible.append(self.serialize_run(r, gh_repos.get(r["repo_id"])))
                        if len(visible) == 100:
                            break
        return self.reply(200, {
            **base_meta,
            "repo": gh_repos.get(selected_id, "") if selected_id else "",
            "authenticated": True,
            "mode": "github",
            "runs": visible,
            "repos": {str(k): v for k, v in gh_repos.items()}
        })

    def ui_run_detail_get(self, run_id):
        gh_repos = self.github_session_repos()
        if gh_repos is None:
            return self.reply(401, {"error": "GitHub sign-in required"})
        with db() as conn:
            run = conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
            if not run or run["repo_id"] not in gh_repos:
                return self.reply(404, {"error": "Run not found"})
            repo_name = gh_repos.get(run["repo_id"])
            events = [dict(e) for e in conn.execute("SELECT time, message FROM events WHERE run=? ORDER BY id", (run_id,)).fetchall()]
            return self.reply(200, {"run": self.serialize_run(run, repo_name, include_report=True), "events": events})

    def key(self, conn):
        token = self.headers.get("Authorization", "").removeprefix("Bearer ")
        return conn.execute("SELECT repo FROM keys WHERE digest=? AND revoked=0", (digest(token),)).fetchone()

    def do_GET(self):
        parsed = urlsplit(self.path)
        if parsed.path == "/health":
            return self.reply(200, {"ok": True})
        if WORKER_ONLY:
            return self.reply(404, {"error": "Page not found"})
        if parsed.path == "/api/ui/state":
            return self.ui_state_get(parsed)
        ui_run = re.fullmatch(r"/api/ui/runs/([a-f0-9]{24})", parsed.path)
        if ui_run:
            return self.ui_run_detail_get(ui_run[1])
        if parsed.path.startswith("/assets/") and self.serve_spa(parsed.path):
            return
        match = re.fullmatch(r"(/api)?/runs/([a-f0-9]{24})", parsed.path)
        if match and match[1]:
            with db() as conn:
                key = self.key(conn)
                if not key:
                    return self.reply(401, {"error": "Invalid CI key"})
                run = conn.execute("SELECT * FROM runs WHERE id=? AND repo=? AND repo_id IS NULL", (match[2], key["repo"])).fetchone()
                if not run:
                    return self.reply(404, {"error": "Run not found"})
                return self.reply(200, {**dict(run), "result": json.loads(run["result"] or "null"),
                                        "url": f"{BASE}/runs/{run['id']}"})
        if (parsed.path in ("/", "/operator", "/keys", "/setup") or (match and not match[1])) and self.serve_spa():
            return
        if github.ENABLED and self.github_get(match):
            return
        if not self.admin():
            return
        with db() as conn:
            if self.path in ("/", "/operator"):
                rows = conn.execute("SELECT * FROM runs WHERE repo=? AND (repo_id IS NULL OR repo_id=?) ORDER BY rowid DESC LIMIT 100", (REPO, LEGACY_REPO_ID)).fetchall()
                return self.dashboard("Runs", '<p>Verification activity across GitHub pushes.</p><section>' + table(
                    ["Repository / ref", "Commit", "Status", "Duration", "Engine"],
                    [(escape(f"{r['repo']} / {r['ref']}"), f'<a href="/runs/{r["id"]}">{r["sha"][:7]}</a>',
                      escape(r["status"]), duration(r), escape(json.loads(r["result"] or "{}").get("engine", "Pending"))) for r in rows]) +
                    "</section>" + ("" if rows else "<p>No runs yet.</p>"),
                    any(r["status"] in ("queued", "running") for r in rows))
            if self.path == "/keys":
                rows = conn.execute("SELECT * FROM keys ORDER BY id DESC").fetchall()
                return self.dashboard("API Keys", f"""<p>CI credentials for {escape(REPO)}.</p>
<form method="post"><input type="hidden" name="csrf" value="{CSRF}">
<label>Key label <input name="label" maxlength="80" required></label><button>Create key</button></form>
<section>""" + table(["Label", "Repository", "Status", "Action"],
                    [(escape(r["label"]), escape(r["repo"]), "Revoked" if r["revoked"] else "Active",
                      "" if r["revoked"] else f'<form method="post"><input type="hidden" name="csrf" value="{CSRF}"><button name="revoke" value="{r["id"]}">Revoke</button></form>')
                     for r in rows]) + "</section>")
            if match:
                run = conn.execute("SELECT * FROM runs WHERE id=? AND repo=? AND (repo_id IS NULL OR repo_id=?)", (match[2], REPO, LEGACY_REPO_ID)).fetchone()
                if run:
                    events = conn.execute("SELECT * FROM events WHERE run=? ORDER BY id", (match[2],))
                    result = json.loads(run["result"] or "{}")
                    return self.dashboard("Run Details", f"<p>{escape(run['ref'])} / {run['sha'][:7]} / {run['status']}</p>"
                        "<section>" + table(["Time (UTC)", "Event"], [(escape(e["time"]), escape(e["message"])) for e in events])
                        + f"</section><h2>Check evidence</h2><p>{escape(result.get('summary', 'Waiting for results'))}</p>"
                        + f"<pre>{escape(json.dumps(result.get('evidence', []), indent=2))}</pre><p>Email: {escape(run['notification'])}</p>",
                        run["status"] in ("queued", "running"))
        self.reply(404, {"error": "Page not found"})

    def redirect(self, url, cookie=None):
        headers = {"Location": url}
        if cookie:
            headers["Set-Cookie"] = cookie
        self.reply(303, {}, headers=headers)

    def cookie(self, name):
        cookies = SimpleCookie(self.headers.get("Cookie", ""))
        return cookies[name].value if name in cookies else ""

    def workflow_setup(self):
        install = f"https://github.com/apps/{escape(github.SLUG, quote=True)}/installations/new"
        snippet = f"""name: FormalLabs
on: [push]
jobs:
  verify:
    permissions:
      id-token: write
    uses: {github.PUBLISHER}@{github.RELEASE}"""
        return f"""<p>Run advisory verification on GitHub pushes and view the results for your connected repositories.</p>
<ol>
<li><strong>Sign in with GitHub.</strong> Use an account with access to the repository.</li>
<li><strong><a href="{install}">Install the FormalLabs GitHub App.</a></strong> Choose Only select repositories and select the repositories you want to connect. The app requests read-only repository access.</li>
<li><strong>Add the workflow.</strong> Create <code>.github/workflows/formallabs.yml</code> with the YAML below. If you already have a push workflow, add the <code>verify</code> job under its <code>jobs</code> section. GitHub OIDC authenticates the run automatically.</li>
<li><strong>Commit and push.</strong> Open the FormalLabs job summary in GitHub Actions and follow its dashboard link.</li>
</ol>
<pre><code>{escape(snippet)}</code></pre>
<p>Add a build recipe at <code>.formallabs/build.json</code> to have Forma prove the listed C sources at the pushed commit. An obligation whose proof fails at a line of the sources is counted as <strong>Unproven</strong>, and the first 100 are listed by file and line. Anything else Forma does not prove, such as work left at its deadline or a failed proof with no source line, is reported as <strong>Inconclusive</strong>. Neither is a confirmed bug, and a line that is not listed is not thereby proved. A commit with only a VIR JSON artifact at <code>.formallabs/vir.json</code> (up to 256 KiB) is checked from that artifact. <strong>Proved</strong> covers only the obligations analyzed from that artifact. <strong>Flagged</strong> means a check failed, and <strong>Inconclusive</strong> means the solver could not establish a result.</p>
<p>Commits with neither file show <strong>Skipped</strong>. Results are advisory by default. Set <code>fail_on_flagged: true</code> under the reusable job’s <code>with</code> to fail on an unproven or flagged result.</p>"""

    def github_get(self, match):
        import time
        path = urlsplit(self.path)
        if path.path == "/setup":
            self.dashboard("Set up FormalLabs", self.workflow_setup())
            return True
        if path.path == "/github/login":
            state = secrets.token_urlsafe(32)
            self.redirect(github.authorize_url(BASE, state),
                          f"__Host-fl-state={state}; Max-Age=600; Path=/; Secure; HttpOnly; SameSite=Lax")
            return True
        if path.path == "/github/callback":
            query = parse_qs(path.query)
            state = self.cookie("__Host-fl-state")
            if not state or not hmac.compare_digest(state, query.get("state", [""])[0]):
                self.reply(400, {"error": "Invalid GitHub authorization state"})
                return True
            try:
                credential = github.user_token(code=query["code"][0], redirect_uri=BASE + "/github/callback")
                token_val = credential["access_token"]
                credential["expires_at"] = int(time.time()) + credential.get("expires_in", 3600)
                if email := github.user_email(token_val):
                    credential["email"] = email
                    try:
                        repos = github.repositories(token_val)
                        with db() as conn:
                            for rid in repos:
                                conn.execute("INSERT OR REPLACE INTO repo_contacts(repo_id, email, updated) VALUES (?,?,?)",
                                             (rid, email, now()))
                    except Exception:
                        pass
                sid = secrets.token_urlsafe(32)
                with db() as conn:
                    conn.execute("DELETE FROM github_sessions WHERE expires <= ?", (int(time.time()),))
                    conn.execute("INSERT INTO github_sessions VALUES (?,?,?)",
                                 (digest(sid), github.cipher().encrypt(json.dumps(credential).encode()), int(time.time()) + 86400))
                self.redirect("/", f"__Host-fl-session={sid}; Max-Age=86400; Path=/; Secure; HttpOnly; SameSite=Lax")
            except Exception:
                self.reply(502, {"error": "GitHub sign-in failed. Start again."})
            return True
        poll = re.fullmatch(r"/api/ci/runs/([a-f0-9]{24})", self.path)
        if poll:
            with db() as conn:
                run = conn.execute("""SELECT r.status,r.result FROM ci_polls p JOIN runs r ON r.id=p.run
                                      WHERE p.digest=? AND p.run=? AND p.expires>?""",
                                   (digest(self.headers.get("Authorization", "").removeprefix("Bearer ")),
                                    poll[1], int(time.time()))).fetchone()
            if not run:
                self.reply(404, {"error": "Run not found"})
            else:
                self.reply(200, {"status": run["status"], **{key: value for key, value in json.loads(run["result"] or "{}").items() if key in ("flagged", "verdict", "engine", "evidence")}})
            return True
        if path.path != "/" and not (match and not match[1]):
            return False
        sid = digest(self.cookie("__Host-fl-session"))
        with db() as conn:
            session = conn.execute("SELECT credential FROM github_sessions WHERE id=? AND expires>?",
                                   (sid, int(time.time()))).fetchone()
        if not session:
            if match:
                self.redirect("/github/login")
            else:
                self.dashboard("Set up FormalLabs", self.workflow_setup())
            return True
        try:
            credential = json.loads(github.cipher().decrypt(session["credential"]))
            if credential["expires_at"] <= time.time() + 30:
                credential = github.user_token(grant_type="refresh_token", refresh_token=credential["refresh_token"])
                credential["expires_at"] = int(time.time()) + credential["expires_in"]
                with db() as conn:
                    conn.execute("UPDATE github_sessions SET credential=? WHERE id=?",
                                 (github.cipher().encrypt(json.dumps(credential).encode()), sid))
            repos = github.repositories(credential["access_token"])
        except Exception:
            self.reply(503, {"error": "Could not verify GitHub access. Sign in again at /github/login."})
            return True
        self.github_signed_in = True
        with db() as conn:
            if match:
                run = conn.execute("SELECT * FROM runs WHERE id=?", (match[2],)).fetchone()
                if not run or run["repo_id"] not in repos:
                    self.reply(404, {"error": "Run not found"})
                else:
                    events = [(escape(e["time"]), escape(e["message"])) for e in
                              conn.execute("SELECT * FROM events WHERE run=? ORDER BY id", (run["id"],))]
                    result = json.loads(run["result"] or "{}")
                    self.dashboard("Run Details", f"<p>{escape(repos[run['repo_id']])} / {run['sha'][:7]} / {run['status']}</p>"
                                   + table(["Time", "Event"], events)
                                   + f"<p>{escape(result.get('engine', 'Pending'))} {escape(result.get('revision', ''))} · {escape(result.get('verdict', run['status']))}</p>"
                                   + f"<p>{escape(result.get('summary', 'Waiting for results'))}</p>"
                                   + f"<pre>{escape(json.dumps(result.get('evidence', []), indent=2))}</pre>",
                                   run["status"] in ("queued", "running"))
                return True
            selected = parse_qs(path.query).get("repo", [""])[0]
            visible_repos = {repo_id for repo_id in repos if not selected or str(repo_id) == selected}
            rows = conn.execute("SELECT * FROM runs ORDER BY rowid DESC")
            visible = []
            for row in rows:
                if row["repo_id"] in visible_repos:
                    visible.append(row)
                    if len(visible) == 100:
                        break
        options = "".join(f'<option value="{repo_id}" {"selected" if str(repo_id) == selected else ""}>{escape(name)}</option>'
                          for repo_id, name in repos.items())
        self.dashboard("Runs", f'<p><a href="https://github.com/apps/{escape(github.SLUG, quote=True)}/installations/new">Connect repositories</a></p>'
                       + f'<form method="get"><label>Repository <select name="repo"><option value="">All connected repositories</option>{options}</select></label><button>Filter</button></form>'
                       + '<p><a href="/setup">View setup instructions and workflow YAML</a></p>'
                       + table(["Repository", "Commit", "Status"], [
                           (escape(repos[row["repo_id"]]), f'<a href="/runs/{row["id"]}">{row["sha"][:7]}</a>', row["status"])
                           for row in visible]),
                       any(row["status"] in ("queued", "running") for row in visible))
        return True

    def oidc_submit(self):
        import time
        try:
            identity = github.claims(self.headers.get("Authorization", "").removeprefix("Bearer "))
            repo = identity["repository"].lower()
            sha, ref = identity["sha"], identity["ref"]
            repo_id, job, attempt = (int(identity[field]) for field in ("repository_id", "run_id", "run_attempt"))
            if (not re.fullmatch(r"[a-z0-9_.-]+/[a-z0-9_.-]+", repo)
                    or not re.fullmatch(r"[a-f0-9]{40}", sha) or sha == "0" * 40
                    or not 0 < len(ref) <= 255
                    or not all(0 < item < 2**63 for item in (repo_id, job, attempt))):
                raise ValueError()
        except Exception:
            return self.reply(401, {"error": "Invalid workflow identity"})
        try:
            github.installation(repo, repo_id)
        except Exception:
            return self.reply(403, {"error": "Repository installation unavailable"})
        token = secrets.token_urlsafe(32)
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT id,sha,ref FROM runs WHERE repo_id=? AND job=? AND attempt=?",
                               (repo_id, job, attempt)).fetchone()
            if row and (row["sha"] != sha or row["ref"] != ref):
                return self.reply(409, {"error": "Run metadata mismatch"})
            run_id = row["id"] if row else secrets.token_hex(12)
            if not row:
                conn.execute("INSERT INTO runs(id,repo,repo_id,ref,sha,job,attempt,status,created) VALUES (?,?,?,?,?,?,?,'queued',?)",
                             (run_id, repo, repo_id, ref, sha, job, attempt, now()))
                event(conn, run_id, "Queued from GitHub Actions OIDC")
            conn.execute("DELETE FROM ci_polls WHERE expires <= ?", (int(time.time()),))
            conn.execute("INSERT INTO ci_polls VALUES (?,?,?)", (digest(token), run_id, int(time.time()) + 600))
        WAKE.set()
        self.reply(200 if row else 202, {"id": run_id, "poll_token": token})

    def receive_report(self, raw):
        """Store a report the worker posts back, only for a run awaiting one."""
        authorization = self.headers.get("Authorization", "").encode()
        if not hmac.compare_digest(authorization, f"Bearer {WORKER_KEY}".encode()):
            return self.reply(401, {"error": "Invalid worker key"})
        try:
            submission = json.loads(raw)
            run_id, status, report = submission["run"], submission["status"], submission["report"]
            if not (RUN_ID_PATTERN.fullmatch(run_id) and status in ("ready", "failed")
                    and isinstance(report, str) and len(report.encode()) <= REPORT_LIMIT):
                raise ValueError()
            details = submission.get("details")  # absent or null from a worker that sends none
            details = None if details is None else json.dumps(report_details(details))
        except (TypeError, ValueError, KeyError):
            return self.reply(400, {"error": "Invalid report"})
        with db() as conn:
            # A run still awaiting its verdict counts too: the worker may post before process() records it.
            updated_rows = conn.execute("UPDATE runs SET report=?, report_details=?, report_status=? WHERE id=? AND "
                                        "(report_status='investigating' OR (status='running' AND report_status IS NULL))",
                                        (report, details, status, run_id)).rowcount
            if not updated_rows:
                if conn.execute("SELECT 1 FROM runs WHERE id=?", (run_id,)).fetchone():
                    return self.reply(409, {"error": "Run is not awaiting a report"})
                return self.reply(404, {"error": "Run not found"})
            event(conn, run_id, "Investigation report received" if status == "ready" else "Investigation failed")
        return self.reply(200, {"ok": True})

    def do_POST(self):
        if github.ENABLED and not WORKER_ONLY and self.path == "/github/logout":
            if self.headers.get("Origin") != BASE:
                return self.reply(403, {"error": "Invalid sign-out origin"})
            with db() as conn:
                conn.execute("DELETE FROM github_sessions WHERE id=?",
                             (digest(self.cookie("__Host-fl-session")),))
            with SESSION_REPOSITORIES_LOCK:
                SESSION_REPOSITORIES.pop(digest(self.cookie("__Host-fl-session")), None)
            return self.redirect("/", "__Host-fl-session=; Max-Age=0; Path=/; Secure; HttpOnly; SameSite=Lax")
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= (REPORT_BODY_LIMIT if self.path == "/internal/report" else 8192):
                raise ValueError()
            raw = self.rfile.read(length).decode()
        except ValueError:
            return self.reply(400, {"error": "Invalid request body"})
        if WORKER_ONLY:
            if self.path != "/internal/verify":
                return self.reply(404, {"error": "Unknown endpoint"})
            authorization = self.headers.get("Authorization", "").encode()
            if not hmac.compare_digest(authorization, f"Bearer {WORKER_KEY}".encode()):
                return self.reply(401, {"error": "Invalid worker key"})
            try:
                data = json.loads(raw)
                if (("run" in data and not RUN_ID_PATTERN.fullmatch(data["run"]))  # an older dashboard sends no run
                        or not re.fullmatch(r"[a-z0-9_.-]+/[a-z0-9_.-]+", data["repo"])
                        or not re.fullmatch(r"[a-f0-9]{40}", data["sha"])
                        or (data["repo"] != REPO and not data.get("github_token"))):
                    raise ValueError()
            except (TypeError, ValueError, KeyError):
                return self.reply(400, {"error": "Invalid verification metadata"})
            events = []
            try:
                result = verify(data, events.append)
            except Exception:
                return self.reply(502, {"error": "Sprite could not retrieve or verify the fixture"})
            report_status = result.pop("report", None)  # verify_source's note of a queued investigation
            return self.reply(200, {"result": result, "events": events, "report": report_status})
        if self.path == "/internal/report" and WORKER_KEY:
            return self.receive_report(raw)
        if github.ENABLED and self.path == "/api/ci/runs":
            return self.oidc_submit()
        if self.path == "/api/ui/keys":
            if not self.check_admin():
                return self.reply(401, {"error": "Admin sign-in required"})
            try:
                payload = json.loads(raw)
            except Exception:
                return self.reply(400, {"error": "Invalid JSON body"})
            with db() as conn:
                if "revoke" in payload:
                    conn.execute("UPDATE keys SET revoked=1 WHERE id=?", (int(payload["revoke"]),))
                    return self.reply(200, {"ok": True})
                label = str(payload.get("label", "")).strip()
                if not 0 < len(label) <= 80:
                    return self.reply(400, {"error": "Invalid key label"})
                token = "fl_" + secrets.token_urlsafe(32)
                conn.execute("INSERT INTO keys(digest, repo, label) VALUES (?,?,?)", (digest(token), REPO, label))
            return self.reply(200, {"token": token, "label": label, "repo": REPO})
        if self.path == "/api/ui/demo-run":
            if not self.check_admin():
                return self.reply(401, {"error": "Admin sign-in required"})
            try:
                payload = json.loads(raw)
                order = payload.get("order", "ascending")
            except Exception:
                order = "ascending"
            run_id = secrets.token_hex(12)
            sha = secrets.token_hex(20)
            flagged = order == "descending"
            verdict = "Flagged" if flagged else "Proved"
            counts = {"proved": 6, "failed": 3, "unknown": 0} if flagged else {"proved": 9, "failed": 0, "unknown": 0}
            result = {
                "engine": "Forma SMT",
                "revision": FORMA_REVISION,
                "flagged": flagged,
                "verdict": verdict,
                "obligations": counts,
                "summary": f"{counts['proved']} proved, {counts['failed']} flagged, {counts['unknown']} inconclusive."
            }
            ts = now()
            job = int(time.time() * 1000) % (2**31 - 1)
            with db() as conn:
                conn.execute(
                    "INSERT INTO runs(id,repo,ref,sha,job,attempt,status,created,started,finished,result,notification) VALUES (?,?,?,?,?,1,'completed',?,?,?,?,?)",
                    (run_id, REPO, "refs/heads/main", sha, job, ts, ts, ts, json.dumps(result), "Not needed")
                )
                event(conn, run_id, "Queued from Operator Console")
                event(conn, run_id, "Checking submitted VIR obligations with Forma SMT")
                event(conn, run_id, f"Forma SMT: {verdict}")
            return self.reply(202, {"id": run_id, "url": f"{BASE}/runs/{run_id}"})
        if self.path == "/keys":
            if not self.admin():
                return
            form = parse_qs(raw)
            if form.get("csrf") != [CSRF]:
                return self.reply(403, {"error": "Invalid form token"})
            with db() as conn:
                if "revoke" in form:
                    conn.execute("UPDATE keys SET revoked=1 WHERE id=?", (form["revoke"][0],))
                    return self.reply(303, {}, headers={"Location": "/keys"})
                label = form.get("label", [""])[0].strip()
                if not 0 < len(label) <= 80:
                    return self.reply(400, {"error": "Invalid key label"})
                token = "fl_" + secrets.token_urlsafe(32)
                conn.execute("INSERT INTO keys(digest, repo, label) VALUES (?,?,?)", (digest(token), REPO, label))
            return self.dashboard("Copy your new key", f"<p>This key is shown once.</p><pre>{token}</pre>")
        if self.path != "/api/runs":
            return self.reply(404, {"error": "Unknown endpoint"})
        with db() as conn:
            key = self.key(conn)
            if not key:
                return self.reply(401, {"error": "Invalid CI key"})
            try:
                data = json.loads(raw)
                repo, sha, ref = data["repo"].lower(), data["sha"], data["ref"]
                job, attempt = data["job"], data["attempt"]
                if not (re.fullmatch(r"[a-f0-9]{40}", sha) and sha != "0" * 40 and 0 < len(ref) <= 255
                        and isinstance(ref, str) and all(type(n) is int and 0 < n < 2**63 for n in (job, attempt))):
                    raise ValueError()
            except (ValueError, KeyError, TypeError, AttributeError):
                return self.reply(400, {"error": "Invalid commit metadata"})
            if repo != REPO or repo != key["repo"]:
                return self.reply(403, {"error": "Repository not allowed"})
            run = secrets.token_hex(12)
            inserted = conn.execute("INSERT OR IGNORE INTO runs(id,repo,ref,sha,job,attempt,status,created) VALUES (?,?,?,?,?,?,'queued',?)",
                                    (run, repo, ref, sha, job, attempt, now())).rowcount
            if inserted:
                event(conn, run, "Queued from GitHub Actions")
            else:
                row = conn.execute("SELECT id, sha, ref FROM runs WHERE repo=? AND job=? AND attempt=? AND repo_id IS NULL", (repo, job, attempt)).fetchone()
                if not row or row["sha"] != sha or row["ref"] != ref:
                    return self.reply(409, {"error": "GitHub run already registered with different metadata"})
                run = row["id"]
        WAKE.set()
        self.reply(202 if inserted else 200, {"id": run, "url": f"{BASE}/runs/{run}"})


def duration(run):
    if not run["started"]:
        return "—"
    end = datetime.fromisoformat(run["finished"] or now())
    return f"{int((end - datetime.fromisoformat(run['started'])).total_seconds())} s"


if __name__ == "__main__":
    if (WORKER_ONLY or WORKER_URL) and not WORKER_KEY:
        raise SystemExit("Set FORMALLABS_WORKER_KEY for the split deployment")
    if (not WORKER_ONLY and not ADMIN) or not re.fullmatch(r"[a-z0-9_.-]+/[a-z0-9_.-]+", REPO):
        raise SystemExit("Set FORMALLABS_ADMIN_PASSWORD and a valid FORMALLABS_REPO")
    if not WORKER_ONLY:
        init()
        threading.Thread(target=worker, daemon=True).start()
    else:
        threading.Thread(target=investigator, daemon=True).start()
    ThreadingHTTPServer((os.getenv("FORMALLABS_BIND", "127.0.0.1"), int(os.getenv("PORT", "8080"))), Handler).serve_forever()
