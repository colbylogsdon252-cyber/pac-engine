"""Security and persistence regression tests for managed enrollment."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from pac_integration_identity import EnrollmentDenied, IntegrationIdentity
from pac_subscriber_credentials import CredentialUnavailable
from pac_webhook_keyway import WebhookKeyway


DESTINATION = "https://example.com/alpha"


class EnrollmentIdentityTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / "integration.db"
        self.key_path = self.root / "wrapping.key"
        fd = os.open(self.key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as key:
            key.write(os.urandom(32))
        self.keyway = WebhookKeyway(self.path)
        self.identity = IntegrationIdentity(self.keyway, self.key_path)
        self.token = self.identity.issue_tenant("alpha")

    def sql(self, statement, values=()):
        with closing(self.keyway.connect()) as db:
            return db.execute(statement, values).fetchall()

    def assert_no_subscriber(self):
        self.assertEqual(self.sql("SELECT COUNT(*) FROM pac_keyway_subscriptions"), [(0,)])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM pac_subscriber_credentials"), [(0,)])

    def assert_mgmt_denied(self, token, subscriber):
        for operation in (self.identity.rotate, self.identity.revoke):
            with self.assertRaises(EnrollmentDenied):
                operation("alpha", token, subscriber)

    def test_valid_enrollment_binds_subscriber(self):
        subscriber, key_id, secret = self.identity.enroll("alpha", self.token, DESTINATION)
        self.assertEqual(len(secret), 32)
        self.assertEqual(self.sql("SELECT subscription_id,tenant_id,destination FROM pac_keyway_subscriptions"),
                         [(subscriber, "alpha", DESTINATION)])
        self.assertEqual(self.sql("SELECT key_id,encrypted FROM pac_subscriber_credentials"), [(key_id, 1)])

    def test_invalid_credentials_deny_enrollment_without_side_effects(self):
        for token in (None, "", b"x" * 43, "?", "x" * 43):
            with self.subTest(token_type=type(token)), self.assertRaises(EnrollmentDenied):
                self.identity.enroll("alpha", token, DESTINATION)
        self.assert_no_subscriber()

    def test_expiry_boundary_rejects_enrollment_and_management(self):
        with patch("pac_integration_identity.time.time", return_value=1000):
            token = self.identity.rotate_tenant("alpha", ttl_seconds=10)
        with patch("pac_integration_identity.time.time", return_value=1009):
            subscriber, _, _ = self.identity.enroll("alpha", token, DESTINATION)
        with patch("pac_integration_identity.time.time", return_value=1010):
            with self.assertRaises(EnrollmentDenied):
                self.identity.enroll("alpha", token, DESTINATION + "-other")
            self.assert_mgmt_denied(token, subscriber)

    def test_rotation_and_revocation_invalidate_previous_authority(self):
        subscriber, _, _ = self.identity.enroll("alpha", self.token, DESTINATION)
        rotated = self.identity.rotate_tenant("alpha")
        with self.assertRaises(EnrollmentDenied):
            self.identity.enroll("alpha", self.token, DESTINATION + "-other")
        self.assert_mgmt_denied(self.token, subscriber)
        self.identity.rotate("alpha", rotated, subscriber)
        self.identity.revoke_tenant("alpha")
        with self.assertRaises(EnrollmentDenied):
            self.identity.enroll("alpha", rotated, DESTINATION + "-other")
        self.assert_mgmt_denied(rotated, subscriber)
        with self.assertRaises(EnrollmentDenied):
            self.identity.rotate_tenant("alpha")
        with self.assertRaises(EnrollmentDenied):
            self.identity.issue_tenant("alpha")

    def test_owner_operation_requires_local_authority(self):
        unsafe_owner = IntegrationIdentity(self.keyway, self.root / "nonexistent")
        for operation, tenant in ((unsafe_owner.issue_tenant, "beta"),
                                  (unsafe_owner.rotate_tenant, "alpha"),
                                  (unsafe_owner.revoke_tenant, "alpha")):
            with self.assertRaises(EnrollmentDenied):
                operation(tenant)
        self.assertEqual(self.sql("SELECT tenant_id,enabled FROM pac_integration_identity"), [("alpha", 1)])
        self.assertEqual(self.sql("""SELECT COUNT(*) FROM pac_enrollment_audit
            WHERE reason='owner_authority_unavailable' AND event='authorization_denied'"""), [(3,)])

    def test_cross_tenant_enrollment_and_management_denied(self):
        other = self.identity.issue_tenant("beta")
        with self.assertRaises(EnrollmentDenied):
            self.identity.enroll("alpha", other, DESTINATION)
        subscriber, key_id, _ = self.identity.enroll("alpha", self.token, DESTINATION)
        for operation in (self.identity.rotate, self.identity.revoke):
            with self.assertRaises(EnrollmentDenied):
                operation("beta", other, subscriber)
        self.assertEqual(self.sql("SELECT key_id FROM pac_subscriber_credentials"), [(key_id,)])

    def test_duplicate_and_revoked_subscriber_cannot_be_replaced(self):
        subscriber, key_id, _ = self.identity.enroll("alpha", self.token, DESTINATION)
        with self.assertRaises(EnrollmentDenied):
            self.identity.enroll("alpha", self.token, DESTINATION)
        self.assertEqual(self.sql("SELECT key_id FROM pac_subscriber_credentials"), [(key_id,)])
        self.identity.revoke("alpha", self.token, subscriber)
        with self.assertRaises(EnrollmentDenied):
            self.identity.enroll("alpha", self.token, DESTINATION)
        with self.assertRaises(sqlite3.IntegrityError):
            self.sql("UPDATE pac_keyway_subscriptions SET enabled=1")
        with self.assertRaises(sqlite3.IntegrityError):
            self.sql("UPDATE pac_keyway_subscriptions SET tenant_id='beta'")
        self.assertEqual(self.sql("SELECT subscription_id,enabled FROM pac_keyway_subscriptions"),
                         [(subscriber, 0)])

    def test_legacy_keyway_methods_are_guarded_only_on_managed_databases(self):
        subscriber, _, _ = self.identity.enroll("alpha", self.token, DESTINATION)
        with self.assertRaises(PermissionError):
            self.keyway.revoke("alpha", subscriber)
        with self.assertRaises(PermissionError):
            self.keyway.provision("alpha", DESTINATION + "-other")
        self.assertEqual(self.sql("SELECT enabled FROM pac_keyway_subscriptions"), [(1,)])
        self.assertEqual(self.sql("""SELECT operation FROM pac_enrollment_audit
            WHERE event='unauthorized_management_attempt' ORDER BY sequence"""),
                         [("standalone_revoke",), ("standalone_provision",)])
        standalone = WebhookKeyway(self.root / "standalone.db")
        standalone_subscriber = standalone.provision("alpha", DESTINATION)
        self.assertTrue(standalone.revoke("alpha", standalone_subscriber))

    def test_inconsistent_subscriber_or_tenant_authority_denies_mutation(self):
        subscriber, _, _ = self.identity.enroll("alpha", self.token, DESTINATION)
        self.sql("UPDATE pac_subscriber_credentials SET tenant_id='beta'")
        self.assert_mgmt_denied(self.token, subscriber)
        self.sql("UPDATE pac_integration_identity SET expires_at='invalid'")
        with self.assertRaises(EnrollmentDenied):
            self.identity.enroll("alpha", self.token, DESTINATION + "-other")
        self.assertEqual(self.sql("SELECT enabled FROM pac_keyway_subscriptions"), [(1,)])

    def test_invalid_destination_and_storage_failure_leave_no_partial_state(self):
        with self.assertRaises(EnrollmentDenied):
            self.identity.enroll("alpha", self.token, "http://example.com/alpha")
        self.key_path.unlink()
        with self.assertRaises(CredentialUnavailable):
            self.identity.enroll("alpha", self.token, DESTINATION)
        self.assert_no_subscriber()

    def test_audit_failure_rolls_back_enrollment_and_token_rotation(self):
        self.sql("DROP TABLE pac_enrollment_audit")
        with self.assertRaises(CredentialUnavailable):
            self.identity.enroll("alpha", self.token, DESTINATION)
        with self.assertRaises(CredentialUnavailable):
            self.identity.rotate_tenant("alpha")
        self.assert_no_subscriber()
        restarted = IntegrationIdentity(self.keyway, self.key_path)
        restarted.enroll("alpha", self.token, DESTINATION)

    def test_legacy_credential_without_expiry_requires_owner_rotation(self):
        self.sql("ALTER TABLE pac_integration_identity DROP COLUMN expires_at")
        restarted = IntegrationIdentity(self.keyway, self.key_path)
        with self.assertRaises(EnrollmentDenied):
            restarted.enroll("alpha", self.token, DESTINATION)
        token = restarted.rotate_tenant("alpha")
        restarted.enroll("alpha", token, DESTINATION)

    def test_lifecycle_and_audit_persist_after_process_restart(self):
        current = self.identity.rotate_tenant("alpha")
        revoked = self.identity.issue_tenant("beta")
        self.identity.revoke_tenant("beta")
        with patch("pac_integration_identity.time.time", return_value=1000):
            expired = self.identity.issue_tenant("gamma", ttl_seconds=1)
        child = """
import json, sys
from pac_integration_identity import EnrollmentDenied, IntegrationIdentity
from pac_webhook_keyway import WebhookKeyway
identity = IntegrationIdentity(WebhookKeyway(sys.argv[1]), sys.argv[2])
previous, current, revoked, expired = json.load(sys.stdin)
destination = 'https://example.com/hook'
for tenant, token in [('alpha', previous), ('beta', revoked), ('gamma', expired)]:
    try:
        identity.enroll(tenant, token, destination)
    except EnrollmentDenied:
        continue
    raise AssertionError('Persisted authority accepted invalid credential')
identity.enroll('alpha', current, destination)
"""
        result = subprocess.run([sys.executable, "-c", child, str(self.path), str(self.key_path)],
                                input=json.dumps([self.token, current, revoked, expired]), text=True,
                                capture_output=True, timeout=20, check=True)
        self.assertEqual((result.stdout, result.stderr), ("", ""))
        self.assertEqual(self.sql("SELECT event FROM pac_enrollment_audit ORDER BY sequence"), [
            ("credential_issued",), ("credential_rotated",), ("credential_issued",),
            ("credential_revoked",), ("credential_issued",), ("authorization_denied",),
            ("authorization_denied",), ("authorization_denied",), ("subscriber_enrolled",),
        ])

    def test_diagnostics_and_audit_exclude_credentials_and_caller_input(self):
        stdout, stderr = StringIO(), StringIO()
        subscriber, _, secret = self.identity.enroll("alpha", self.token, DESTINATION)
        with self.assertNoLogs(level="DEBUG"), redirect_stdout(stdout), redirect_stderr(stderr):
            with self.assertRaises(EnrollmentDenied) as caught:
                self.identity.rotate("alpha", self.token, self.token)
        audit = json.dumps(self.sql("SELECT * FROM pac_enrollment_audit ORDER BY sequence"))
        diagnostic = audit + str(caught.exception) + stdout.getvalue() + stderr.getvalue()
        self.assertEqual((stdout.getvalue(), stderr.getvalue()), ("", ""))
        for value in (self.token, hashlib.sha256(self.token.encode()).hexdigest(),
                      secret.hex(), subscriber, DESTINATION):
            self.assertNotIn(value, diagnostic)
        self.assertIn("unauthorized_management_attempt", audit)

    def assert_concurrent_ordering(self, authority_method, enrollment_first):
        tenant = f"{authority_method}_{enrollment_first}"
        token = self.identity.issue_tenant(tenant)
        acquired, competing, release = threading.Event(), threading.Event(), threading.Event()

        def enrollment():
            return self.identity.enroll(tenant, token, DESTINATION)

        def authority_change():
            return getattr(self.identity, authority_method)(tenant)

        first, second = (enrollment, authority_change) if enrollment_first else (authority_change, enrollment)
        hook = "authenticate" if enrollment_first else "_require_owner"
        original = getattr(self.identity, hook)

        def hold_first(*args):
            result = original(*args)
            acquired.set()
            if not release.wait(5):
                raise TimeoutError("First transaction was not released")
            return result

        connect = self.keyway.connect
        role = threading.local()

        def trace(statement):
            if statement == "BEGIN IMMEDIATE":
                competing.set()

        def observe_connection():
            db = connect()
            if getattr(role, "contender", False):
                db.set_trace_callback(trace)
            return db

        def run_second():
            role.contender = True
            return second()

        with (patch.object(self.identity, hook, side_effect=hold_first),
              patch.object(self.keyway, "connect", side_effect=observe_connection)):
            with ThreadPoolExecutor(2) as workers:
                first_result = workers.submit(first)
                try:
                    self.assertTrue(acquired.wait(5))
                    second_result = workers.submit(run_second)
                    self.assertTrue(competing.wait(5))
                finally:
                    release.set()
                first_result.result(timeout=10)
                if enrollment_first:
                    second_result.result(timeout=10)
                else:
                    with self.assertRaises(EnrollmentDenied):
                        second_result.result(timeout=10)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM pac_keyway_subscriptions WHERE tenant_id=?",
                                  (tenant,)), [(int(enrollment_first),)])

    def test_enrollment_and_revocation_serialize(self):
        for enrollment_first in (True, False):
            with self.subTest(enrollment_first=enrollment_first):
                self.assert_concurrent_ordering("revoke_tenant", enrollment_first)

    def test_enrollment_and_rotation_serialize(self):
        for enrollment_first in (True, False):
            with self.subTest(enrollment_first=enrollment_first):
                self.assert_concurrent_ordering("rotate_tenant", enrollment_first)
