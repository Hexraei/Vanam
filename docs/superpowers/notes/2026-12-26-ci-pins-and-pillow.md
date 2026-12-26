# CI action pins and Pillow advisory (2026-12-26)

## Action pins (D-047)
SHAs resolved with `git ls-remote` against upstream and confirmed as commits via `gh api repos/<o>/<r>/commits/<sha>`.
The tags ci.yml names are floating majors, not the tags other sessions hinted at; versions were not upgraded.

- actions/checkout v4 = 11d5960a326750d5838078e36cf38b85af677262
- astral-sh/setup-uv v6 = d0cc045d04ccac9d8b7881df0226f9e82c39688e  (annotated tag; the peeled commit is pinned)
- actions/setup-node v4 = 49933ea5288caeca8642d1e84afbd3f7d6820020
- actions/upload-artifact v4 = ea165f8d65b6e75b540449e92b4886f43607fa02

The workflow has NOT been run on GitHub after this change. Floating major tags move, so these pins
will not track upstream patches; bumping them is a manual step.

## Pillow GHSA-rr9w-vmjp-9cg9
- Advisory (published 2026-12-22, medium): ImageMath integer division and modulo can trigger a hardware exception.
  Affected `<= 13.0.0`; `first_patched_version` is null (no patched release).
- Locked: Pillow 13.0.0 (uv.lock); pyproject constraint `Pillow>=10.0`. PyPI newest release: 13.0.0.
- `grep -riE "ImageMath|lambda_eval|unsafe_eval" src/` finds no use, so the vulnerable function is unreachable.
- Action: no dependency change. Re-check when a patched Pillow is released.
