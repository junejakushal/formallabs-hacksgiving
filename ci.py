"""Submit one push and append its advisory result to the Actions summary."""
import json
import os
import re
import time
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def main():
    env = os.environ
    base = env["FORMALLABS_URL"].rstrip("/")
    parsed = urlsplit(base)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.query or parsed.fragment:
        raise ValueError("FORMALLABS_URL must be an HTTPS service URL")
    token = env["FORMALLABS_CI_KEY"]
    if not token:
        raise ValueError("Missing CI key")

    def call(path, metadata=None):
        data = json.dumps(metadata).encode() if metadata is not None else None
        req = Request(base + path, data=data, headers={
            "Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        with urlopen(req, timeout=10) as response:
            return json.load(response)

    run = call("/api/runs", {"repo": env["GITHUB_REPOSITORY"], "ref": env["GITHUB_REF"],
                           "sha": env["GITHUB_SHA"], "job": int(env["GITHUB_RUN_ID"]),
                           "attempt": int(env["GITHUB_RUN_ATTEMPT"])})
    run_id = run["id"]
    if not re.fullmatch(r"[a-f0-9]{24}", run_id):
        raise ValueError("Invalid run identifier")
    link = f"[Open dashboard run]({base}/runs/{run_id})"
    with open(env["GITHUB_STEP_SUMMARY"], "a") as summary:
        summary.write(f"## FormalLabs · Demo verifier\n\n{link}\n\n")
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            status = call(f"/api/runs/{run_id}")
            if status["status"] == "completed":
                verdict = "Flagged a demo regression" if status["result"]["flagged"] else "Demo check passed"
                summary.write(f"{verdict}.\n")
                return
            if status["status"] == "errored":
                summary.write("The runner encountered an error. See the dashboard events.\n")
                return
            time.sleep(3)
        summary.write("Polling timed out. Check the dashboard for the latest status.\n")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        message = "FormalLabs could not submit or poll the run. Check CI configuration and service availability."
        print(f"::warning::{message}")
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
            summary.write(f"\n{message}\n")
