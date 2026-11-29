# Managed enrollment identity

The optional integration is initialized by its trusted host with
`IntegrationIdentity(WebhookKeyway(database), wrapping_key_file)`.
Keep this object, the database, the wrapping key, and the owner operations
inside the service-account boundary. An untrusted tenant sends credentials
and enrollment data through the host's own authenticated integration.
The host may delegate only the authenticated enrollment and subscriber
management operations. PAC adds no public endpoint. A process with write
access to the SQLite database or control of the service account is trusted.

## Enrollment lifecycle

- `issue_tenant(tenant_id, ttl_seconds=86400)` creates the tenant's first
  enrollment credential. The caller must operate inside the owner boundary
  with the dedicated, readable, owner-only wrapping-key mount.
- `rotate_tenant(tenant_id, ttl_seconds=86400)` replaces the current credential
  atomically for an issued tenant whose enrollment authority is enabled. It
  can replace an expired credential. A token issued before Step 02 has no
  expiration and cannot authorize mutations. The owner can rotate it.
- `revoke_tenant(tenant_id)` disables that tenant's enrollment authority.
  Revoked authority cannot be reissued or rotated through these methods.
  Subscriber signing keys and previously authorized deliveries have their own
  lifecycle.
- The TTL is a whole number of seconds from 1 to 31,536,000. Expiration is
  exclusive at the recorded UTC epoch second. The service host provides a
  reliable system clock and delivers new credential material confidentially.

Only a digest of each enrollment token is stored. Tenant ID selects the
verifier and a constant-time comparison verifies its digest. A write lock
serializes authorization with owner lifecycle changes. Enrollment creates
the subscription, its Step 01 encrypted signing key, and the audit record
in one transaction. Managed subscriptions retain their tenant, ID, and
destination, and a revoked subscription cannot be reactivated. A duplicate
tenant and destination cannot replace an existing subscription or key.
Standalone provisioning and revocation remain usable in standalone
databases. Managed databases require the authenticated methods.

The database records ordered lifecycle events, authorization denials, and
unauthorized management attempts. Audit records contain event and operation
codes, decision reason codes, and time. They omit caller inputs, tenant and
subscriber identifiers, credential values and digests, and destination
data. Success and its audit record commit together. Authorization denials
roll back the attempted mutation before their audit records commit. If a
storage error prevents a reliable transaction, the operation fails closed.
The local audit is not an external or tamper-evident log.

## Step 02 verification

Base commit: `8fc04cbfdfe2a5d51d27ff9587dc57eb27ec50d7`.
Python 3.12, SQLite WAL, the optional cryptography dependency, and simulated
transport were used for the local checks.

| Executed check | Result |
| --- | --- |
| `python -m unittest discover -s tests -p test_enrollment_identity.py -v` | 16 passed, 0 failed, 0 skipped |
| `python -m unittest discover -s tests -p test_subscriber_credentials.py -v` | 9 passed, 0 failed, 0 skipped |
| `python -m unittest discover -s tests -v` | 138 passed, 0 failed, 0 skipped, including both targeted suites |
| `python scripts/pac_deployment_smoke.py` | Passed |
| `npm test` in a scratch copy of `integrations/typescript` | Build passed, 4 passed, 0 failed, 0 skipped |
| `python scripts/pac_cli_api_parity_test.py` against a test-mode API in a scratch copy | All 6 examples matched |
| `git diff --check` | Passed |

A fresh interpreter opens the existing database, rejects expired,
superseded, and revoked tokens, and enrolls with the active credential.
The parent inspects persisted issuance, rotation, revocation, denial, and
enrollment events. Concurrency checks exercise both write-lock orderings
for enrollment racing rotation and revocation. Audit and credential-store
failure injection verifies rollback and denial. The Step 01 suite separately
verifies fresh-process signing and storage protections.

This verification covers the local optional integration. Deployment-host
backup and restore, external transport and audit collection, and wrapping-key
rotation remain outside this candidate.
