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
