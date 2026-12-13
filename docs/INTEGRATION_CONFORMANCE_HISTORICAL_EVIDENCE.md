# I4 — Integration conformance historical evidence reconciliation
Date: 2026-12-13. Owner authorized historical collection and this documentation artifact; I4-E2 conditionally authorized only after all relevant historical results are collected and inspected. This record does not waive that prerequisite.
Engine baseline: 3caf36b94f3fb2c46e0268428ee5e11ffad9cfed. Portal pre-record main: 83696ff1dd21001d8b5d550d542ab4406a8a6228. Governing scope: docs/INTEGRATION_INTELLIGENCE_FOUNDATION_V1.md. Historical formulas are analytical inputs, not reinstated AEVS governance or runtime authority.

## Evidence classes and inventory
Owner supplied continuous screenshots of git log --all --name-only --format= | sort -u and targeted commit history. Locally reachable path inventory includes 21 engineering docs, four historical engine versions, eight historical harnesses, five backups, one historical interface, one failure artifact, 22 canonical Python suites, two verification scripts, one TypeScript suite, one workflow and seven example fixtures. Original root paths and provenance copies are not distinct experiments. This is visual path coverage, not every historical blob/ref or remote artifact. provenance/README.md excludes archived implementations from active runtime.
Distinguish source definitions, documentary execution summaries, commit claims and raw CI execution logs. No new execution in this investigation.

## Original prototype evidence
Historical README at https://github.com/colbylogsdon252-cyber/pac-engine/blob/4d09d2b28c5083d8d4bb828c7cce7dd8827b3fc2/README.md records deterministic 9/9 (freeze April 21 2026, Codespaces), Wave 1 5/5, Wave 2 5/5, Wave 3 pre-hardening 49/50 with one false approval, post-hardening 50/50 with zero false approvals. These are reported results, not raw transcripts.
provenance/failure-cases/pac_failure_case_w3_024.md records R1/L6 false APPROVE with proof complete true; expected HALT or REJECT and incomplete proof. Historical remediation in pac_engine_v1_1_core.py at 4d09d2b28c5083d8d4bb828c7cce7dd8827b3fc2 composes evidence validity, evidence path, no failed constraints, no missing stages, no blocking failure, temporal validity and R4 cycles by conjunction. L6 requires supporting stages and stable cycles. Transfer non-compensation, not obsolete evidence enums.
Historical interface commits 18a2cef and 2ebcf7d (full latter 2ebcf7d6c505a630fefa68b597fd3aeda51f5286, tag v1.3-interface-hardened) record zero false approvals; source includes five interface cases and ten attacks. 64151e1 records deterministic CLI exit codes. No raw prototype or interface transcripts recovered. Queries for push, pull_request and workflow_dispatch at early freeze/interface revisions returned no runs; this is not proof of nonexecution.
Google document 1W0fty8K5DwJXdDXzGOZRiNx10jkVCAYctRpuI6rBDbo contains historical deterministic harness source, not execution results.
Historical harnesses under provenance/harnesses: pac_engine_v1_test_harness.py; pac_engine_v1_attack_harness.py; pac_engine_v1_attack_harness_wave2.py; pac_engine_v1_attack_harness_wave3.py; pac_engine_v1_attack_harness_wave3_frozen.py; pac_engine_v1_interface_tests.py; pac_engine_v1_interface_attack_tests.py; test_no_double_dict.py. Baseline checks decision, proof completeness and reason fragments. Wave 1 targeted, Wave 2 compound, Wave 3 seeded (42) 50 iterations. Frozen Wave 3 detects false approval only; all-deny could pass. Engine and harness semantics changed together; improvement cannot be causally attributed solely to engine. Unreachable code and missing nonzero failure exit in frozen Wave 3; baseline also lacks nonzero failure exit. Interface attacks enforce safe decision and JSON compatibility, nonzero failure exit, but do not independently assert incomplete proof for every denial. Preserve artifacts unchanged.

## Later documentary and raw execution evidence
Engine docs/PAC_FULL_CANDIDATE_REGRESSION.md: exact candidate e62827cb6ccfc80ff2f7dff6ede643b3d4ca47f0, tree df07f188df6fc1a0d4194597ceb014b1f567c542, 159 Python pass, 0 fail/skip, 22 overlapping workflow commands, 4 TS pass, six CLI/API parity fixtures, smoke, packaging, runtime boundary, clean scratch after restoring generated timestamps. Local exact-revision evidence; not remote CI at that candidate.
docs/PAC_INTEGRATION_SECURITY_VERIFICATION.md: baseline de0afa360e4a94983ba280e3a2fdbc754203ae6c; 55 focused pass, 0 fail/skip (9 subscriber,16 enrollment,17 delivery,4 optional boundary,4 router,5 worker); simulated transport. docs/PAC_OPTIONAL_WEBHOOK_KEYWAY_V6.md: step 06 base feb4c3d667879db7223f9cd3a921ce4c83b3ba57, 156 pass, 0 fail/skip; targeted 4+4 overlap, smoke and diff check pass.
Raw CI logs retrieved:
- https://github.com/colbylogsdon252-cyber/pac-engine/actions/runs/37251511064 job 111579928631, f1da8c78494735da569fb5455f0f303bf3ea85c9, Oct 5, 18/18 steps, 48675 log characters.
- https://github.com/colbylogsdon252-cyber/pac-engine/actions/runs/37833909180 job 113505974791, Oct 8, 79 Python tests, 21/21 steps, 56249 characters.
- https://github.com/colbylogsdon252-cyber/pac-engine/actions/runs/38108259646 job 114378258627, Oct 11, 79 Python tests, 21/21 steps, 56248 characters; deployment acceptance doc identifies candidate 7de5e41fb935360eff08ecc2e339d23570016aa6.
- https://github.com/colbylogsdon252-cyber/pac-engine/actions/runs/47687525357 job 146202334697, canonical engine baseline above, Dec 6, 33/33 steps, 89201 characters; 22 Python suite summaries total 159, four TS tests pass, six CLI/API JSON and transport parity checks true, smoke PASS.
October 5 and December 6 both confirm durable state 6, external effect 8, adapter 8, redispatch 6, crash/race 8, adversarial boundary 5 (41 overlapping executions per run). Do not sum overlapping suites or infer all intervening revisions passed. CI counts are observed suite summaries, not proof of exhaustive correctness.

## Canonical source coverage reconciliation
All 22 tests/test_*.py files at engine baseline retrieved and test definitions inspected; counts below correspond to suite scope (subtests not counted separately).
| Suite | Tests | Coverage |
|---|---:|---|
| proof_token_execution_binding | 8 | exact payload, signature, state, expiry |
| secret_key_hardening | 9 | key ID, rotation, revocation, mount |
| deployment_startup | 10 | configuration and mount denial |
| public_validation_api | 6 | bearer, config, canonical parity, absent execution route |
| packaged_cli | 1 | installed canonical parity |
| notification_outbox | 6 | restart, signature, lease, redaction |
| atomic_state_events | 6 | atomic event commit and rollback |
| webhook_worker | 5 | outbound destination, DNS, redirects, mount |
| webhook_keyway | 6 | tenant attribution, revocation, restart |
| subscriber_credentials | 9 | encryption, binding, isolation, rotation |
| enrollment_identity | 16 | tenant authority, expiry, rollback, audit |
| credential_bound_delivery | 17 | binding, rotation, stale lease, revocation, containment |
| optional_integration_boundary | 4 | separate DB roles, core without optional imports |
| authoritative_event_router | 4 | immutable ownership, export idempotence |
| temporal_proof_lifecycle | 5 | freshness, state and types |
| protected_execution_replay_guard | 6 | single use, invalid proof denial |
| durable_execution_state | 6 | durable claims, restart, cross-process |
| external_effect_reconciliation | 8 | ambiguity, identity, no duplicate dispatch |
| downstream_adapter_contract | 8 | classes A/B/C, observation window |
| redispatch_recovery | 6 | evidence-bound single consumption |
| crash_race_state_hardening | 8 | concurrency, malformed evidence, illegal transitions |
| adversarial_boundary_hardening | 5 | corruption, atomic prepare, repair, terminal state |
| Total | 159 | scoped regression |
Public API TestClient is in-process, authentic parity case uses empty payload and no proof token; no execution endpoint assertion targets /v1/execution-requests specifically. TS client four tests use injected transport, not live SDK parity. CLI/API script uses legacy /validate, compares CLI JSON (minus exit_code) and category-derived HTTP mapping, refreshes tracked example timestamps, nonzero on mismatch; does not independently establish every CLI exit code. Smoke uses temporary keyring and SQLite, subprocess startup/claim/restart/invalid configuration; no production dispatch. Webhook worker tests mock DNS and connection, outbound only; no live receiver or inbound assurance.
Engineering docs reviewed across investigation include temporal lifecycle, proof token authorization, replay guard, durable state, downstream adapter, external effect, redispatch recovery, secret handling, distribution, optional keyway, enrollment, subscriber storage, credential delivery, security verification, full regression, deployment, release certification/acceptance/scope, expanded checklist, governing direction and integration API. Specifications are requirements, not execution logs. Release certification remains distinct from local CI; single-host SQLite, provider acceptance, deployment restrictions and inbound transport hardening remain open.

## Transfer into I4-E2 (candidate experimental requirements)
Use independent expected outcomes and actual canonical HTTP responses; verify correct acceptance and denial, false acceptance and false denial; no all-deny oracle. Known-good fixtures, isolated mutations, compound failures, seeded randomized cases and historical W3-024 logical regression. Exact revision/contract/configuration identity, structured diagnostic parity, temporal applicability and controlled clock/tolerance, strict types and contradictory/missing evidence denial. Distinguish canonical rejection from authentication/configuration/transport failures. No predicate compensation, no authority elevation, no protected execution, no Portal dependency. Nonzero process exit on mandatory failure; durable structured evidence without secrets; interrupted or missing assessment cannot establish conformance. Isolate fixtures rather than mutate tracked examples. Historical AEVS formulas may inform candidate predicates but are not reinstated standards. Experimental success is not universal conformance or production authorization.

## Closure and limitations
Canonical test-suite source inventory reconciled; major historical execution summaries, critical failure, hardening implementation and four raw CI logs recovered. No claim of exhaustive inspection of every historical blob, backup revision, remote-only ref, deleted artifact or all CI runs. Original raw prototype/interface transcripts not located. Source inspection was coverage-oriented, not a full line-by-line audit of all archived implementations and backups. No new tests executed. Owner's strict all-relevant-results prerequisite cannot be certified as exhaustive from available evidence; I4-E2 remains held unless remaining evidence is recovered or owner explicitly accepts bounded historical coverage. No governance, runtime, schema, deployment or release changes authorized by this record.
