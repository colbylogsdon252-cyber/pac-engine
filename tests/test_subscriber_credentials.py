"""Isolated tests for the optional subscriber signing store."""

from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import traceback
import unittest
from unittest.mock import Mock, patch

from pac_integration_identity import IntegrationIdentity
from pac_notification_outbox import signed_headers
from pac_subscriber_credentials import CredentialUnavailable
from pac_webhook_keyway import WebhookKeyway, deliver_one


NOW = 9999999999
PAYLOAD = '{"tenant_id":"alpha"}'


class SubscriberCredentialTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.database = self.root / "keyway.db"
        self.key = self.root / "private-wrapping-key"
        self.key.write_bytes(os.urandom(32))
        self.key.chmod(0o600)
        self.keyway = WebhookKeyway(self.database)
        self.identity = IntegrationIdentity(self.keyway, self.key)
        self.token = self.identity.issue_tenant("alpha")
        self.subscriber, self.key_id, self.secret = self.identity.enroll(
            "alpha", self.token, "https://example.com/alpha"
        )
        self.keyway.enqueue_verified("alpha", "event", PAYLOAD, "alpha")

    def execute(self, statement, parameters=()):
        with closing(self.keyway.connect()) as db:
            return db.execute(statement, parameters).fetchall()

    def assert_denied(self, identity=None):
        sender = Mock()
        stdout, stderr = StringIO(), StringIO()
        with self.assertNoLogs(level="DEBUG"), redirect_stdout(stdout), redirect_stderr(stderr):
            with self.assertRaisesRegex(CredentialUnavailable, "^Subscriber credential") as caught:
                try:
                    (identity or self.identity).deliver_one("alpha", sender_factory=sender, now=NOW)
                except CredentialUnavailable:
                    diagnostic = traceback.format_exc()
                    raise
        sender.assert_not_called()
        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(stderr.getvalue(), "")
        self.assertNotIn(str(self.key), diagnostic)
        self.assertNotIn(self.secret.hex(), diagnostic)
        self.assertNotIn(repr(self.secret), diagnostic)
        self.assertIsNone(caught.exception.__context__)

    def assert_unclaimed(self):
        self.assertEqual(self.execute("SELECT state,attempts FROM pac_keyway_deliveries"),
                         [("pending", 0)])

    def test_encrypted_on_disk_and_signed_after_fresh_process(self):
        with closing(self.keyway.connect()) as db:
            stored, encrypted = db.execute("SELECT secret,encrypted FROM pac_subscriber_credentials").fetchone()
            self.assertEqual(encrypted, 1)
            self.assertEqual(len(stored), 61)
            for path in self.root.glob("keyway.db*"):
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                self.assertNotIn(self.secret, path.read_bytes())
                self.assertNotIn(self.key.read_bytes(), path.read_bytes())
        # Pass only file paths to the child and return a signature computed there.
        result = subprocess.run(
            [sys.executable, "-c", """
import json
import sys
from pac_integration_identity import IntegrationIdentity
from pac_webhook_keyway import WebhookKeyway

def sender(destination):
    def send(payload, headers):
        print(json.dumps(headers))
        return True
    return send

identity = IntegrationIdentity(WebhookKeyway(sys.argv[1]), sys.argv[2])
result = identity.deliver_one("alpha", sender_factory=sender, now=9999999999)
assert result["delivered"] and result["finalized"]
""", str(self.database), str(self.key)],
            check=True, capture_output=True, text=True, timeout=20,
            cwd=Path(__file__).resolve().parents[1],
        )
        expected = signed_headers("event", PAYLOAD, self.secret, timestamp=NOW)
        expected["X-PAC-Key-ID"] = self.key_id
        self.assertEqual(json.loads(result.stdout), expected)
        self.assertEqual(result.stderr, "")

    def test_missing_wrong_malformed_or_unsafe_wrapping_key(self):
        with self.key.open("rb") as handle:
            original = handle.read()
        self.key.unlink()
        self.assert_denied()
        self.key.write_bytes(b"short")
        self.key.chmod(0o600)
        self.assert_denied()
        self.key.write_bytes(os.urandom(32))
        self.assert_denied()
        self.key.write_bytes(original)
        for mode in (0o000, 0o644):
            self.key.chmod(mode)
            self.assert_denied()
        self.key.chmod(0o600)
        link = self.root / "link"
        link.symlink_to(self.key)
        self.assert_denied(IntegrationIdentity(self.keyway, link))
        self.assert_unclaimed()

    def test_wrong_owner_and_database_access_failure_are_sanitized(self):
        import pac_subscriber_credentials
        with patch.object(pac_subscriber_credentials.os, "geteuid", return_value=os.geteuid() + 1):
            self.assert_denied()
        with patch.object(self.keyway, "connect", side_effect=sqlite3.OperationalError(str(self.key))):
            self.assert_denied()
        self.database.chmod(0o644)
        self.assert_denied()
        self.database.chmod(0o600)
        with closing(self.keyway.connect()) as db:
            db.execute("UPDATE pac_keyway_deliveries SET attempts=0")
            wal = self.database.with_name(self.database.name + "-wal")
            wal.chmod(0o644)
            try:
                self.assert_denied()
            finally:
                wal.chmod(0o600)
        self.assert_unclaimed()

    def test_missing_corrupt_and_cross_tenant_credentials_deny_delivery(self):
        envelope = self.execute("SELECT secret FROM pac_subscriber_credentials")[0][0]
        corrupt = envelope[:-1] + bytes([envelope[-1] ^ 1])
        for value in (b"bad", corrupt):
            self.execute("UPDATE pac_subscriber_credentials SET secret=?", (value,))
            self.assert_denied()
        self.execute("UPDATE pac_subscriber_credentials SET secret=?,tenant_id='beta'", (envelope,))
        self.assert_denied()
        self.execute("DELETE FROM pac_subscriber_credentials")
        self.assert_denied()
        self.assert_unclaimed()

    def test_envelope_bound_to_subscriber_and_key_id(self):
        other, other_key, _ = self.identity.enroll("alpha", self.token, "https://example.com/other")
        self.execute("""UPDATE pac_subscriber_credentials SET secret=(
            SELECT secret FROM pac_subscriber_credentials WHERE subscription_id=?), key_id=?
            WHERE subscription_id=?""", (other, other_key, self.subscriber))
        self.assert_denied()
        self.assert_unclaimed()

    def test_managed_database_denies_external_key_even_when_credentials_missing(self):
        sender = Mock()
        self.execute("DROP TABLE pac_subscriber_credentials")
        with self.assertRaises(CredentialUnavailable):
            deliver_one(self.keyway, "alpha", b"x" * 32, sender, now=NOW)
        self.assert_denied()
        sender.assert_not_called()
        self.assert_unclaimed()

    def test_rotation_revocation_and_tenant_authorization(self):
        token = self.identity.issue_tenant("beta")
        with self.assertRaises(PermissionError):
            self.identity.enroll("alpha", token, "https://example.com/other")
        with self.assertRaises(PermissionError):
            self.identity.rotate("beta", token, self.subscriber)
        with self.assertRaises(PermissionError):
            self.identity.revoke("alpha", token, self.subscriber)
        new_key, new_secret = self.identity.rotate("alpha", self.token, self.subscriber)
        sender = Mock(return_value=Mock(return_value=True))
        self.identity.deliver_one("alpha", sender_factory=sender, now=NOW)
        expected = signed_headers("event", PAYLOAD, new_secret, timestamp=NOW)
        expected["X-PAC-Key-ID"] = new_key
        sender.return_value.assert_called_once_with(PAYLOAD, expected)
        self.keyway.enqueue_verified("alpha", "another", PAYLOAD, "alpha")
        self.identity.revoke("alpha", self.token, self.subscriber)
        sender.reset_mock()
        self.assertIsNone(self.identity.deliver_one("alpha", sender_factory=sender, now=NOW))
        sender.assert_not_called()

    def test_plaintext_legacy_row_requires_credential_rotation(self):
        self.execute("ALTER TABLE pac_subscriber_credentials DROP COLUMN encrypted")
        self.execute("UPDATE pac_subscriber_credentials SET secret=?", (self.secret,))
        self.identity = IntegrationIdentity(self.keyway, self.key)
        self.assertEqual(self.execute("SELECT secret,encrypted FROM pac_subscriber_credentials"),
                         [(b"", 0)])
        self.assert_denied()
        key_id, new_secret = self.identity.rotate("alpha", self.token, self.subscriber)
        self.assertNotEqual(new_secret, self.secret)
        sender = Mock(return_value=Mock(return_value=True))
        self.identity.deliver_one("alpha", sender_factory=sender, now=NOW)
        self.assertEqual(sender.return_value.call_args.args[1]["X-PAC-Key-ID"], key_id)

    def test_enrollment_rolls_back_on_key_failure(self):
        self.key.unlink()
        with self.assertRaises(CredentialUnavailable):
            self.identity.enroll("alpha", self.token, "https://example.com/other")
        self.assertEqual(self.execute("SELECT count(*) FROM pac_keyway_subscriptions"), [(1,)])
