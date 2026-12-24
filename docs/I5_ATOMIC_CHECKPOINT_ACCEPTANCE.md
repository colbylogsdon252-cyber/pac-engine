# I5 — Atomic Checkpoint Durability: Scoped Acceptance Record

**Record date:** 2026-12-23  
**Objective:** Replace truncate-and-rewrite checkpoint publication with an atomic replacement procedure, then test interruption and recovery.  
**Classification:** IMPLEMENTED — VERIFIED for the three scoped fault-injection tests; **not canonicalized**.  
**Evidence provenance:** Operator-supplied Codespaces terminal screenshots reviewed in conversation; source and test file independently inspected via the GitHub repository connector. The screenshot is not a GitHub Actions attestation.

## Exact tested revision and environment

- Repository: `colbylogsdon252-cyber/pac-engine`.
- Existing remote branch: `i5-5-isolated-corrections`.
- Tested branch tip after successful fast-forward: `e247b606655abee991a409a3363e767dddba7b35`.
- Codespaces working directory: `/workspaces/pac-engine`, activated Python virtual environment.
- The operator's screenshot shows a fast-forward from `6bc94fa` to `e247b60` and the creation of `tests/test_i5_atomic_checkpoint.py`.
- The operator subsequently executed the test-discovery command below, with the three individual tests reported `ok`.

## Command and observed acceptance results

```bash
python3 -B -m unittest discover -s tests -p 'test_i5_atomic_checkpoint.py' -v
```

| Test | Injected condition / assertion | Observed |
| --- | --- | --- |
| `test_interrupted_replace_preserves_previous_valid_snapshot` | Inject `InterruptedError` at `os.replace`; original checkpoint bytes unchanged; temporary candidate removed; subsequent checkpoint publishes valid updated JSON. | `ok` |
| `test_post_replace_directory_sync_failure_preserves_complete_json` | Inject `OSError` at directory `fsync` after replacement; resulting file parses as complete JSON; subsequent checkpoint succeeds. | `ok` |
| `test_existing_output_is_not_overwritten_by_harness` | Launch CLI against an existing output file; require nonzero exit and unchanged historical JSON. | `ok` |

**Terminal summary:** `Ran 3 tests in 0.089s`; `OK`. No individual assertion failures were shown.

## Implementation inspected

`experiments/i5/harness.py` serializes the entire checkpoint with `json.dumps(..., sort_keys=True, allow_nan=False)`, writes a temporary file in the destination directory, flushes and `fsync`s that file, publishes via `os.replace`, and then `fsync`s the parent directory. On a failure before replacement, it removes the unpublished temporary candidate. CLI output reservation uses exclusive creation to refuse overwriting a pre-existing evidence file.

The previously observed `ModuleNotFoundError` arose before the updated branch checkout and from an import-style test invocation. After the fast-forward and use of `unittest discover`, all three tests ran successfully. That initial discovery error is **not** an implementation test failure.

## Related evidence — preserved, not reinterpreted

The branch also contains `evidence/i5/I5_ACCEPTANCE_EVIDENCE_EXPORT.json`, a previously exported 45,464-byte I5 normal-run artifact. Its earlier operator-reported SHA-256 is `1c871f52070e58e98654e8b3a832c774b29ef560b4a9a52eca3a7e8c25938304`. That artifact predates this atomic-checkpoint test and **does not** attest to these three new fault-injection results. No prior evidence file was modified by this documentation action.

## Remaining limitations and authorization boundaries

1. These are deterministic Python mock-based fault injections. They do not demonstrate power-loss recovery, kernel panic, disk write-cache behavior, all filesystem implementations, or cross-host durability.
2. The post-replace directory-`fsync` failure test proves that the visible file remains parseable in the tested process. It does **not** prove the new directory entry survives an actual system crash after that failure.
3. Atomic replacement presumes source temporary file and destination share a filesystem with appropriate `os.replace` semantics. Operational storage guarantees have not been independently certified.
4. The current CLI initially reserves the destination via exclusive creation before atomic subsequent checkpoint publication. This record does not establish that initial reservation itself is crash-atomic JSON.
5. This acceptance is scoped to checkpoint durability behavior; it does not rerun the complete I5 50-record cross-client harness, broader engine regression, live transport, deployment controls, or production integration acceptance.
6. `execution_authority` remains false. No protected execution, production deployment, architectural expansion, or canonicalization is authorized or implied.
7. The terminal screenshot provides operator-observed test output; an independently retrieved CI run tied to this exact revision has not been supplied for this specific three-test command.

## Disposition

**IMPLEMENTED — VERIFIED (bounded acceptance).** Preserve outstanding integration and durability qualifications. Further regression, operational crash testing, or canonicalization requires separately scoped authorization and evidence.

## 2026-12-23 — Bounded independent acceptance continuation (pre-correction record)

Operator-supplied Codespaces screenshots show the branch at `43154c13aec31ba5a457582c6624e46a27a72285`, with `git status --short` empty after byte-for-byte comparison (`cmp -s`, exit 0) and removal of an untracked root-level duplicate of the committed evidence JSON. No committed historical evidence was deleted.

- `python3 -B -m unittest discover -s tests -p 'test_i5_atomic_checkpoint.py' -v`: three tests `ok`, `Ran 3 tests in 0.123s`, `OK` (screenshot-attested repeat).
- `python3 -B -m unittest discover -s tests -p 'test_i5_5_corrections.py' -v`: four tests `ok`, `Ran 4 tests in 0.002s`, `OK` (screenshot-attested).
- `python3 -B experiments/i5/harness.py --output /workspaces/pac-i5-evidence/independent-acceptance-v2.json`: **failed before case execution** with `RuntimeError: baseline changed` in `identity()` (line 26); stderr reports `complete=false`, `required_pass=false`, `execution_authority=false`, `failure_type=RuntimeError`. The resulting external file is a failed-attempt artifact; its raw bytes have not been independently inspected and must not be counted as acceptance evidence.

Independent connector inspection of `experiments/i5/harness.py` at the exact revision found the pinned baseline `57823151fb388190aa5fa998d9593e8fa63e9628` and a narrow changed-path allowlist. A connector comparison from that baseline to `43154c13aec31ba5a457582c6624e46a27a72285` confirms two approved committed additions were omitted from the allowlist: `docs/I5_ATOMIC_CHECKPOINT_ACCEPTANCE.md` and `evidence/i5/I5_ACCEPTANCE_EVIDENCE_EXPORT.json`. The frozen contract file is not in the changed-path list. This explains the guard failure; it does **not** demonstrate a successful acceptance run.

**Correction authorized:** admit only those two exact paths into the existing baseline changed-path guard; retain the baseline SHA, clean-tree gate, frozen-contract digest computation, and default rejection of other changed paths. Prove an unrelated changed path still rejects, then rerun independent acceptance. This record precedes that correction and does not pre-certify its result. No protected execution or canonicalization is authorized. Existing storage, production, transport, and broader integration limitations remain open.

## 2026-12-23 — Independent verification of preserved raw I5 V3 evidence

**Objective:** Preserve the unmodified V3 artifact on the existing remote branch, independently inspect it, then record bounded acceptance. **Classification: IMPLEMENTED — VERIFIED for this evidence-preservation and local-loopback conformance scope; canonicalization pending.** This section supplements, rather than rewrites, the earlier historical records.

- Remote branch: `i5-5-isolated-corrections`; operator screenshot shows a successful push of evidence-only commit `7a081b2` following a single-file staged diff. Independently fetched repository path: [`evidence/i5/independent-acceptance-v3.json`](../evidence/i5/independent-acceptance-v3.json). GitHub content blob SHA: `42c8d3b0f7a9ed3327ef83d128451e2a4e7277f8`.
- Independent SHA-256 of the fetched **raw JSON bytes**: `9b0e094489c6ba2c56dc10cafb9072b84dd4e0d3f7a12849287226e99175b219`; equals the operator's pre-copy SHA-256. Operator's `cmp -s` returned 0 before staging. The JSON was fetched back from GitHub, not assessed solely from a terminal summary.
- Embedded tested engine revision: `1d4cf4abe972a63b8667b1968871878e0e4efad6`; pinned baseline: `57823151fb388190aa5fa998d9593e8fa63e9628`. Independently fetched `contracts/pac_frozen_contract_v1.json` **at the embedded tested revision** and recomputed SHA-256 `6216fd85af2f49dfc33cc6eb15bf7ad4a7b6953240c5885d48e035e5e5f27f33`, equal to the embedded digest. These establish source-file identity at that revision, not a remote runtime attestation.
- Independently parsed all **50** records: **25 Python + 25 Node.js**, **50 distinct client/case identities**, **50 explicit `pass: true`**, **0 failed or missing pass outcomes**. All specified expected HTTP statuses equal their observations. Six permitted state transitions per client return 200 and `valid: true`; schema/nested payloads 422, temporal expiry/future/state-identity mismatches 400, invalid transitions 409, compound invalid input 400, boolean timestamp invalidation 400, malformed states 409, malformed/non-object requests 422, repeated valid request 200, and discovery 200. Both clients report missing/wrong bearer as 401, missing server configuration as 503, and stopped server as `transport: unavailable` with null status. Recorded canonical negative cases have `valid: false`.
- Top-level flags independently inspected: `complete: true`, `required_pass: true`, `execution_authority: false`; scope `local-loopback-validation-only`. The evidence records no protected execution approval.
- Recorded environment: Python 3.12.3, Node v24.14.0, FastAPI 0.136.1, Pydantic 2.13.3, Uvicorn 0.46.0. The individual cases are actual recorded observations; this review does not independently rerun the harness.

**Limitations and hold points:** This proves bounded, locally recorded HTTP conformance, not production ingress, trusted semantic discovery, live provider behavior, global Portal absence, independent deployed runtime identity, complete engine regression, power-loss durability, or canonicalization. The V3 harness ran at `1d4cf4a...`; its subsequent evidence-only commit changes the branch tree, and the current baseline changed-path allowlist may reject another run at that newer tip. Do not reinterpret that expected guard rejection as a V3 failure or silently broaden the allowlist. Previous failed V2 pre-execution evidence remains failed and separate. The original three atomic-checkpoint and four correction tests retain their earlier screenshot-attested scope. No architecture, contract, authorization, or protected execution changes were made by this record.

**Disposition:** Raw V3 evidence remotely preserved and independently integrity-checked; **50/50 bounded records VERIFIED**; `execution_authority=false`; permanent acceptance documentation updated without changing historical outcomes. No canonicalization or production deployment authorized.
