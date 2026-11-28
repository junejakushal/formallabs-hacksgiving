import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import subprocess
import threading
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode
from urllib.request import Request, urlopen

from verifier import DemoVerifier

REPO = os.getenv("FORMALLABS_REPO", "demo/formallabs-hacksgiving").lower()
DB = os.getenv("FORMALLABS_DB", "runs.sqlite")
BASE = os.getenv("FORMALLABS_URL", "http://localhost:8080").rstrip("/")
ADMIN = os.getenv("FORMALLABS_ADMIN_PASSWORD", "")
GATEWAY = os.getenv("GITHUB_CONNECTOR_URL", "https://api.sprites.dev/v1/gateway/github").rstrip("/")
WORKER_ONLY = os.getenv("FORMALLABS_WORKER_ONLY") == "1"
WORKER_URL = os.getenv("FORMALLABS_WORKER_URL", "").rstrip("/")
WORKER_KEY = os.getenv("FORMALLABS_WORKER_KEY", "")
LOCAL = os.getenv("FORMALLABS_LOCAL_FIXTURE") == "1"
WAKE = threading.Event()
CSRF = secrets.token_urlsafe(32)
FILE = "demo/schedule.json"
VERIFIER = DemoVerifier()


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
        for row in conn.execute("SELECT id FROM runs WHERE status='running'").fetchall():
            event(conn, row["id"], "Interrupted worker, retrying")
        conn.execute("UPDATE runs SET status='queued', started=NULL WHERE status='running'")


def request(url, data=None, headers=None, timeout=12):
    payload = json.dumps(data).encode() if data is not None else None
    req = Request(url, data=payload, headers={"Content-Type": "application/json", **(headers or {})})
    with urlopen(req, timeout=timeout) as response:
        body = response.read(128 * 1024 + 1)
    if len(body) > 128 * 1024:
        raise ValueError("API response exceeds limit")
    return json.loads(body)


def snapshot(run):
    if LOCAL:
        return Path(FILE).read_bytes()
    query = urlencode({"ref": run["sha"]})
    body = request(f"{GATEWAY}/repos/{run['repo']}/contents/{FILE}?{query}",
                   headers={"Accept": "application/vnd.github+json"})
    if body.get("type") != "file" or body.get("encoding") != "base64" or body["size"] > 8192:
        raise ValueError("Unsupported fixture")
    return base64.b64decode(body["content"])


def summarize(result):
    fallback = f"{result['check']} checked {result['cases']} cases and found {len(result['evidence'])} ordering violations."
    if not (key := os.getenv("ANTHROPIC_API_KEY")):
        return fallback
    try:
        headers = {"Authorization": f"Bearer {key}", "anthropic-version": "2026-10-21"}
        if workspace := os.getenv("ANTHROPIC_WORKSPACE_ID"):
            headers["anthropic-workspace-id"] = workspace
        body = request("https://api.anthropic.com/v1/messages",
                       {"model": os.getenv("ANTHROPIC_MODEL", "claude-haiku-4-5"),
                        "messages": [{"role": "user", "content": "Summarize this synthetic check in one sentence: " + fallback}],
                        "max_tokens": 120},
                       headers)
        summary = " ".join(block["text"].strip() for block in body["content"]
                           if block["type"] == "text").strip()
        return summary or fallback
    except Exception:
        return fallback


def notify(run):
    key, sender, recipient = (os.getenv(name) for name in ("RESEND_API_KEY", "RESEND_FROM", "RESEND_TO"))
    if not all((key, sender, recipient)):
        return "Disabled"
    try:
        request("https://api.resend.com/emails",
                {"from": sender, "to": [recipient], "subject": "FormalLabs run needs attention",
                 "text": f"Run {run['id']} for {run['repo']} needs attention.\n{BASE}/runs/{run['id']}"},
                {"Authorization": f"Bearer {key}", "Idempotency-Key": f"formallabs/{run['id']}",
                 "User-Agent": "FormalLabs/1.0"})
        return "Sent"
    except Exception:
        return "Delivery failed"


def hold(method):
    if Path("/.sprite/api.sock").exists():
        args = ["curl", "-fsS", "--max-time", "5", "--unix-socket", "/.sprite/api.sock", "-X", method]
        if method == "POST":
            args += ["-H", "Content-Type: application/json", "-d", '{"name":"formallabs","expire":"5m"}',
                     "http://sprite/v1/tasks"]
        else:
            args += ["http://sprite/v1/tasks/formallabs"]
        subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def verify(run, emit):
    source = snapshot(run)
    if len(source) > 8192:
        raise ValueError("Fixture exceeds limit")
    emit("Loaded local fixture" if LOCAL else "Fetched fixture at exact SHA through GitHub connector")
    result = VERIFIER.verify(dict(run), {FILE: source}, emit)
    result["summary"] = summarize(result)
    return result


def process(run):
    def emit(message):
        with db() as conn:
            event(conn, run["id"], message)

    status = "completed"
    try:
        if WORKER_URL:
            emit("Dispatching verification to Fly Sprite")
            response = request(f"{WORKER_URL}/internal/verify", {"repo": run["repo"], "sha": run["sha"]},
                               {"Authorization": f"Bearer {WORKER_KEY}"}, timeout=50)
            for message in response["events"]:
                emit(message)
            result = response["result"]
        else:
            result = verify(run, emit)
        emit("Demo check flagged a regression" if result["flagged"] else "Demo check passed")
    except Exception:
        status = "errored"
        result = {"engine": "Demo verifier", "summary": "Could not retrieve or verify the fixture. Check connector access and fixture format."}
        emit(result["summary"])
    notification = notify(run) if status == "errored" or result["flagged"] else "Not needed"
    with db() as conn:
        conn.execute("UPDATE runs SET status=?, finished=?, result=?, notification=? WHERE id=?",
                     (status, now(), json.dumps(result), notification, run["id"]))
        event(conn, run["id"], f"Notification: {notification}")


def worker():
    while True:
        WAKE.clear()
        with db() as conn:
            run = conn.execute("SELECT * FROM runs WHERE status='queued' ORDER BY rowid LIMIT 1").fetchone()
            if run:
                conn.execute("UPDATE runs SET status='running', started=? WHERE id=?", (now(), run["id"]))
                event(conn, run["id"], "Worker started")
        if not run:
            WAKE.wait(2)
            continue
        hold("POST")
        try:
            process(run)
        finally:
            hold("DELETE")


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def table(headers, rows):
    head = "".join(f"<th>{escape(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


class Handler(BaseHTTPRequestHandler):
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
</style><header><strong>FORMALLABS</strong><a href="/">Runs</a><a href="/keys">API Keys</a></header>
<main><h1>{title}</h1>{body}</main></html>""", "text/html")

    def admin(self):
        encoded = base64.b64encode(f"admin:{ADMIN}".encode()).decode()
        supplied = self.headers.get("Authorization", "").encode()
        if hmac.compare_digest(supplied, f"Basic {encoded}".encode()):
            return True
        self.reply(401, {"error": "Admin sign-in required"}, headers={"WWW-Authenticate": 'Basic realm="FormalLabs"'})
        return False

    def key(self, conn):
        token = self.headers.get("Authorization", "").removeprefix("Bearer ")
        return conn.execute("SELECT repo FROM keys WHERE digest=? AND revoked=0", (digest(token),)).fetchone()

    def do_GET(self):
        if self.path == "/health":
            return self.reply(200, {"ok": True})
        if WORKER_ONLY:
            return self.reply(404, {"error": "Page not found"})
        match = re.fullmatch(r"(/api)?/runs/([a-f0-9]{24})", self.path)
        if match and match[1]:
            with db() as conn:
                key = self.key(conn)
                if not key:
                    return self.reply(401, {"error": "Invalid CI key"})
                run = conn.execute("SELECT * FROM runs WHERE id=? AND repo=?", (match[2], key["repo"])).fetchone()
                if not run:
                    return self.reply(404, {"error": "Run not found"})
                return self.reply(200, {**dict(run), "result": json.loads(run["result"] or "null"),
                                        "url": f"{BASE}/runs/{run['id']}"})
        if not self.admin():
            return
        with db() as conn:
            if self.path == "/":
                rows = conn.execute("SELECT * FROM runs ORDER BY rowid DESC LIMIT 100").fetchall()
                return self.dashboard("Runs", '<p>Verification activity across GitHub pushes.</p><section>' + table(
                    ["Repository / ref", "Commit", "Status", "Duration", "Engine"],
                    [(escape(f"{r['repo']} / {r['ref']}"), f'<a href="/runs/{r["id"]}">{r["sha"][:7]}</a>',
                      escape(r["status"]), duration(r), "Demo verifier") for r in rows]) +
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
                run = conn.execute("SELECT * FROM runs WHERE id=?", (match[2],)).fetchone()
                if run:
                    events = conn.execute("SELECT * FROM events WHERE run=? ORDER BY id", (match[2],))
                    result = json.loads(run["result"] or "{}")
                    return self.dashboard("Run Details", f"<p>{escape(run['ref'])} / {run['sha'][:7]} / {run['status']} / Demo verifier</p>"
                        "<section>" + table(["Time (UTC)", "Event"], [(escape(e["time"]), escape(e["message"])) for e in events])
                        + f"</section><h2>Check evidence</h2><p>{escape(result.get('summary', 'Waiting for results'))}</p>"
                        + f"<pre>{escape(json.dumps(result.get('evidence', []), indent=2))}</pre><p>Email: {escape(run['notification'])}</p>",
                        run["status"] in ("queued", "running"))
        self.reply(404, {"error": "Page not found"})

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 8192:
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
                if data["repo"] != REPO or not re.fullmatch(r"[a-f0-9]{40}", data["sha"]):
                    raise ValueError()
            except (TypeError, ValueError, KeyError):
                return self.reply(400, {"error": "Invalid verification metadata"})
            events = []
            try:
                result = verify(data, events.append)
            except Exception:
                return self.reply(502, {"error": "Sprite could not retrieve or verify the fixture"})
            return self.reply(200, {"result": result, "events": events})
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
                row = conn.execute("SELECT id, sha, ref FROM runs WHERE repo=? AND job=? AND attempt=?", (repo, job, attempt)).fetchone()
                if row["sha"] != sha or row["ref"] != ref:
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
    ThreadingHTTPServer((os.getenv("FORMALLABS_BIND", "127.0.0.1"), int(os.getenv("PORT", "8080"))), Handler).serve_forever()
