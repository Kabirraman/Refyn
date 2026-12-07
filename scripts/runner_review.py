"""Check an existing saved revision and write a non-authorizing runner review draft."""

import argparse
import json
from pathlib import Path
from uuid import UUID

from sqlalchemy import select

from backend.refyn.agent_service import load_snapshot
from backend.refyn.agents import read_tree
from backend.refyn.api import agent_runs, imports, jobs, projects
from backend.refyn.database import configured_engine
from backend.refyn.gemini import WorkflowError
from backend.refyn.ingestion import snapshot_digest
from backend.refyn.verification import bundle_digest, is_test_path
from backend.refyn.worker import workspace


def review_draft(db, job_id, root, *, package_path=None):
    record = db.execute(
        select(
            jobs,
            projects.c.owner_id,
            projects.c.repository_url,
            imports.c.complete_hash,
            agent_runs.c.checkpoints,
        )
        .select_from(
            jobs.join(agent_runs)
            .join(projects)
            .join(imports, imports.c.project_id == projects.c.id)
        )
        .where(jobs.c.id == job_id, projects.c.deleted_at.is_(None))
    ).one_or_none()
    if record is None:
        raise WorkflowError("saved_job_missing")
    state = (record.checkpoints or [{}])[-1]
    attempt = record.attempts
    original_hash = record.complete_hash
    if (
        not original_hash
        or attempt not in {1, 2, 3}
        or state.get("job_id") != str(job_id)
        or state.get("project_id") != str(record.project_id)
        or state.get("original_hash") != original_hash
    ):
        raise WorkflowError("snapshot_identity_mismatch")
    original_dir = root / str(record.project_id)
    home = root / "agent-runs" / str(job_id)
    candidate_dir = home / f"candidate-{attempt}"
    tests_dir = home / "generated-tests"
    if home.resolve() != home:
        raise WorkflowError("snapshot_link")
    original = load_snapshot(original_dir, original_hash)
    candidate, tests = read_tree(candidate_dir), read_tree(tests_dir)
    candidate_hash = snapshot_digest(candidate)
    frozen_hash = bundle_digest(original, tests)
    changed = {p for p in original if original[p] != candidate.get(p)}
    planned = {task["path"] for task in state.get("plan", [])}
    if (
        candidate.keys() != original.keys()
        or not changed
        or not changed <= planned
        or any(not p.endswith(".py") or is_test_path(p) for p in changed)
        or candidate_hash != state.get("candidate")
        or state.get("revision_id") != f"{attempt}-{candidate_hash}"
    ):
        raise WorkflowError("revision_integrity_failure")
    if frozen_hash != state.get("test_hash") or frozen_hash != bundle_digest(
        candidate, tests
    ):
        raise WorkflowError("test_integrity_failure")
    if package_path is not None:
        from backend.refyn.actions_evidence import (
            Subject,
            decode_package,
            encode_package,
        )

        if record.status not in {"VERIFICATION_PENDING", "LOCAL_DEVELOPMENT_PASSED"}:
            raise WorkflowError("job_not_pending_verification")
        subject = Subject(
            job_id=str(job_id),
            project_id=str(record.project_id),
            owner=record.owner_id,
            repository_url=record.repository_url,
            original_hash=original_hash,
            revision_id=state["revision_id"],
            bundle_hash=frozen_hash,
        )
        package = encode_package(subject, original, candidate, tests)
        decode_package(package)
        with package_path.open("xb") as file:
            file.write(package)
    reviews = [
        dict(
            project_id=str(record.project_id),
            owner=record.owner_id,
            repository_url=record.repository_url,
            original_hash=original_hash,
            revision_hash=revision,
            bundle_hash=frozen_hash,
            runtime=runtime,
            reviewed_by="",
            project_owned=False,
            manually_reviewed=False,
        )
        for runtime, revision in (("3.10", original_hash), ("3.12", candidate_hash))
    ]
    return reviews, {
        "job": str(job_id),
        "status": record.status,
        "original": str(original_dir),
        "candidate": str(candidate_dir),
        "generated_tests": str(tests_dir),
        "revision_id": state["revision_id"],
        "original_sha256": original_hash,
        "bundle_sha256": frozen_hash,
        "generated_test_files": len(tests),
        "changed_files": sorted(changed),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job_id", type=UUID)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--actions-package",
        type=Path,
        help="Write a private, bounded GitHub Actions package",
    )
    args = parser.parse_args()
    engine = configured_engine()
    try:
        with engine.connect() as db:
            reviews, evidence = review_draft(
                db, args.job_id, workspace(), package_path=args.actions_package
            )
    finally:
        engine.dispose()
    with args.output.open("x", encoding="utf8") as file:
        json.dump(reviews, file, indent=2)
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    main()
