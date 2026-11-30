# Subscriber credential storage

The trusted host opts in from the PAC source checkout. Install the optional
dependency with `python -m pip install '.[subscriber-credentials]'`, then
construct `IntegrationIdentity(WebhookKeyway(database), wrapping_key_file)`.
Run its `deliver_one(tenant_id)` method from the host's worker. The host
authenticates tenants and keeps enrollment and rotation responses confidential.
Those responses hand off the new 32-byte signing credential to the receiver.
The worker exposes the selected identifier as `X-PAC-Key-ID`.

Give the PAC worker a dedicated 32-byte random wrapping key as a raw file
owned by its service account, with mode `0400` or `0600`. Mount the same key
after restart and keep it separate from database backups. Use trusted,
service-controlled parent directories for both paths. New keyway databases
use mode `0600`. Before opening an existing managed database, ensure its
database and any SQLite journal sidecars are regular, service-owned `0600`
files. A managed worker rejects missing or unsafe key material and invalid
credential records before creating the outbound sender or committing a lease.

SQLite stores a versioned AES-256-GCM envelope bound to the tenant,
subscription, and key ID. Standalone keyway databases may continue to use
the caller-supplied signing key. Databases initialized for managed
subscriptions refuse caller-supplied keys.

For an existing database with legacy plaintext credentials, stop old workers
before switching over. Managed initialization clears the legacy secret
fields and marks those subscriptions as requiring rotation. Rotate each
credential and update the receiver before resuming delivery. Treat historical
database copies, journals, and backups as potentially containing the old
bytes. Rotation invalidates the old credential for local signing and leaves
historical copies subject to the host's retention and disposal procedures.

The key is needed for credential recovery. Replacing the wrapping key in
place makes existing encrypted credentials unreadable. Wrapping-key rotation,
deployed transport acceptance, and host backup/restore testing are outside
this work. The worker account can access plaintext in memory. Keep debugger,
memory dump, and traceback-local capture access restricted accordingly.
Revocation blocks new dispatch authorization. A send authorized before
revocation can still proceed.

## Step 1 verification

Executed against the Step 1 changes based on
`b66e24b8d4028eb6199572b345bebb058c67e513`.
The local environment used Python 3.12.14, SQLite 3.53.1,
cryptography 50.0.0, and Node 24.22.3.

| Check | Result |
| --- | --- |
| `python -m unittest discover -s tests -p test_subscriber_credentials.py -v` | 9 passed |
| `python -m unittest discover -s tests -v` | 122 passed, including the 9 targeted tests |
| `python scripts/pac_deployment_smoke.py` | Passed, including persistent restart and fail-closed startup |
| `npm test` in `integrations/typescript` | Build passed and 4 tests passed |
| `python scripts/pac_cli_api_parity_test.py` against the test-mode API in a scratch checkout copy | All 6 examples matched |
| `git diff --check` | Passed |

The targeted suite uses an independently started Python interpreter to deliver
a persisted job. It checks the resulting HMAC against the credential handed
off at enrollment and inspects SQLite files for the absence of the new
plaintext signing and wrapping keys. Failure cases cover absent, malformed,
inaccessible, and mismatched credentials, unsafe file permissions, legacy
plaintext records, cross-tenant access, and fallback rejection. Denial cases
assert no sender invocation, log records, or standard output, and check that
exceptions omit credential data and underlying storage errors. The sender
is simulated for these checks.
