"""Opt-in live Gemini check against one fixed curated fixture; no candidate execution."""

import json
import os
from pathlib import Path
import tempfile
import time

from backend.refyn.gemini import Gemini
from backend.refyn.agent_contracts import Patch
from backend.refyn.verification import syntax_check
from benchmarks.run import direct, hybrid


def main():
    fixture = (
        Path(__file__).resolve().parents[1] / "tests/fixtures/modernization/legacy_annotations.py"
    )
    source = fixture.read_bytes()
    provider = Gemini()
    try:
        patch = provider.ask(
            "transformer",
            "Return one edit. Set path to subject.py, before to x = 1 and after to x = 2.",
            {},
            Patch,
        )
        assert len(patch.edits) == 1 and patch.edits[0].path == "subject.py"
        provider.calls.clear()
        provider.charged = 0
        start = time.perf_counter()
        candidate, tokens = direct(source.decode("utf8"), provider.model)
        evidence = {
            "direct_llm": {"tokens": tokens, "latency_s": time.perf_counter() - start}
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            metrics = {}
            start = time.perf_counter()
            try:
                generated = hybrid(source, root, provider, metrics)
            except ValueError:
                print(
                    "Hybrid workflow:",
                    metrics.get("workflow_status"),
                    metrics.get("workflow_errors"),
                )
                print(
                    "Call records:",
                    [
                        (c["role"], c.get("error_code"), c.get("tokens"))
                        for c in provider.calls
                    ],
                )
                raise
            evidence["refyn_hybrid"] = {
                **metrics,
                "latency_s": time.perf_counter() - start,
            }
            for arm, output in (
                ("direct_llm", candidate.encode("utf8")),
                ("refyn_hybrid", generated),
            ):
                evidence[arm]["syntax"] = syntax_check(output, "subject.py", root)
                evidence[arm]["changed"] = output != source
            Path("gemini-smoke-evidence.json").write_text(
                json.dumps(
                    {"model": provider.model, "runtime": "pending", "arms": evidence},
                    indent=2,
                ),
                encoding="utf8",
            )
            if not all(
                arm["syntax"]["compiled"] and arm["changed"]
                for arm in evidence.values()
            ):
                raise SystemExit(
                    "Live candidate generation did not satisfy the static smoke checks"
                )
    finally:
        provider.client.close()


if __name__ == "__main__":
    if not os.getenv("GEMINI_API_KEY"):
        raise SystemExit("Configure GEMINI_API_KEY for the live check")
    main()
