# Objective 01, Step 08 — Full candidate regression

Tested commit: `e62827cb6ccfc80ff2f7dff6ede643b3d4ca47f0`.
Tested tree: `df07f188df6fc1a0d4194597ceb014b1f567c542`.
Continuation branch: `release-integration-hardening`.

Verification ran from a clean detached checkout of the candidate.
The commit recording this document adds evidence only.

| Executed check | Result |
| --- | --- |
| `python -m unittest discover -s tests -v` | 159 passed, 0 failed, 0 skipped |
| The 22 unittest commands declared in `.github/workflows/pac-mvp-verification.yml` | All 22 passed, overlapping the 159-test run |
| `python scripts/pac_deployment_smoke.py` | Passed, including valid startup, persistent restart, and denial of invalid startup configuration |
| `npm install --no-audit --no-fund --no-package-lock` and `npm test` in `integrations/typescript` | Build passed, 4 tests passed, 0 failed, 0 skipped |
| Active runtime boundary check from `.github/workflows/pac-mvp-verification.yml` | Passed |
| `python scripts/pac_cli_api_parity_test.py` with the local test-mode API | All 6 examples matched in canonical JSON and HTTP mapping |
| `python -m pip install --no-build-isolation --no-deps --target <scratch-package-dir> '.[subscriber-credentials]'` | Candidate package built and installed with dependencies already provisioned. The unittest run also included the packaged CLI regression. |
| `git diff --exit-code` and `git diff --check` | Passed after restoring the parity script's generated example timestamps in the scratch checkout |

Environment: Python 3.12.14, SQLite 3.53.1, cryptography 50.0.0,
FastAPI 0.141.1, Uvicorn 0.52.1, Requests 2.34.2, httpx2 2.16.2,
Node 24.22.3, npm 11.19.1, and TypeScript 5.9.3.
The initial test run passed with the preinstalled HTTP client. The workflow's
httpx2 dependency was then installed in scratch and the full Python suite
and workflow unittest commands were rerun successfully.

The full suite includes the enrollment, credential storage, dispatch,
optional integration, and cross-control cases added in Steps 01–07. It
also exercises canonical validation, Proof Tokens, protected execution,
durable state, effect reconciliation, and redispatch protection.
No production-code changes were needed for Step 08.

This is local exact-revision evidence. GitHub Actions on the eventual
remote candidate, canonical integration, live receiver verification,
and deployment-host acceptance remain separate gates. Step 09
canonicalization has not started.
