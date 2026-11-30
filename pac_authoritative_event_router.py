"""Fail-closed bridge from canonical PAC events to optional tenant keyway.

Only a trusted host may register immutable subject ownership. The host is
responsible for authenticating the tenant and binding subject IDs before use.
This module does not accept tenant IDs from event payloads as authority.
"""
from contextlib import closing
import json
import os
import sqlite3
import time
import uuid

from pac_webhook_keyway import WebhookKeyway, _has_keyway_schema
from pac_atomic_events import ensure_table


def _same_database(first, second):
    if os.path.realpath(first) == os.path.realpath(second):
        return True
    try:
        return os.path.samefile(first, second)
    except FileNotFoundError:
        return False


class AuthoritativeEventRouter:
    def __init__(self, pac_database, keyway_database):
        self.pac_database = str(pac_database)
        if _same_database(self.pac_database, keyway_database):
            raise ValueError("PAC event routing requires separate databases")
        with closing(self.connect()) as db:
            self.keyway = WebhookKeyway(keyway_database)
            ensure_table(db)
            db.execute("""CREATE TABLE IF NOT EXISTS pac_subject_tenants (
                subject_id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS pac_tenant_event_exports (
                event_id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL,
                exported_at INTEGER NOT NULL)""")

    def connect(self):
        db = sqlite3.connect(self.pac_database, timeout=15, isolation_level=None)
        try:
            if _has_keyway_schema(db):
                raise ValueError("PAC event routing requires a separate canonical database")
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=FULL")
        except BaseException:
            db.close()
            raise
        return db

    def bind_subject(self, tenant_id, subject_id):
        """Trusted host only: immutable ownership, never overwrite."""
        self.keyway.identity(tenant_id)
        if not isinstance(subject_id, str) or not 1 <= len(subject_id) <= 256:
            raise ValueError("Invalid subject identity")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing_event = db.execute("SELECT 1 FROM pac_notification_outbox WHERE subject_id=? LIMIT 1", (subject_id,)).fetchone()
            existing_owner = db.execute("SELECT tenant_id FROM pac_subject_tenants WHERE subject_id=?", (subject_id,)).fetchone()
            if existing_event and existing_owner is None:
                db.execute("ROLLBACK")
                raise PermissionError("Cannot retroactively attribute an existing event")
            db.execute("INSERT OR IGNORE INTO pac_subject_tenants VALUES (?,?)", (subject_id,tenant_id))
            owner = db.execute("SELECT tenant_id FROM pac_subject_tenants WHERE subject_id=?",
                               (subject_id,)).fetchone()[0]
            if owner != tenant_id:
                db.execute("ROLLBACK")
                raise PermissionError("Subject is bound to another tenant")
            db.commit()

    def route_one(self, tenant_id, event_id):
        """Verify canonical event existence and immutable ownership before export.

        Cross-database delivery is retryable and idempotent, not atomic across DBs.
        """
        self.keyway.identity(tenant_id)
        self.keyway.identity(event_id)
        with self.connect() as db:
            row = db.execute("""SELECT o.event_type,o.subject_id,o.payload,t.tenant_id
                FROM pac_notification_outbox o
                JOIN pac_subject_tenants t ON t.subject_id=o.subject_id
                WHERE o.event_id=?""", (event_id,)).fetchone()
        if row is None or row[3] != tenant_id:
            raise PermissionError("Canonical event ownership unverified")
        event_type, subject_id, _, _ = row
        payload = json.dumps({"tenant_id":tenant_id,"event_type":event_type,
                              "subject_id":subject_id}, sort_keys=True,separators=(",",":"))
        # Keyway checks tenant and deduplicates by subscriber and canonical event ID.
        return self.keyway.enqueue_verified(tenant_id,event_id,payload,tenant_id)
