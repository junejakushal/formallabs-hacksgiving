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
