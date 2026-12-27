# PAC I5.8 — Hardened Revision-Pinned Verifier Acceptance Results

**Disposition:** IMPLEMENTED — VERIFIED (bounded, operator-observed acceptance). **Not canonicalized, frozen, production-certified, or execution-authorizing.**

## Scope and evidence provenance

This is a dedicated, durable record of acceptance outcomes observed in operator-provided Codespaces terminal screenshots, supplemented by an independent, read-only GitHub retrieval of the exact verifier and test source. It is **not** an independently rerun test report, CI artifact, or a machine-signed execution transcript. No claim is made that the reviewer executed the Python tests.

Repository: `colbylogsdon252-cyber/pac-engine`  
Branch used in operator screenshots: `i5-5-isolated-corrections`  
**Tested hardening revision:** `bf08d700668e0e8201411316f46d080868c4c514`  
Verifier implementation revision: `ecdae265035e7b24d6c99e536c6928ed61995c3f` (unchanged at tested hardening revision)  
Verifier: `experiments/i5/revision_pinned_verifier.py`; independently retrieved Git blob SHA-1: `3c5ab72a6ddaf1a389281ee2d6c2a7b54b77e48a`  
Test: `tests/test_i5_8_mandatory_case_substitution.py`; independently retrieved Git blob SHA-1: `bf9f20e2b3bb5e7040837b674f4cb23cb3e517a6`  
Previous I5.8 bounded acceptance record: `evidence/i5/I5_8_REVISION_PINNED_VERIFIER_ACCEPTANCE.md` (Git blob SHA-1 `23cd4364d69b710917a36ff8db85bb52942e80d7` at tested revision).

### Approved historical evidence identities

- Source commit: `a1a9f7c300a9f9ba0d8d5e079c7007bdebc71de4`
- Source Git tree: `6d53f31843e6f58574a28ec794d2bc88677876d4`
- Frozen-contract SHA-256: `6216fd85af2f49dfc33cc6eb15bf7ad4a7b6953240c5885d48e035e5e5f27f33`
- Evidence publication commit: `00051f29c3536d62abfb79526858f291b81af45d`
- Evidence path: `evidence/i5/independent-acceptance-i57.json`
- Evidence SHA-256: `0ed0e9dd8113416c9e86f1ab84a0924b83a2bf4edba50321b9d552ea57107b66`
- Historical baseline: `57823151fb388190aa5fa998d9593e8fa63e9628`

## Acceptance observations

| ID | Check | Method | Observed result | Disposition |
| --- | --- | --- | --- | --- |
| H1 | Correct fixed policy and mandatory-case inventory | Operator executed the hardened verifier against real Git evidence | JSON `verified:true`, `records:50`, `clients:{"node":25,"python":25}`, approved source/tree/contract/evidence identities, `execution_authority:false` | PASS — observed |
| H2 | Unauthorized revision policy substitution | Operator invoked hardened verifier with unapproved `--source` equal to evidence publication commit | JSON `verified:false`, `execution_authority:false`, `error:"acceptance policy mismatch"` | PASS — observed |
| H3 | Mandatory-case substitution despite 50 unique passing records | Operator ran `python3 -B -m unittest discover -s tests -p 'test_i5_8_mandatory_case_substitution.py' -v` | `test_substituted_case_rejected_even_when_record_count_and_digest_gate_pass ... ok`; `Ran 1 test in 0.053s`; `OK` | PASS — observed |

Operator screenshot shows a successful `git pull --ff-only` fast-forward from `ecdae26` to `bf08d70`, adding only the test file before H3. GitHub independently confirms commit `bf08d700668e0e8201411316f46d080868c4c514` changes only `tests/test_i5_8_mandatory_case_substitution.py`.

### H3 fault-injection boundaries

The test obtains original evidence bytes through `git show` at the pinned publication revision and checks their SHA-256 against the embedded approved digest. It then creates an **in-memory** JSON copy, replaces the Python `discovery` case ID with the unique unapproved ID `unauthorized-case-substitution`, and retains 50 unique records with the replaced record still passing.

Two isolated rejection assertions are exercised:

1. **Real digest guard retained:** mock only the evidence retrieval response; expect `published evidence digest mismatch`.
2. **Inventory guard isolated:** mock the evidence retrieval response and override SHA-256 **only for the substituted evidence bytes** to return the approved digest, leaving contract hashing real; expect `unexpected mandatory case`.

The test rereads the committed evidence and asserts byte equality and the original SHA-256. The digest override is **test-only process-local fault injection** and is not an operational verifier bypass or a change to committed code. The reported `OK` demonstrates that the test assertions passed; it is not a separately captured transcript of each internal exception.

## Verified implementation boundaries

At the tested revision, the verifier embeds fixed approved source/tree/contract/publication/artifact/digest/baseline values and a mandatory-case map of 25 case IDs with expected status and validity per client. It rejects a caller-supplied identity tuple outside that policy and verifies the expected case inventory. The positive run reports `execution_authority:false`.

## Limitations and held claims

1. Test outcomes H1–H3 were observed in screenshots, **not independently rerun** through GitHub or CI. Source and commit identities were independently retrieved.
2. H3 uses mocks and an in-memory digest override to reach the inventory guard; it does not mutate Git, the evidence artifact, or the verifier's embedded policy.
3. H3 tests **one unexpected replacement case**, not every possible missing, duplicated, or altered case; broader property-based or matrix testing remains unperformed.
4. Fixed policy values are embedded in the verifier source, not cryptographically signed by an independent authority. Source code modification remains a distinct trust concern.
5. Source-to-publication ancestry does not independently attest publication authorship, signatures, or restrictions on intermediate commits.
6. This acceptance concerns **recorded historical evidence**, not rerunning all underlying HTTP tests, current-tip regression, production transport, crash durability, or protected execution.
7. Operator screenshots do not independently prove a clean working tree **after** all tests. No durable machine-generated raw run log or CI attestation was produced for H1–H3.
8. No authorization is conferred for architecture/governance changes, new acceptance policy, execution authority, legal authority, deployment, canonicalization, or freeze.
9. Existing PAC Engine enforcement, `experiments/i5/harness.py`, frozen contract, and historical I5.7 evidence are not modified by this preservation record.

## Disposition

**IMPLEMENTED — VERIFIED (bounded I5.8 hardening acceptance)** for the observed positive check, unauthorized policy rejection, and isolated mandatory-case substitution test.

**Held:** independent execution attestation, expanded negative-test matrix, production/current-tip acceptance, and canonicalization. `execution_authority` remains `false`.
