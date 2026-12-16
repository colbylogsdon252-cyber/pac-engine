# I4-E2.6 — Canonical experimental asset freeze
Owner approval: 2026-12-15, "I4-E2.6 approved". Scope: bounded experimental evidence canonicalization and freeze only.
Canonical asset revision: 2eb53547cc2b6c2038c47db54292c2f13de12e0a. Repository: colbylogsdon252-cyber/pac-engine. Location: experiments/i4_e2/. The exact commit, not the movable branch name, identifies the frozen asset. This record designates that revision CANONICAL—VERIFIED—FROZEN within experimental scope. No main merge, release, runtime integration, branch protection change, or I5 transition.
Engine main verified at 57823151fb388190aa5fa998d9593e8fa63e9628; runtime baseline 3caf36b94f3fb2c46e0268428ee5e11ffad9cfed. Pre-freeze branch comparison: 15 ahead, 0 behind, nine added files all within experiment directory. Acceptance review unchanged. Tested harness 7557d3b4fe568af8314917f64dcd4d7869162861; evidence commit 67bbfef535fbb7f05aee22c7ec1dce62b5d153bb.
## Frozen manifest (Git blob IDs from exact revision)
- README.md: b4a83aef8f694b93a67e9e755487f994f786cd67
- ACCEPTANCE_REVIEW.md: 44a5256625d84a0c3748e4b7fe0f9989e6ed4a09
- adversarial-v1.json: 4c159e1abf5ce681bb3b975e766f89de04c8c7fd
- adversarial-v2.json: aede5f020ad3d0545c9a852de16728c184967986
- adversarial.py: a178f62c43032e4efa73f0be83e64382d1ce6704
- adversarial_v2.py: 9d1fe1fd45ac6606d96d6b39c4494085b628bea2
- harness.py: d50c308f75e4715395ed502f3890cd998e3c0543
- runtime-v4.json: 0d85d80718a10e67af34b8ee3fcf9572f6bb0da0
- test_harness.py: eda7c0f3d611e1515b483226666370e6c0b5f3c2
## Acceptance
Connector readback checked 699 runtime records, 697 unique mandatory records all pass, nine PASS predicates, required_pass true, execution_authority false; adversarial V1 four failures retained, V2 263239 aggregate evaluations zero failures, required_pass true, execution_authority false. Ten unit tests and exit zero supported by operator screenshots and prior acceptance review. No fresh runtime execution or independent external attestation in this operation. Prior SHA256 fingerprints and historical evidence remain in ACCEPTANCE_REVIEW.md. Git blob IDs bind exact stored contents, not external authenticity.
## Preservation and limitations
Retain historical V1/V2 failures, R1 oracle correction, adversarial V1 failure, E2.5 correction and successful V4/V2 reassessment. Historical raw V1 unavailable, V2 not independently recovered, V3 not established; no reconstruction. E2-F01 boolean timestamp and E2-F02 malformed state HTTP 500 remain OPEN. All acceptance review limitations remain applicable, including local consistency only, malformed evidence exceptions, shallow framework diagnostics, no generalized I5 or production conformance. Deployment restrictions and inbound transport hardening remain open. AEVS remains superseded; experimental predicates are not active governance. No execution or legal authority conveyed.
## Freeze boundary
Future changes require separately authorized successor revisions; do not rewrite the frozen commit or historical evidence. Freeze is a documented exact-commit designation, not a technical branch lock or signed tag. This record is stored on the experimental branch alongside the asset; canonical engine main and frozen Portal remain untouched. No further phase authorized.
