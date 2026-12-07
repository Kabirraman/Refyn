"""Generate a non-authorizing review registry draft from a measured benchmark."""

import argparse
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from benchmarks.run import ROOT, SUITES, digest
from backend.refyn.ingestion import snapshot_digest
from backend.refyn.verification import bundle_digest


def records(data):
    fixtures = {p.name: p for p in (ROOT / "fixtures").iterdir() if p.is_dir()}
    result = {}
    for row in data["rows"]:
        fixture = fixtures[row["fixture"]]
        original = (fixture / "subject.py").read_bytes()
        if digest(original) != row["source_sha256"]:
            raise ValueError("Original fixture hash mismatch")
        original_hash = snapshot_digest({"subject.py": original})
        uri = "urn:refyn:benchmark:" + fixture.name
        revisions = [("3.10", original)]
        for candidate in [row, *row.get("repair_attempts", [])]:
            if candidate.get("candidate_source") is not None:
                source = candidate["candidate_source"].encode()
                if digest(source) != candidate["candidate_sha256"]:
                    raise ValueError("Candidate hash mismatch")
                revisions.append(("3.12", source))
        for runtime, source in revisions:
            tree = {"subject.py": source}
            revision_hash = snapshot_digest(tree)
            for suite in SUITES:
                name = f"test_{suite}.py"
                test = (fixture / name).read_bytes()
                if digest(test) != row["tests"][name]:
                    raise ValueError("Frozen test hash mismatch")
                bundle = bundle_digest(tree, {name: test})
                result[(uri, runtime, revision_hash, bundle)] = dict(
                    project_id=str(uuid5(NAMESPACE_URL, uri)),
                    owner="benchmark",
                    repository_url=uri,
                    original_hash=original_hash,
                    revision_hash=revision_hash,
                    bundle_hash=bundle,
                    runtime=runtime,
                    reviewed_by="",
                    project_owned=False,
                    manually_reviewed=False,
                )
    return list(result.values())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw_json", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    draft = records(json.loads(args.raw_json.read_bytes()))
    with args.output.open("x", encoding="utf8") as file:
        json.dump(draft, file, indent=2)
    print(f"Wrote {len(draft)} review entries with approval disabled.")
