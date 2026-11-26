"""Optional local integration authority. No protected execution authority."""
import hashlib
import hmac
import re
import secrets
import sqlite3
import uuid

from contextlib import closing, contextmanager

from pac_subscriber_credentials import CredentialUnavailable, require_private_database, seal, unseal
from pac_webhook_keyway import deliver_one
from pac_webhook_worker import validate_destination


class IntegrationIdentity:
    """Owner initializes locally; clients receive a tenant-bound enrollment token."""

    def __init__(self, keyway, wrapping_key_file):
        self.keyway = keyway
        self._wrapping_key_file = wrapping_key_file
        with self._connect() as db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS pac_integration_identity (
                tenant_id TEXT PRIMARY KEY, token_hash TEXT NOT NULL, enabled INTEGER NOT NULL)""")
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

    def deliver_one(self, tenant_id, **options):
        """Trusted worker entry point for managed subscriptions."""
        return deliver_one(self.keyway, tenant_id, wrapping_key_file=self._wrapping_key_file,
                           **options)

    def issue_tenant(self, tenant_id):
        """Owner-only local operation; never expose as a client endpoint."""
        self.keyway.identity(tenant_id)
        token = secrets.token_urlsafe(32)
        with self._connect() as db:
            db.execute("INSERT INTO pac_integration_identity VALUES (?,?,1)",
                       (tenant_id, hashlib.sha256(token.encode()).hexdigest()))
        return token

    def authenticate(self, db, tenant_id, token):
        self.keyway.identity(tenant_id)
        if not isinstance(token, str) or re.fullmatch(r"[A-Za-z0-9_-]{43}", token) is None:
            raise PermissionError("Invalid enrollment credential")
        row = db.execute("SELECT token_hash FROM pac_integration_identity WHERE tenant_id=? AND enabled=1",
                         (tenant_id,)).fetchone()
        if (not row or not isinstance(row[0], str) or not re.fullmatch(r"[a-f0-9]{64}", row[0])
                or not hmac.compare_digest(row[0], hashlib.sha256(token.encode()).hexdigest())):
            raise PermissionError("Invalid enrollment credential")

    def enroll(self, tenant_id, token, destination):
        validate_destination(destination)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self.authenticate(db, tenant_id, token)
            subscriber = str(uuid.uuid4())
            key_id = str(uuid.uuid4())
            secret = secrets.token_bytes(32)
            db.execute("INSERT INTO pac_keyway_subscriptions VALUES (?,?,?,1)",
                       (subscriber, tenant_id, destination))
            db.execute("INSERT INTO pac_subscriber_credentials VALUES (?,?,?,?,1)",
                       (subscriber, tenant_id, key_id,
                        seal(self._wrapping_key_file, tenant_id, subscriber, key_id, secret)))
            db.commit()
        return subscriber, key_id, secret

    def rotate(self, tenant_id, token, subscriber):
        self.keyway.identity(subscriber)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self.authenticate(db, tenant_id, token)
            key_id, secret = str(uuid.uuid4()), secrets.token_bytes(32)
            current = db.execute("""SELECT c.key_id,c.secret,c.encrypted FROM pac_subscriber_credentials c
                JOIN pac_keyway_subscriptions s USING (subscription_id, tenant_id)
                WHERE c.subscription_id=? AND c.tenant_id=? AND s.enabled=1""",
                (subscriber, tenant_id)).fetchone()
            if current is None:
                raise CredentialUnavailable("Subscriber credential unavailable")
            old_key_id, stored, encrypted = current
            if encrypted == 1:
                unseal(self._wrapping_key_file, tenant_id, subscriber, old_key_id, stored)
            elif encrypted != 0 or stored != b"":
                raise CredentialUnavailable("Subscriber credential unavailable")
            # A legacy plaintext key is replaced with a fresh key and never used for signing.
            envelope = seal(self._wrapping_key_file, tenant_id, subscriber, key_id, secret)
            db.execute("""UPDATE pac_subscriber_credentials SET key_id=?,secret=?,encrypted=1
                WHERE subscription_id=? AND tenant_id=?""", (key_id, envelope, subscriber, tenant_id))
            db.commit()
        return key_id, secret

    def revoke(self, tenant_id, token, subscriber):
        self.keyway.identity(subscriber)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self.authenticate(db, tenant_id, token)
            changed = db.execute("UPDATE pac_keyway_subscriptions SET enabled=0 WHERE subscription_id=? AND tenant_id=? AND enabled=1",
                                 (subscriber,tenant_id)).rowcount
            if changed != 1:
                raise PermissionError("Subscriber unavailable")
            db.execute("DELETE FROM pac_subscriber_credentials WHERE subscription_id=? AND tenant_id=?", (subscriber,tenant_id))
            db.execute("UPDATE pac_keyway_deliveries SET state='dead' WHERE subscription_id=? AND tenant_id=? AND state IN ('pending','leased')",
                       (subscriber,tenant_id))
            db.commit()
