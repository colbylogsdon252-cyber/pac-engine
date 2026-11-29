# Objective 01, Step 07 — Security and adversarial verification

Baseline: `de0afa360e4a94983ba280e3a2fdbc754203ae6c` on
`release-integration-hardening`. This verification adds interaction
tests and preserves the baseline production code. All data and transport
responses in the new tests are local fixtures.

| Guarantee | Verification evidence |
| --- | --- |
| Owner-only encrypted credential storage | Subscriber credential suite denies unsafe storage, wrong wrapping keys, mismatched records, and plaintext legacy credentials. It verifies signing in a fresh interpreter. |
| Tenant enrollment authority and transactional lifecycle | Enrollment identity suite exercises invalid, expired, revoked, and superseded credentials, tenant isolation, rollback, lock ordering, restart, and audit redaction. |
| Credential-bound dispatch | Delivery suite verifies independent subscriber HMACs, binding checks, fail-closed storage, and refusal of raw managed claims or shared-key fallback. Router and worker suites verify attribution and transport configuration controls. |
| Rotation and lease ordering | Delivery suite verifies current-key use after rotation and retries and denies stale workers. A new test removes the wrapping mount after claim, verifies sender denial and sanitized diagnostics, then restores the mount and confirms successful recovery with the rotated key after expiry. |
| Revocation and concurrent lifecycle operations | Delivery suite checks denial before dispatch, stale completion fencing, restart, and rollback. A new test pauses a leased worker while another thread rotates and then revokes the subscription. The worker cannot send, and the persisted audit ordering and retired lease are verified. |
| Failure containment and optional boundary | The boundary suite verifies core execution without optional imports, key loss isolation, and database role separation. A new test verifies that an invalid head job blocks its tenant queue, leaves canonical execution intact, and leaves another tenant able to send. Authenticated revocation retires the affected job and releases its same-tenant sibling. |

## Checks

Ran `python -m unittest discover -s tests -p test_<suite>.py` for each
listed suite, plus the deployment smoke test and Git whitespace check.

| Suite | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: |
| `subscriber_credentials` | 9 | 0 | 0 |
| `enrollment_identity` | 16 | 0 | 0 |
| `credential_bound_delivery` | 17 | 0 | 0 |
| `optional_integration_boundary` | 4 | 0 | 0 |
| `authoritative_event_router` | 4 | 0 | 0 |
| `webhook_worker` | 5 | 0 | 0 |
| Total | 55 | 0 | 0 |

`python scripts/pac_deployment_smoke.py` and `git diff --check` both
passed. No production-code defect was reproduced within these checks.

## Boundaries

An invalid head job continues to block its tenant until the underlying
problem is corrected or an authorized operator retires the affected
subscription. Revocation retires the entire subscription. The test
demonstrates that recovery path without adding automatic quarantine or a
queue administration API. Transport was simulated. Live receiver replay,
provider acceptance, and deployment-host recovery remain later work.
This is focused security verification. The formal full candidate
regression and canonicalization remain Steps 08 and 09.
