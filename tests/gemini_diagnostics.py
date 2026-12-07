"""Opt-in live wire checks against only the public legacy-python-demo source."""

import json
import os
from pathlib import Path
import tempfile

from google.genai import errors, types

from backend.refyn.agent_contracts import Patch, Plan, Recommendations, TestBundle
from backend.refyn.agents import Workflow
from backend.refyn.gemini import Gemini, WorkflowError, wire_schema
from backend.refyn.intelligence import analyze
from backend.refyn.repository import fetch_sources
from backend.refyn.scanners import scan_python


class CaptureAnalysis:
    calls = []

    def ask(self, role, instruction, payload, schema):
        self.request = (role, instruction, payload, schema)
        return schema(items=[])


def run_case(label, operation):
    try:
        result = operation()
        print(label, "OK", type(result).__name__, flush=True)
    except (errors.APIError, WorkflowError) as error:
        cause = error.__cause__ or error
        message = getattr(cause, "message", "") or ""
        # Print only recognized provider phrases, never the raw response.
        safe_phrases = (
            "high demand",
            "unavailable",
            "internal error",
            "deadline exceeded",
            "not found",
            "invalid argument",
            "quota",
            "overloaded",
            "unsupported",
            "too complex",
            "invalid json",
        )
        summary = [phrase for phrase in safe_phrases if phrase in message.lower()]
        print(
            label,
            type(cause).__name__,
            getattr(cause, "code", None),
            getattr(cause, "status", None),
            summary,
            flush=True,
        )


def main():
    client = Gemini()
    client.max_attempts = 1
    client.fallback = None
    os.environ["REFYN_APPROVED_REPOS"] = "kabirraman/legacy-python-demo"
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        _commit, _manifest, sources = fetch_sources(
            "https://github.com/kabirraman/legacy-python-demo", root
        )
        file = "legacy_utils.py"
        source = sources[file]
        analysis = {
            file: {
                "language": "python",
                "analysis": analyze(file, source).model_dump(),
                "scan": scan_python(file, source).model_dump(),
            }
        }
        capture = CaptureAnalysis()
        Workflow(
            capture, lambda: {file: source}, analysis, root, lambda *_: None
        ).analysis_agent({})
        _, _, payload, _ = capture.request
        print(
            "Model",
            client.model,
            "timeout seconds",
            client.timeout,
            "analysis evidence items",
            len(payload["evidence"]),
            flush=True,
        )
        try:
            run_case(
                "standalone minimal",
                lambda: client.client.models.generate_content(
                    model=client.model, contents="Reply with exactly OK."
                ),
            )
            run_case("exact analysis", lambda: client.ask(*capture.request))
            run_case(
                "analysis without per-call timeout override",
                lambda: client.client.models.generate_content(
                    model=client.model,
                    contents=json.dumps(payload),
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_json_schema=wire_schema(Recommendations),
                    ),
                ),
            )
            for role, prompt, schema in (
                ("analysis_shape", "Return an empty items array.", Recommendations),
                ("planning_shape", "Return an empty tasks array.", Plan),
                (
                    "test_engineering_shape",
                    "Return one unit case with a valid test function in the source field.",
                    TestBundle,
                ),
                ("transformation_shape", "Return an empty edits array.", Patch),
            ):
                run_case(role, lambda: client.ask(role, prompt, {}, schema))
        finally:
            client.client.close()


if __name__ == "__main__":
    main()
