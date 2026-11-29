"""Engine-facing parts of the worker: the commit's source tree and forma's private commands.

- `FormaVerifier` proves a checked-in `.formallabs/vir.json` (the pilot flow, kept for commits
  without a build recipe).
- `extract_source` unpacks a commit tarball into a new directory and returns its one top-level
  directory. It refuses links and caps the member count and size; the standard library's `data`
  filter owns the path rules (absolute paths, `..`, device files).
- `run_private` runs a private command with `--deadline`, kills its process group at
  `deadline + COMMAND_GRACE_SECONDS`, and returns the one JSON object it wrote.
- `source_result` maps the engine's output to a run result: the counts, and the unproven sites by
  file and line. The engine's message is shown only for a rejected recipe or a failed build.

Used by app.py (`grep -n verifier app.py`): `verify` uses `FormaVerifier` and `error_result`; `verify_source` uses
`extract_source`, `run_private`, `source_result`, `error_result`, `ENGINE_ERROR`, `SourceRejected` and
`PrivateCommandFailed`.
NOTE. `filter="data"` needs Python 3.12 or later; the Dockerfile has 3.13.
NOTE. Output outside the engine's schema 1 is an engine error, never a partial result.
"""
import gzip
import io
import json
import os
import signal
import subprocess
import tarfile
import zlib
from collections.abc import Callable, Mapping
from typing import Protocol

SOURCE_ENTRY_LIMIT = 30000
SOURCE_SIZE_LIMIT = 1024 ** 3
COMMAND_GRACE_SECONDS = 10  # the engine's own hard stop is 5 s past its deadline, and it still writes JSON
EVIDENCE_LIMIT = 100
MESSAGE_LIMIT = 500
ENGINE_ERROR = "Forma could not verify this commit."
UNPROVEN_FIELDS = {"harness": str, "file": str, "line": int, "function": str, "kind": str, "detail": str}


class SourceRejected(Exception):
    """The commit's archive is not extracted; the message is the plain reason shown on the run."""


class PrivateCommandFailed(Exception):
    """A private command overran its timeout, exited non-zero or wrote no JSON object."""


class Verifier(Protocol):
    def verify(self, commit: Mapping, files: Mapping[str, bytes],
               emit: Callable[[str], None]) -> dict: ...


class FormaVerifier:
    """Run the deployment-pinned solver with only the submitted artifact."""
    def __init__(self, root, revision):
        self.root = root
        self.revision = revision

    def verify(self, commit, files, emit):
        import subprocess
        import tempfile
        from pathlib import Path

        emit("Checking submitted VIR obligations with Forma SMT")
        with tempfile.TemporaryDirectory() as work:
            try:
                run = subprocess.run(
                    [str(Path(self.root) / ".venv/bin/python"), "-m", "bugfinder.ci_proof"],
                    cwd=self.root, env={"TMPDIR": work, "PYTHONDONTWRITEBYTECODE": "1"},
                    input=files[".formallabs/vir.json"], capture_output=True, timeout=25)
                counts = json.loads(run.stdout) if run.returncode == 0 else {"proved": 0, "failed": 0, "unknown": 1}
            except subprocess.TimeoutExpired:
                counts = {"proved": 0, "failed": 0, "unknown": 1}
                emit("Forma exceeded its proof deadline")
        if counts.get("input_error"):
            return {"engine": "Forma SMT", "revision": self.revision, "flagged": False,
                    "input_error": True, "summary": "The submitted VIR is malformed or unsupported."}
        verdict = "Flagged" if counts["failed"] else "Inconclusive" if counts["unknown"] else "Proved"
        return {"engine": "Forma SMT", "revision": self.revision, "flagged": verdict == "Flagged",
                "verdict": verdict, "obligations": counts,
                "summary": f"{counts['proved']} proved, {counts['failed']} flagged, {counts['unknown']} inconclusive."}


def error_result(summary, revision=""):
    """An errored run result whose summary is the plain reason."""
    return {"engine": "Forma SMT", "revision": revision, "flagged": False, "input_error": True, "summary": summary}


def extract_source(archive, destination, entry_limit=SOURCE_ENTRY_LIMIT, size_limit=SOURCE_SIZE_LIMIT):
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar_archive:
            members, total_size = [], 0
            for member in tar_archive:  # check every member before extracting any
                total_size += member.size
                if len(members) == entry_limit:
                    raise SourceRejected(f"The commit's archive has more than {entry_limit} entries.")
                if total_size > size_limit:
                    raise SourceRejected(f"The commit has more than {size_limit / 2 ** 20:g} MiB of files.")
                if member.issym() or member.islnk():
                    # Name the path as the repository does, without the archive's top directory.
                    raise SourceRejected(f"The commit contains a link, {member.name.split('/', 1)[-1]}, "
                                         "which FormalLabs does not extract.")
                members.append(member)
            # The data filter refuses absolute paths, `..`, device files and links out of the tree.
            tar_archive.extractall(destination, members=members, filter="data")
    except tarfile.FilterError as error:
        raise SourceRejected("The commit's archive has an entry FormalLabs does not extract: "
                             f"{error.tarinfo.name.split('/', 1)[-1]}.") from None
    except (tarfile.ReadError, EOFError, zlib.error, gzip.BadGzipFile):
        raise SourceRejected("The commit's archive could not be read.") from None
    # GitHub's archives hold one directory, `owner-repo-sha7/`; the local mode's holds `source/`.
    top_entries = list(destination.iterdir()) if destination.exists() else []
    if len(top_entries) != 1 or not top_entries[0].is_dir():
        raise SourceRejected("The commit's archive does not hold one top-level directory.")
    return top_entries[0]


def run_private(command, arguments, deadline, environment, scratch):
    try:
        process = subprocess.Popen([str(command), *arguments, "--deadline", str(deadline)], cwd=scratch,
                                   env=environment, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   start_new_session=True)
    except OSError as error:  # for example a runtime without this command
        raise PrivateCommandFailed(f"{command.name} could not start: {error}") from None
    with process:
        try:
            output, _ = process.communicate(timeout=deadline + COMMAND_GRACE_SECONDS)
        except subprocess.TimeoutExpired:
            raise PrivateCommandFailed(f"{command.name} did not finish within {deadline + COMMAND_GRACE_SECONDS} s") from None
        finally:
            try:
                os.killpg(process.pid, signal.SIGKILL)  # leave no compiler or jail of the command behind
            except ProcessLookupError:
                pass  # the whole group had already exited
    try:
        outcome = json.loads(output)
    except ValueError:
        outcome = None
    if process.returncode != 0 or not isinstance(outcome, dict):
        raise PrivateCommandFailed(f"{command.name} exited with {process.returncode} or wrote no JSON object")
    return outcome


def source_result(outcome, revision):
    try:
        status, message = outcome["status"], outcome["message"]
        if outcome["schema"] != 1 or not isinstance(message, str):
            raise ValueError("not schema 1")
        if status in ("recipe_error", "build_error"):
            reason = "The build recipe was rejected" if status == "recipe_error" else "The project did not build"
            return error_result(f"{reason}: {message[:MESSAGE_LIMIT]}", revision)
        if status not in ("ok", "deadline"):
            raise ValueError(f"status {status}")
        proved, unproven_count, unknown = (outcome["counts"][name] for name in ("proved", "unproven", "unknown"))
        # Keep only the documented fields of each site, each of its documented type.
        unproven = [{field: site[field] for field in UNPROVEN_FIELDS} for site in outcome["unproven"]]
        if not all(type(count) is int and count >= 0 for count in (proved, unproven_count, unknown)) or not all(
                type(site[field]) is kind for site in unproven for field, kind in UNPROVEN_FIELDS.items()):
            raise ValueError("malformed counts or sites")
    except (KeyError, TypeError, ValueError):
        return error_result(ENGINE_ERROR, revision)
    # A run stopped at its deadline is never Proved: some obligations were not attempted.
    verdict = "Unproven" if unproven_count else "Proved" if status == "ok" and not unknown else "Inconclusive"
    summary = f"{proved} proved, {unproven_count} unproven, {unknown} inconclusive."
    if status == "deadline":
        summary += " Forma stopped at its deadline."
    if len(unproven) > EVIDENCE_LIMIT:
        summary += f" The first {EVIDENCE_LIMIT} unproven sites are listed."
    return {"engine": "Forma SMT", "revision": revision, "flagged": unproven_count > 0, "verdict": verdict,
            "obligations": {"proved": proved, "unproven": unproven_count, "unknown": unknown},
            "evidence": unproven[:EVIDENCE_LIMIT], "summary": summary}
