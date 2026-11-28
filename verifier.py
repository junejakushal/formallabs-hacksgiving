"""Finite-domain check for a synthetic scheduling policy."""
import itertools
import json
from collections.abc import Callable, Mapping
from typing import Protocol


class Verifier(Protocol):
    def verify(self, commit: Mapping, files: Mapping[str, bytes],
               emit: Callable[[str], None]) -> dict: ...


class DemoVerifier:
    def verify(self, commit, files, emit):
        policy = json.loads(files["demo/schedule.json"])
        order = policy["order"]
        if order not in ("ascending", "descending"):
            raise ValueError("Unsupported demo schedule policy")
        emit("Checking all nine pairs of priorities from 0 through 2")
        evidence = []
        for left, right in itertools.product(range(3), repeat=2):
            actual = sorted((left, right), reverse=order == "descending")
            if actual[0] > actual[1]:
                evidence.append({"input": [left, right], "output": actual})
        return {"engine": "Demo verifier", "check": "Ascending schedule order",
                "cases": 9, "flagged": bool(evidence), "evidence": evidence}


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
