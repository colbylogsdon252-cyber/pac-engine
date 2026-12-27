# I5.8 — Revision-Pinned Read-Only Verifier: Bounded Acceptance Record

Status: IMPLEMENTED — VERIFIED (bounded observed functional acceptance); canonicalization NOT authorized.
Record basis: operator-provided Codespaces terminal screenshots reviewed in conversation on 2026-12-26; independently retrieved verifier source and commit metadata through GitHub connector.
This document is a historical observation record, **not** a machine-generated execution log, independent re-execution, full regression certificate, or authorization to execute protected actions.

## Immutable identities

- Repository: `colbylogsdon252-cyber/pac-engine`
- Existing experimental branch: `i5-5-isolated-corrections`
- Verifier implementation commit: `6c2419b45c23b18108d4849ec11ffeb95f450e51`
- Verifier path: `experiments/i5/revision_pinned_verifier.py`
- Verifier Git blob SHA-1 (independently retrieved): `97fd25dc88ef687ed654f16a7f39f9242260310a`
- Tested historical source commit: `a1a9f7c300a9f9ba0d8d5e079c7007bdebc71de4`
- Source Git tree SHA-1: `6d53f31843e6f58574a28ec794d2bc88677876d4` (operator Codespaces `git rev-parse` output)
- Frozen contract SHA-256: `6216fd85af2f49dfc33cc6eb15bf7ad4a7b6953240c5885d48e035e5e5f27f33`
- I5.7 evidence publication commit: `00051f29c3536d62abfb79526858f291b81af45d`
- I5.7 artifact: `evidence/i5/independent-acceptance-i57.json`
- I5.7 artifact SHA-256, independently verified in preceding I5.7 review and reported by the positive verifier execution: `0ed0e9dd8113416c9e86f1ab84a0924b83a2bf4edba50321b9d552ea57107b66`
- Historical baseline: `57823151fb388190aa5fa998d9593e8fa63e9628`

## Observed Codespaces execution outcomes

The following results are transcribed from user-provided terminal screenshots, **not independently executed by the reviewer**.

| ID | Test | Method | Observed outcome | Result |
| --- | --- | --- | --- | --- |
| P1 | Correct pinned source, tree, contract, and publication | Real Git/Python verifier execution | `verified:true`; 50 records (25 Python, 25 Node); `execution_authority:false`; expected identities and artifact digest | PASS |
| N1 | Wrong source commit with original expected tree | Real Git/Python verifier execution | `source tree mismatch`; `verified:false`; `execution_authority:false` | PASS |
| N2 | Incorrect expected contract SHA-256 | Real Git/Python verifier execution | `frozen contract digest mismatch`; `verified:false`; `execution_authority:false` | PASS |
| N3 | Dirty working tree | Python mock of Git status; no actual dirty checkout | `clean checkout required`; test assertion printed PASS | PASS — mocked |
| N4 | Malformed evidence JSON | Python mock of `git show` evidence bytes | `invalid published JSON`; test assertion printed PASS | PASS — mocked |
| N5 | A record with `pass:false` | Python mock of `git show` with one in-memory modified record | `failed or malformed record at index 0`; test assertion printed PASS | PASS — mocked |
| N6 | Publication commit predates source | Real Git/Python verifier execution | `publication is not descended from source`; `verified:false`; `execution_authority:false` | PASS |
| R1 | Existing I5.5 CLI exception failure path | Existing Python unittest | 1 test, OK | PASS — related regression only |

Operator screenshot also showed `git status --porcelain --untracked-files=all` with no output before the synchronization, and a successful `git pull --ff-only` from `00051f2` to `6c2419b`. Clean status after all test invocations was not separately attested.

## Verification boundaries and limitations

1. P1 verifies *recorded evidence* and its pinned identities; it does not rerun the original Python/Node HTTP acceptance cases.
2. N3–N5 used process-local mocks. They establish rejection logic under injected responses, not actual dirty-checkout mutation, damaged Git objects, or on-disk artifact corruption.
3. Source-tree SHA was read from the operator's Git checkout. The reviewer did not independently fetch the Git tree object via a tree API.
4. The verifier's expected source/tree/contract values are command arguments, not an independently signed trusted policy. Their authenticity and approval must be established out-of-band; passing the verifier alone cannot prove authorization of arbitrary supplied identities.
5. The current verifier checks the expected number of records, client distribution, uniqueness, pass flags, status and selected validity fields. It does **not** establish a separately pinned, exhaustive mandatory case-ID manifest; 50 internally consistent records could omit a required case and replace it with another unique case. Therefore exhaustive case-set acceptance is NOT established.
6. The verifier checks source-to-publication ancestry but does not prove that intervening commits contain only evidence changes. It checks artifact identity fields but does not cryptographically authenticate the publication author's authority or signature.
7. No automated CI job or durable machine-generated transcript was established for this acceptance; the evidence for N1–N6 and R1 remains operator screenshot testimony recorded here. This document makes those observations durable but does not transform them into independent execution.
8. No protected execution, production ingress, full current-tip regression, crash durability, legal authority, or canonicalization claim is made.
9. The existing `experiments/i5/harness.py`, PAC Engine enforcement logic, frozen contract, and historical I5.7 evidence are not changed by this record.

## Acceptance disposition

**IMPLEMENTED — VERIFIED (bounded observed functional acceptance)** for the separate read-only revision-pinned verifier against the specified I5.7 artifact and six observed negative conditions.

**HELD:** independent executable test-suite attestation; exhaustive mandatory-case manifest verification; trusted policy pinning; stronger publication provenance/content restrictions; full regression; current-tip acceptance; canonicalization and production deployment.

The verifier is not an execution-authority issuer. Its successful result reports `execution_authority:false`; failures reject verification. This acceptance record confers no execution, legal, or composed authorization.
