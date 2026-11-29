"""Optional third-party webhook keyway. No PAC execution privileges.

Integrators provision a dedicated database and explicit tenant-bound event source.
Legacy events without verified tenant attribution are rejected.
"""
from contextlib import closing, contextmanager
import json
import os
import sqlite3
import time
import uuid
from pac_webhook_worker import SecureWebhookSender, validate_destination
from pac_notification_outbox import signed_headers
from pac_subscriber_credentials import CredentialUnavailable, require_private_database, unseal


def _is_managed(db):
    return db.execute("""SELECT 1 FROM sqlite_schema WHERE name IN (
        'pac_integration_identity', 'pac_subscriber_credentials',
        'pac_enrollment_audit', 'pac_managed_subscription_identity') LIMIT 1""").fetchone() is not None


def _has_keyway_schema(db):
    return _is_managed(db) or db.execute("""SELECT 1 FROM sqlite_schema
        WHERE name IN ('pac_keyway_subscriptions', 'pac_keyway_deliveries') LIMIT 1""").fetchone() is not None


def _unique_event_fields(pairs):
    parsed = dict(pairs)
    if len(parsed) != len(pairs):
        raise ValueError("Duplicate event fields")
    return parsed


def _require_payload_tenant(tenant_id, payload, *, fields_hook=None):
    event = json.loads(payload, object_pairs_hook=fields_hook)
    if not isinstance(event, dict) or event.get("tenant_id") != tenant_id:
        raise PermissionError("Event tenant mismatch")


def _record_enrollment_event(db, event, operation, reason=None):
    """Store fixed operation codes only, with no caller-provided fields."""
    db.execute("""INSERT INTO pac_enrollment_audit (event, operation, reason, occurred_at)
        VALUES (?, ?, ?, ?)""", (event, operation, reason, int(time.time())))


class WebhookKeyway:
    def __init__(self, path):
        self.path = str(path)
        # SQLite derives permissions for auxiliary files from the database.
        try:
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        with closing(self.connect()) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS pac_keyway_subscriptions (
                subscription_id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL,
                destination TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
                UNIQUE(tenant_id,destination))""")
            db.execute("""CREATE TABLE IF NOT EXISTS pac_keyway_deliveries (
                delivery_id TEXT PRIMARY KEY, subscription_id TEXT NOT NULL,
                tenant_id TEXT NOT NULL, event_id TEXT NOT NULL,
                payload TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
                attempts INTEGER NOT NULL DEFAULT 0, available_at INTEGER NOT NULL,
                lease_until INTEGER, UNIQUE(subscription_id,event_id))""")

    def connect(self):
        db = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        try:
            if db.execute("""SELECT 1 FROM sqlite_schema WHERE name IN (
                'pac_notification_outbox', 'pac_execution_state', 'pac_external_effect',
                'pac_redispatch_authorization', 'pac_subject_tenants',
                'pac_tenant_event_exports') LIMIT 1""").fetchone():
                raise ValueError("Webhook keyway requires a dedicated database")
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=FULL")
        except BaseException:
            db.close()
            raise
        return db

    @staticmethod
    def identity(value):
        if not isinstance(value, str) or not 1 <= len(value) <= 128 or not all(
            c.isascii() and (c.isalnum() or c in "-_") for c in value
        ):
            raise ValueError("Invalid identifier")
        return value

    @contextmanager
    def _standalone_management(self, operation):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if not _is_managed(db):
                yield db
                return
            require_private_database(self.path)
            if db.execute("""SELECT 1 FROM sqlite_schema WHERE type='table'
                AND name='pac_enrollment_audit'""").fetchone():
                _record_enrollment_event(db, "authorization_denied", operation, "managed_database")
                _record_enrollment_event(db, "unauthorized_management_attempt",
                                        operation, "managed_database")
        raise PermissionError("Use authenticated subscriber management")

    def provision(self, tenant_id, destination):
        """Trusted host must authenticate the tenant before calling this method."""
        self.identity(tenant_id)
        validate_destination(destination)
        with self._standalone_management("standalone_provision") as db:
            db.execute("""INSERT OR IGNORE INTO pac_keyway_subscriptions
                (subscription_id,tenant_id,destination) VALUES (?,?,?)""",
                (str(uuid.uuid4()),tenant_id,destination))
            result = db.execute("""SELECT subscription_id FROM pac_keyway_subscriptions
                WHERE tenant_id=? AND destination=?""", (tenant_id,destination)).fetchone()[0]
            db.commit()
            return result

    def revoke(self, tenant_id, subscription_id):
        self.identity(tenant_id)
        self.identity(subscription_id)
        with self._standalone_management("standalone_revoke") as db:
            changed = db.execute("""UPDATE pac_keyway_subscriptions SET enabled=0
                WHERE tenant_id=? AND subscription_id=?""", (tenant_id,subscription_id)).rowcount
            db.execute("""UPDATE pac_keyway_deliveries SET state='dead'
                WHERE tenant_id=? AND subscription_id=? AND state IN ('pending','leased')""",
                (tenant_id,subscription_id))
            db.commit()
            return changed == 1

    def enqueue_verified(self, tenant_id, event_id, payload, verified_tenant_id):
        """verified_tenant_id must come from the trusted host's authenticated source."""
        self.identity(tenant_id)
        self.identity(event_id)
        if tenant_id != verified_tenant_id:
            raise PermissionError("Tenant attribution not verified")
        _require_payload_tenant(tenant_id, payload)
        now = int(time.time())
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            subscriptions = db.execute("""SELECT subscription_id FROM pac_keyway_subscriptions
                WHERE tenant_id=? AND enabled=1""", (tenant_id,)).fetchall()
            for (subscription_id,) in subscriptions:
                db.execute("""INSERT OR IGNORE INTO pac_keyway_deliveries
                    (delivery_id,subscription_id,tenant_id,event_id,payload,available_at)
                    VALUES (?,?,?,?,?,?)""",
                    (str(uuid.uuid4()),subscription_id,tenant_id,event_id,payload,now))
            db.commit()
            return len(subscriptions)

    def claim(self, tenant_id, now=None, lease_seconds=30):
        item, _ = self._claim(tenant_id, now, lease_seconds)
        return item

    def _claim(self, tenant_id, now, lease_seconds, authorize=None):
        self.identity(tenant_id)
        now = int(time.time()) if now is None else now
        headers = None
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if authorize is None and _is_managed(db):
                raise CredentialUnavailable("Managed delivery requires subscriber authorization")
            row = db.execute("""SELECT d.delivery_id,d.event_id,d.payload,d.attempts,s.destination,d.subscription_id
                FROM pac_keyway_deliveries d JOIN pac_keyway_subscriptions s
                ON d.subscription_id=s.subscription_id AND d.tenant_id=s.tenant_id
                WHERE d.tenant_id=? AND s.enabled=1 AND
                ((d.state='pending' AND d.available_at<=?) OR
                (d.state='leased' AND d.lease_until<=?))
                ORDER BY d.rowid LIMIT 1""", (tenant_id,now,now)).fetchone()
            if row:
                if authorize is not None:
                    headers = authorize(db, row[5], row[4], row[1], row[2], now)
                db.execute("""UPDATE pac_keyway_deliveries SET state='leased',
                    attempts=attempts+1,lease_until=? WHERE delivery_id=?""",
                    (now+lease_seconds,row[0]))
            db.commit()
        item = None if row is None else {
            "delivery_id":row[0],"event_id":row[1],"payload":row[2],
            "attempt":row[3]+1,"destination":row[4],"lease_until":now+lease_seconds}
        if item is not None and authorize is not None:
            item["subscription_id"] = row[5]
        return item, headers

    def _dispatch_headers(self, tenant_id, item, now, wrapping_key_file):
        # Rotation and revocation use the same SQLite write lock. Sample the
        # clock after acquiring it so lock contention cannot extend a lease.
        require_private_database(self.path)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            timestamp = int(time.time()) if now is None else now
            row = db.execute("""SELECT d.subscription_id
                FROM pac_keyway_deliveries d JOIN pac_keyway_subscriptions s
                  ON d.subscription_id=s.subscription_id AND d.tenant_id=s.tenant_id
                WHERE d.tenant_id=? AND d.delivery_id=? AND d.state='leased'
                    AND d.attempts=? AND d.lease_until=? AND d.lease_until>?
                    AND d.subscription_id=? AND d.event_id=? AND d.payload=?
                    AND s.destination=? AND s.enabled=1""",
                (tenant_id, item["delivery_id"], item["attempt"], item["lease_until"],
                 timestamp, item["subscription_id"], item["event_id"], item["payload"],
                 item["destination"])).fetchone()
            if row is None:
                raise CredentialUnavailable("Managed dispatch authorization unavailable")
            key_id, secret = _subscriber_signing_key(db, wrapping_key_file, tenant_id, row[0])
            headers = signed_headers(item["event_id"], item["payload"], secret, timestamp=timestamp)
            headers["X-PAC-Key-ID"] = key_id
        return headers

    def finish(self, tenant_id, item, delivered, now=None):
        self.identity(tenant_id)
        now = int(time.time()) if now is None else now
        state = "delivered" if delivered else ("dead" if item["attempt"] >= 8 else "pending")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute("""UPDATE pac_keyway_deliveries
                SET state=?,lease_until=NULL,available_at=?
                WHERE tenant_id=? AND delivery_id=? AND state='leased'
                AND attempts=? AND lease_until=? AND EXISTS
                (SELECT 1 FROM pac_keyway_subscriptions s WHERE
                s.subscription_id=pac_keyway_deliveries.subscription_id
                AND s.tenant_id=pac_keyway_deliveries.tenant_id AND s.enabled=1)""",
                (state,now if delivered else now+min(3600,2**min(item["attempt"],11)),
                 tenant_id,item["delivery_id"],item["attempt"],item["lease_until"])).rowcount
            db.commit()
            return changed == 1


def _valid_managed_delivery(keyway, tenant_id, event_id, payload, destination):
    try:
        keyway.identity(event_id)
        if not isinstance(payload, str):
            return False
        payload.encode("utf-8")
        _require_payload_tenant(tenant_id, payload, fields_hook=_unique_event_fields)
        validate_destination(destination)
    except (ValueError, PermissionError, RecursionError):
        return False
    return True


def _subscriber_signing_key(db, wrapping_key_file, tenant_id, subscriber):
    row = db.execute("""SELECT key_id,secret FROM pac_subscriber_credentials
        WHERE subscription_id=? AND tenant_id=? AND encrypted=1""", (subscriber, tenant_id)).fetchone()
    if row is None:
        raise CredentialUnavailable("Subscriber credential unavailable")
    key_id, envelope = row
    return key_id, unseal(wrapping_key_file, tenant_id, subscriber, key_id, envelope)


def deliver_one(keyway, tenant_id, signing_secret=None, sender_factory=SecureWebhookSender,
                now=None, *, wrapping_key_file=None):
    def authorize(db, subscriber, destination, event_id, payload, timestamp):
        if _is_managed(db) or wrapping_key_file is not None:
            if wrapping_key_file is None or signing_secret is not None:
                raise CredentialUnavailable("Subscriber credential unavailable")
            require_private_database(keyway.path)
            if not _valid_managed_delivery(keyway, tenant_id, event_id, payload, destination):
                raise CredentialUnavailable("Managed delivery binding unavailable")
            # Validate before leasing, but defer signing to dispatch.
            _subscriber_signing_key(db, wrapping_key_file, tenant_id, subscriber)
            return None
        return signed_headers(event_id, payload, signing_secret, timestamp=timestamp)

    try:
        if wrapping_key_file is not None:
            require_private_database(keyway.path)
        item, headers = keyway._claim(tenant_id, now, 30, authorize)
        if item is None:
            return None

        try:
            sender = sender_factory(item["destination"])
        except Exception:
            delivered = False
        else:
            if wrapping_key_file is not None:
                headers = keyway._dispatch_headers(tenant_id, item, now, wrapping_key_file)
            try:
                delivered = sender(item["payload"], headers) is True
            except Exception:
                delivered = False
    except CredentialUnavailable:
        raise
    except (OSError, sqlite3.Error):
        pass
    else:
        finalized = keyway.finish(tenant_id, item, delivered, now=now)
        return {"delivery_id": item["delivery_id"], "delivered": delivered, "finalized": finalized}
    raise CredentialUnavailable("Subscriber credential storage unavailable")
