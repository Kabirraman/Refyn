"""Run an exact reviewed package in Actions. Upload the signed receipt after this step."""

import argparse
import os
from pathlib import Path

from backend.refyn.actions_evidence import key, run_package, signed
from backend.refyn.agents import test_errors
from backend.refyn.runners import DockerConfig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit(
            "Run this verification in the protected GitHub Actions workflow"
        )
    secret = key()
    config = DockerConfig(
        endpoint="local",
        baseline_image=os.environ["BASELINE_IMAGE"],
        target_image=os.environ["TARGET_IMAGE"],
    )
    package = os.environ.pop("REFYN_ACTIONS_JOB_PACKAGE").strip().encode("ascii")
    evidence = run_package(package, config)
    with args.output.open("xb") as file:
        file.write(signed(evidence, secret))
    subject = evidence.subject
    gates = test_errors(
        evidence.baseline, "3.10", subject.original_hash, subject.bundle_hash
    )
    if evidence.candidate is not None:
        gates.extend(
            test_errors(
                evidence.candidate, "3.12", subject.candidate_hash, subject.bundle_hash
            )
        )
        if set(evidence.baseline.test_ids) != set(evidence.candidate.test_ids):
            gates.append("test_collection_changed")
    if gates or evidence.candidate is None:
        raise SystemExit(
            "Runtime gates failed. Import the signed receipt to inspect the evidence."
        )


if __name__ == "__main__":
    main()
