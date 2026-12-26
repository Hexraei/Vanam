"""Add TEST-ONLY model records to the e2e project: python seed_model_checks.py <project> <images>

*** Invented: no such models exist and nothing was measured. The comparison uses made-up labels and
*** the package folder does not exist, so an activation must be refused by the real server.
Leaves events, reviews and imports alone, so other browser tests are not affected.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from vanam.benchmark import benchmark
from vanam.model_control import _metrics, register_candidate
from vanam.project import open_project
from vanam.timeutil import now_utc
from vanam.users import add_user

N = 500


def main(root: Path, images: Path) -> None:
    p = open_project(root)
    try:
        done = p.conn.execute("SELECT id FROM candidate_model WHERE package_name='e2e-candidate-b'"
                              ).fetchone()
        if done is not None:  # Playwright runs this again after a failed test
            print(done["id"])
            return
        add_user(p, "officer", "range_officer", "e2e-only-officer-password-1", actor="e2e")
        base, weak, good = (register_candidate(
            p, name=f"e2e-{name}", version="1", role="classifier", weights_sha256=digit * 64,
            licence_chain_ok=True)
            for name, digit in (("current", "a"), ("candidate-a", "c"), ("candidate-b", "b")))
        truth = {i: ({"Axis axis" if i % 2 else "Rusa unicolor"}, "1", i) for i in range(N)}

        def metrics(right: int) -> dict:
            return _metrics(truth, {i: sorted(v[0]) if i < right else ["Sus scrofa"]
                                    for i, v in truth.items()})

        with p.conn:
            for cid, right, passed in ((good, 474, 1), (weak, 460, 0)):
                evidence = {"active": metrics(465), "candidate": metrics(right),
                            "targets": {"min_accuracy": 0.9, "max_regression": 0.0},
                            "prediction_sets": [{"id": 0}, {"id": 0}], "frozen_items": {}}
                p.conn.execute(
                    "INSERT INTO evaluation_result(candidate_id,compared_to_candidate_id,test_set,"
                    "metrics_json,passed,evaluated_at) VALUES (?,?,'frozen',?,?,?)",
                    (cid, base, json.dumps(evidence), passed, now_utc()))
                p.conn.execute("INSERT INTO app_setting(key,value) VALUES (?,?)",
                               (f"candidate_path:{cid}", str(root / "no-such-package")))
        benchmark(p, images, limit=3)  # real timing of the mock models
        print(good)
    finally:
        p.close()


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
