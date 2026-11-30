"""Optional local integration authority. No protected execution authority."""
import hashlib
import hmac
import re
import secrets
import sqlite3
import time
import uuid

from contextlib import closing, contextmanager

from pac_subscriber_credentials import CredentialUnavailable, require_private_database, seal, unseal
from pac_webhook_keyway import deliver_one, _record_enrollment_event
from pac_webhook_worker import read_owner_secret, validate_destination


DEFAULT_TTL_SECONDS = 86400


class EnrollmentDenied(PermissionError):
    """The requested enrollment operation was denied."""


class IntegrationIdentity:
    """Trusted service-local object. Never expose its owner methods to tenants."""

    def __init__(self, keyway, wrapping_key_file):
        self.keyway = keyway
        self._wrapping_key_file = wrapping_key_file
        with self._connect() as db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS pac_integration_identity (
                tenant_id TEXT PRIMARY KEY, token_hash TEXT NOT NULL, enabled INTEGER NOT NULL,
                expires_at INTEGER)""")
            columns = db.execute("PRAGMA table_info(pac_integration_identity)")
            if not any(column[1] == "expires_at" for column in columns):
                # Legacy credentials have no expiry and cannot authorize mutations.
                db.execute("ALTER TABLE pac_integration_identity ADD COLUMN expires_at INTEGER")
            db.execute("""CREATE TABLE IF NOT EXISTS pac_enrollment_audit (
                sequence INTEGER PRIMARY KEY, event TEXT NOT NULL, operation TEXT NOT NULL,
                reason TEXT, occurred_at INTEGER NOT NULL)""")
            db.execute("""CREATE TRIGGER IF NOT EXISTS pac_managed_subscription_identity
                BEFORE UPDATE OF subscription_id, tenant_id, destination, enabled
                ON pac_keyway_subscriptions
                WHEN NEW.subscription_id != OLD.subscription_id OR NEW.tenant_id != OLD.tenant_id
                    OR NEW.destination != OLD.destination OR (OLD.enabled=0 AND NEW.enabled!=0)
                BEGIN SELECT RAISE(ABORT, 'Subscriber identity is immutable'); END""")
            db.execute("""CREATE TABLE IF NOT EXISTS pac_subscriber_credentials (
                subscription_id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL,
                key_id TEXT NOT NULL, secret BLOB NOT NULL, encrypted INTEGER NOT NULL DEFAULT 0)""")
            columns = db.execute("PRAGMA table_info(pac_subscriber_credentials)")
            if not any(column[1] == "encrypted" for column in columns):
                db.execute("""ALTER TABLE pac_subscriber_credentials
                    ADD COLUMN encrypted INTEGER NOT NULL DEFAULT 0""")
                # Previously issued plaintext credentials require receiver rotation.
                db.execute("UPDATE pac_subscriber_credentials SET secret=X''")

    @contextmanager
    def _connect(self):
        require_private_database(self.keyway.path)
        try:
            with closing(self.keyway.connect()) as db, db:
                yield db
            return
        except sqlite3.Error:
            pass
        raise CredentialUnavailable("Subscriber credential storage unavailable")

    @contextmanager
    def _operation(self, operation, event):
        # The write lock linearizes authentication with credential changes.
        denied = False
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("SAVEPOINT enrollment_mutation")
            try:
                yield db
            except EnrollmentDenied as error:
                denied = True
                db.execute("ROLLBACK TO enrollment_mutation")
                _record_enrollment_event(db, "authorization_denied", operation, error.args[0])
                if operation != "enroll":
                    _record_enrollment_event(db, "unauthorized_management_attempt",
                                            operation, error.args[0])
            else:
                _record_enrollment_event(db, event, operation)
            db.execute("RELEASE enrollment_mutation")
        if denied:
            raise EnrollmentDenied("Enrollment operation denied")

    def deliver_one(self, tenant_id, **options):
        """Trusted worker entry point for managed subscriptions."""
        return deliver_one(self.keyway, tenant_id, wrapping_key_file=self._wrapping_key_file,
                           **options)

    def _require_owner(self):
        # The host must keep this object and these methods inside the service
        # account boundary. A readable owner-only key mount is required.
        try:
            read_owner_secret(self._wrapping_key_file, exact_length=32)
            return
        except (OSError, ValueError, TypeError):
            pass
        raise EnrollmentDenied("owner_authority_unavailable")

    def _identifier(self, value):
        try:
            self.keyway.identity(value)
        except ValueError:
            raise EnrollmentDenied("invalid_identifier") from None

    @staticmethod
    def _mint(ttl_seconds):
        if type(ttl_seconds) is not int or not 1 <= ttl_seconds <= 31536000:
            raise EnrollmentDenied("invalid_expiration")
        token = secrets.token_urlsafe(32)
        return token, hashlib.sha256(token.encode("ascii")).hexdigest(), int(time.time()) + ttl_seconds

    def issue_tenant(self, tenant_id, *, ttl_seconds=DEFAULT_TTL_SECONDS):
        """Owner-only local operation. Issue the first enrollment credential."""
        with self._operation("issue_tenant", "credential_issued") as db:
            self._require_owner()
            self._identifier(tenant_id)
            token, digest, expiry = self._mint(ttl_seconds)
            changed = db.execute("""INSERT INTO pac_integration_identity
                (tenant_id, token_hash, enabled, expires_at) VALUES (?, ?, 1, ?)
                ON CONFLICT(tenant_id) DO NOTHING""", (tenant_id, digest, expiry)).rowcount
            if changed != 1:
                raise EnrollmentDenied("already_issued")
        return token

    def rotate_tenant(self, tenant_id, *, ttl_seconds=DEFAULT_TTL_SECONDS):
        """Owner-only replacement of an issued, non-revoked credential."""
        with self._operation("rotate_tenant", "credential_rotated") as db:
            self._require_owner()
            self._identifier(tenant_id)
            token, digest, expiry = self._mint(ttl_seconds)
            changed = db.execute("""UPDATE pac_integration_identity SET token_hash=?, expires_at=?
                WHERE tenant_id=? AND enabled=1""", (digest, expiry, tenant_id)).rowcount
            if changed != 1:
                raise EnrollmentDenied("tenant_unavailable")
        return token

    def revoke_tenant(self, tenant_id):
        """Owner-only terminal revocation of enrollment authority."""
        with self._operation("revoke_tenant", "credential_revoked") as db:
            self._require_owner()
            self._identifier(tenant_id)
            changed = db.execute("""UPDATE pac_integration_identity SET enabled=0
                WHERE tenant_id=? AND enabled=1""", (tenant_id,)).rowcount
            if changed != 1:
                raise EnrollmentDenied("tenant_unavailable")

    def authenticate(self, db, tenant_id, token):
        self._identifier(tenant_id)
        if not isinstance(token, str) or re.fullmatch(r"[A-Za-z0-9_-]{43}", token) is None:
            raise EnrollmentDenied("invalid_credential")
        row = db.execute("""SELECT token_hash, enabled, expires_at FROM pac_integration_identity
            WHERE tenant_id=?""", (tenant_id,)).fetchone()
        if (not row or not isinstance(row[0], str) or not re.fullmatch(r"[a-f0-9]{64}", row[0])
                or not hmac.compare_digest(row[0], hashlib.sha256(token.encode("ascii")).hexdigest())
                or row[1] != 1 or type(row[2]) is not int or row[2] <= int(time.time())):
            raise EnrollmentDenied("invalid_credential")

    def enroll(self, tenant_id, token, destination):
        with self._operation("enroll", "subscriber_enrolled") as db:
            self.authenticate(db, tenant_id, token)
            try:
                validate_destination(destination)
            except ValueError:
                raise EnrollmentDenied("invalid_destination") from None
            subscriber = str(uuid.uuid4())
            key_id = str(uuid.uuid4())
            secret = secrets.token_bytes(32)
            changed = db.execute("""INSERT INTO pac_keyway_subscriptions VALUES (?, ?, ?, 1)
                ON CONFLICT(tenant_id, destination) DO NOTHING""",
                (subscriber, tenant_id, destination)).rowcount
            if changed != 1:
                raise EnrollmentDenied("destination_already_enrolled")
            db.execute("INSERT INTO pac_subscriber_credentials VALUES (?,?,?,?,1)",
                       (subscriber, tenant_id, key_id,
                        seal(self._wrapping_key_file, tenant_id, subscriber, key_id, secret)))
        return subscriber, key_id, secret

    def rotate(self, tenant_id, token, subscriber):
        with self._operation("rotate", "subscriber_key_rotated") as db:
            self.authenticate(db, tenant_id, token)
            self._identifier(subscriber)
            current = db.execute("""SELECT c.key_id,c.secret,c.encrypted FROM pac_subscriber_credentials c
                JOIN pac_keyway_subscriptions s USING (subscription_id, tenant_id)
                WHERE c.subscription_id=? AND c.tenant_id=? AND s.enabled=1""",
                (subscriber, tenant_id)).fetchone()
            if current is None:
                raise EnrollmentDenied("subscriber_unavailable")
            old_key_id, stored, encrypted = current
            if encrypted == 1:
                unseal(self._wrapping_key_file, tenant_id, subscriber, old_key_id, stored)
            elif encrypted != 0 or stored != b"":
                raise CredentialUnavailable("Subscriber credential unavailable")
            key_id, secret = str(uuid.uuid4()), secrets.token_bytes(32)
            envelope = seal(self._wrapping_key_file, tenant_id, subscriber, key_id, secret)
            db.execute("""UPDATE pac_subscriber_credentials SET key_id=?,secret=?,encrypted=1
                WHERE subscription_id=? AND tenant_id=?""", (key_id, envelope, subscriber, tenant_id))
        return key_id, secret

    def revoke(self, tenant_id, token, subscriber):
        """Atomically retire the subscription, credential, and outstanding leases."""
        with self._operation("revoke", "subscriber_revoked") as db:
            self.authenticate(db, tenant_id, token)
            self._identifier(subscriber)
            changed = db.execute("""UPDATE pac_keyway_subscriptions SET enabled=0
                WHERE subscription_id=? AND tenant_id=? AND enabled=1 AND EXISTS (
                    SELECT 1 FROM pac_subscriber_credentials c
                    WHERE c.subscription_id=pac_keyway_subscriptions.subscription_id
                    AND c.tenant_id=pac_keyway_subscriptions.tenant_id
                )""", (subscriber, tenant_id)).rowcount
            if changed != 1:
                raise EnrollmentDenied("subscriber_unavailable")
            removed = db.execute("""DELETE FROM pac_subscriber_credentials
                WHERE subscription_id=? AND tenant_id=?""", (subscriber, tenant_id)).rowcount
            if removed != 1:
                raise CredentialUnavailable("Subscriber credential revocation unavailable")
            db.execute("""UPDATE pac_keyway_deliveries SET state='dead',lease_until=NULL
                WHERE subscription_id=? AND tenant_id=? AND state IN ('pending','leased')""",
                (subscriber, tenant_id))
