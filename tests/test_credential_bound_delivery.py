"""Verify canonical event delivery with isolated subscriber signing credentials."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import hmac
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from pac_authoritative_event_router import AuthoritativeEventRouter
from pac_integration_identity import EnrollmentDenied, IntegrationIdentity
from pac_protected_execution import DurableExecutionStore
from pac_subscriber_credentials import CredentialUnavailable
from pac_webhook_keyway import deliver_one


NOW = 9999999999


class CredentialBoundDeliveryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.pac_database = root / "pac.db"
        self.router = AuthoritativeEventRouter(self.pac_database, root / "integration.db")
        self.keyway = self.router.keyway
        self.key_file = root / "wrapping.key"
        fd = os.open(self.key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as key:
            key.write(os.urandom(32))
        self.identity = IntegrationIdentity(self.keyway, self.key_file)
        self.token = self.identity.issue_tenant("alpha")
        self.destination = "https://example.com/alpha"
        self.subscriber, self.key_id, self.secret = self.identity.enroll(
            "alpha", self.token, self.destination
        )

    def route_canonical_event(self):
        self.router.bind_subject("alpha", "execution_a")
        execution = DurableExecutionStore(self.pac_database)
        self.assertTrue(execution.claim("execution_a"))
        execution.complete("execution_a", {"private": "unexported"})
        with closing(sqlite3.connect(self.pac_database)) as db:
            event_id = db.execute("SELECT event_id FROM pac_notification_outbox").fetchone()[0]
        self.router.route_one("alpha", event_id)
        return event_id

    def sql(self, query, values=()):
        with closing(self.keyway.connect()) as db:
            return db.execute(query, values).fetchall()

    def assert_dispatch_denied(self):
        sender = Mock()
        with self.assertRaises(CredentialUnavailable):
            self.identity.deliver_one("alpha", sender_factory=sender, now=NOW)
        sender.assert_not_called()
        self.assertEqual(self.sql("SELECT state,attempts FROM pac_keyway_deliveries"),
                         [("pending", 0)])

    @staticmethod
    def signature(secret, event_id, body, now=NOW):
        message = f"{event_id}.{now}.{body}".encode()
        return "sha256=" + hmac.new(secret, message, hashlib.sha256).hexdigest()

    def test_canonical_fanout_signs_with_the_matching_subscriber_key(self):
        second_destination = "https://example.com/alpha-two"
        _, second_key, second_secret = self.identity.enroll(
            "alpha", self.token, second_destination
        )
        other_token = self.identity.issue_tenant("beta")
        _, _, other_secret = self.identity.enroll(
            "beta", other_token, "https://example.com/beta"
        )
        event_id = self.route_canonical_event()
        self.assertEqual(self.router.route_one("alpha", event_id), 2)
        captured = {}

        def sender_factory(destination):
            def send(payload, headers):
                self.assertNotIn(destination, captured)
                captured[destination] = payload, headers
                return True
            return send

        for _ in range(2):
            result = self.identity.deliver_one("alpha", sender_factory=sender_factory, now=NOW)
            self.assertTrue(result["delivered"] and result["finalized"])
        self.assertIsNone(self.identity.deliver_one("alpha", sender_factory=sender_factory, now=NOW))
        self.assertIsNone(self.identity.deliver_one("beta", sender_factory=sender_factory, now=NOW))
        self.assertEqual(set(captured), {self.destination, second_destination})

        for destination, key_id, secret, other in (
            (self.destination, self.key_id, self.secret, second_secret),
            (second_destination, second_key, second_secret, self.secret),
        ):
            body, headers = captured[destination]
            self.assertEqual(json.loads(body), {"event_type": "execution.completed",
                                               "subject_id": "execution_a", "tenant_id": "alpha"})
            self.assertEqual(headers["X-PAC-Key-ID"], key_id)
            self.assertEqual(headers["X-PAC-Event-ID"], event_id)
            self.assertEqual(headers["X-PAC-Timestamp"], str(NOW))
            signature = headers["X-PAC-Signature"]
            self.assertEqual(signature, self.signature(secret, event_id, body))
            for wrong_key in (other, other_secret):
                self.assertNotEqual(signature, self.signature(wrong_key, event_id, body))
            self.assertNotEqual(signature, self.signature(secret, event_id, body + " "))
            self.assertNotEqual(signature, self.signature(secret, "other", body))

    def test_managed_queue_cannot_be_leased_without_credential_authorization(self):
        self.route_canonical_event()
        with self.assertRaises(CredentialUnavailable):
            self.keyway.claim("alpha", now=NOW)
        sender = Mock()
        with self.assertRaises(CredentialUnavailable):
            deliver_one(self.keyway, "alpha", b"fallback" * 4, sender, now=NOW)
        sender.assert_not_called()
        self.assertEqual(self.sql("SELECT state,attempts FROM pac_keyway_deliveries"),
                         [("pending", 0)])

    def test_invalid_persisted_payload_and_event_id_deny_delivery(self):
        event_id = self.route_canonical_event()
        original = self.sql("SELECT payload FROM pac_keyway_deliveries")[0][0]
        for payload in ('{"tenant_id":"beta"}', '{"tenant_id":"beta","tenant_id":"alpha"}',
                        "{", "[]", b'{"tenant_id":"alpha"}'):
            with self.subTest(payload=payload):
                self.sql("UPDATE pac_keyway_deliveries SET payload=?", (payload,))
                self.assert_dispatch_denied()
        self.sql("UPDATE pac_keyway_deliveries SET event_id=?,payload=?", ("invalid id", original))
        self.assert_dispatch_denied()
        self.sql("UPDATE pac_keyway_deliveries SET event_id=?", (event_id,))
        sender = Mock(return_value=Mock(return_value=True))
        self.assertTrue(self.identity.deliver_one("alpha", sender_factory=sender, now=NOW)["delivered"])

    def test_invalid_persisted_destination_denies_delivery_before_claim(self):
        self.route_canonical_event()
        # Simulate persisted corruption outside the trusted host boundary.
        self.sql("DROP TRIGGER pac_managed_subscription_identity")
        self.sql("UPDATE pac_keyway_subscriptions SET destination='http://example.com/alpha'")
        self.assert_dispatch_denied()

    def test_missing_or_rebound_credential_never_authorizes_a_canonical_event(self):
        self.route_canonical_event()
        other, _, _ = self.identity.enroll("alpha", self.token, "https://example.com/other")
        self.sql("UPDATE pac_subscriber_credentials SET secret=(SELECT secret FROM "
                 "pac_subscriber_credentials WHERE subscription_id=?) WHERE subscription_id=?",
                 (other, self.subscriber))
        self.assert_dispatch_denied()
        self.sql("DELETE FROM pac_subscriber_credentials WHERE subscription_id=?", (self.subscriber,))
        self.assert_dispatch_denied()

    def test_rotation_between_claim_and_dispatch_uses_latest_signing_key(self):
        event_id = self.route_canonical_event()
        send = Mock(return_value=True)
        rotated = []

        def factory(destination):
            self.assertEqual(destination, self.destination)
            self.assertEqual(self.sql("SELECT state FROM pac_keyway_deliveries"), [("leased",)])
            rotated.append(self.identity.rotate("alpha", self.token, self.subscriber))
            rotated.append(self.identity.rotate("alpha", self.token, self.subscriber))
            return send

        outcome = self.identity.deliver_one("alpha", sender_factory=factory, now=NOW)
        self.assertTrue(outcome["delivered"] and outcome["finalized"])
        send.assert_called_once()
        body, headers = send.call_args.args
        latest_id, latest_secret = rotated[-1]
        self.assertEqual(headers["X-PAC-Key-ID"], latest_id)
        self.assertEqual(headers["X-PAC-Signature"], self.signature(latest_secret, event_id, body))
        for stale_secret in (self.secret, rotated[0][1]):
            self.assertNotEqual(headers["X-PAC-Signature"], self.signature(stale_secret, event_id, body))

    def test_retry_after_rotation_loads_current_key(self):
        event_id = self.route_canonical_event()
        send = Mock(side_effect=[False, True])
        factory = Mock(return_value=send)
        first = self.identity.deliver_one("alpha", sender_factory=factory, now=NOW)
        self.assertFalse(first["delivered"])
        self.assertTrue(first["finalized"])
        current_id, current_secret = self.identity.rotate("alpha", self.token, self.subscriber)
        second = self.identity.deliver_one("alpha", sender_factory=factory, now=NOW + 2)
        self.assertTrue(second["delivered"] and second["finalized"])
        old_body, old_headers = send.call_args_list[0].args
        body, headers = send.call_args_list[1].args
        self.assertEqual(body, old_body)
        self.assertEqual(old_headers["X-PAC-Key-ID"], self.key_id)
        self.assertEqual(headers["X-PAC-Key-ID"], current_id)
        self.assertEqual(headers["X-PAC-Signature"], self.signature(current_secret, event_id, body, NOW + 2))
        self.assertEqual(self.sql("SELECT state,attempts FROM pac_keyway_deliveries"), [("delivered", 2)])

    def test_corrupt_rotated_key_after_claim_denies_transport(self):
        self.route_canonical_event()
        send = Mock()

        def factory(destination):
            self.identity.rotate("alpha", self.token, self.subscriber)
            self.sql("UPDATE pac_subscriber_credentials SET secret=?", (b"corrupt",))
            return send

        with self.assertRaises(CredentialUnavailable):
            self.identity.deliver_one("alpha", sender_factory=factory, now=NOW)
        send.assert_not_called()
        self.assertEqual(self.sql("SELECT state,attempts FROM pac_keyway_deliveries"), [("leased", 1)])

    def test_dispatch_rejects_expired_lease_using_current_clock(self):
        self.route_canonical_event()
        send = Mock()
        with patch("pac_webhook_keyway.time.time", side_effect=[NOW, NOW + 30]):
            with self.assertRaisesRegex(CredentialUnavailable, "dispatch authorization"):
                self.identity.deliver_one("alpha", sender_factory=Mock(return_value=send))
        send.assert_not_called()
        self.assertEqual(self.sql("SELECT state,attempts FROM pac_keyway_deliveries"), [("leased", 1)])

    def test_a_reclaimed_job_cannot_dispatch_from_stale_attempt(self):
        self.route_canonical_event()
        stale_send = Mock()
        current_send = Mock(return_value=True)

        def factory(destination):
            result = self.identity.deliver_one(
                "alpha", sender_factory=Mock(return_value=current_send), now=NOW + 30
            )
            self.assertTrue(result["delivered"] and result["finalized"])
            return stale_send

        with self.assertRaisesRegex(CredentialUnavailable, "dispatch authorization"):
            self.identity.deliver_one("alpha", sender_factory=factory, now=NOW)
        stale_send.assert_not_called()
        current_send.assert_called_once()
        self.assertEqual(self.sql("SELECT state,attempts FROM pac_keyway_deliveries"), [("delivered", 2)])

    def test_revocation_after_claim_blocks_dispatch_and_clears_lease(self):
        self.route_canonical_event()
        send = Mock()

        def factory(destination):
            self.assertEqual(self.sql("SELECT state,lease_until FROM pac_keyway_deliveries"),
                             [("leased", NOW + 30)])
            self.identity.revoke("alpha", self.token, self.subscriber)
            return send

        with self.assertRaisesRegex(CredentialUnavailable, "dispatch authorization"):
            self.identity.deliver_one("alpha", sender_factory=factory, now=NOW)
        send.assert_not_called()
        self.assertEqual(self.sql("SELECT state,lease_until FROM pac_keyway_deliveries"),
                         [("dead", None)])
        self.assertEqual(self.sql("SELECT key_id FROM pac_subscriber_credentials"), [])
        self.assertIsNone(self.identity.deliver_one("alpha", sender_factory=Mock(), now=NOW + 30))

    def test_revocation_after_dispatch_authorization_fences_sender_result(self):
        self.identity.revoke("alpha", self.token, self.subscriber)
        for delivered in (True, False):
            with self.subTest(delivered=delivered):
                destination = f"https://example.com/{delivered}"
                subscriber, _, _ = self.identity.enroll("alpha", self.token, destination)
                payload = '{"tenant_id":"alpha"}'
                event_id = f"authorized-{delivered}"
                self.keyway.enqueue_verified("alpha", event_id, payload, "alpha")

                def send(body, headers):
                    self.assertEqual(headers["X-PAC-Event-ID"], event_id)
                    self.identity.revoke("alpha", self.token, subscriber)
                    return delivered

                result = self.identity.deliver_one("alpha", sender_factory=lambda _: send, now=NOW)
                self.assertEqual((result["delivered"], result["finalized"]), (delivered, False))
                self.assertEqual(self.sql("""SELECT state,lease_until FROM pac_keyway_deliveries
                    WHERE subscription_id=?""", (subscriber,)), [("dead", None)])

    def test_revocation_survives_restart_without_blocking_sibling(self):
        sibling_destination = "https://example.com/sibling"
        sibling, sibling_key, _ = self.identity.enroll("alpha", self.token, sibling_destination)
        event = self.route_canonical_event()
        self.identity.revoke("alpha", self.token, self.subscriber)
        child = """
import sys
from pac_integration_identity import IntegrationIdentity
from pac_webhook_keyway import WebhookKeyway

def factory(destination):
    assert destination == sys.argv[3]
    def send(payload, headers):
        assert headers["X-PAC-Key-ID"] == sys.argv[4]
        return True
    return send

identity = IntegrationIdentity(WebhookKeyway(sys.argv[1]), sys.argv[2])
result = identity.deliver_one("alpha", sender_factory=factory, now=9999999999)
assert result["delivered"] and result["finalized"]
assert identity.deliver_one("alpha", sender_factory=factory, now=9999999999) is None
"""
        subprocess.run([sys.executable, "-c", child, self.keyway.path, str(self.key_file),
                        sibling_destination, sibling_key], timeout=20, check=True)
        self.assertEqual(self.sql("SELECT subscription_id FROM pac_subscriber_credentials"),
                         [(sibling,)])
        self.assertEqual(dict(self.sql("""SELECT subscription_id,state FROM pac_keyway_deliveries
            WHERE event_id=?""", (event,))), {self.subscriber: "dead", sibling: "delivered"})
        self.assertEqual(self.sql("""SELECT COUNT(*) FROM pac_enrollment_audit
            WHERE event='subscriber_revoked'"""), [(1,)])

    def test_failed_credential_removal_rolls_back_revocation(self):
        self.route_canonical_event()
        self.sql("""CREATE TRIGGER keep_credential BEFORE DELETE ON pac_subscriber_credentials
            BEGIN SELECT RAISE(IGNORE); END""")
        with self.assertRaises(CredentialUnavailable):
            self.identity.revoke("alpha", self.token, self.subscriber)
        self.assertEqual(self.sql("SELECT enabled FROM pac_keyway_subscriptions"), [(1,)])
        self.assertEqual(self.sql("SELECT key_id FROM pac_subscriber_credentials"), [(self.key_id,)])
        self.assertEqual(self.sql("SELECT state FROM pac_keyway_deliveries"), [("pending",)])
        self.assertEqual(self.sql("""SELECT COUNT(*) FROM pac_enrollment_audit
            WHERE event='subscriber_revoked'"""), [(0,)])

    def test_invalid_head_job_is_tenant_local_and_revocation_unblocks_sibling(self):
        sibling, sibling_key, _ = self.identity.enroll(
            "alpha", self.token, "https://example.com/alpha-sibling"
        )
        beta_token = self.identity.issue_tenant("beta")
        _, beta_key, _ = self.identity.enroll("beta", beta_token, "https://example.com/beta")
        event_id = self.route_canonical_event()
        self.sql("UPDATE pac_keyway_deliveries SET payload=? WHERE subscription_id=?",
                 ('{"tenant_id":"beta"}', self.subscriber))
        self.keyway.enqueue_verified("beta", "beta-event", '{"tenant_id":"beta"}', "beta")

        sender = Mock(return_value=Mock(return_value=True))
        with self.assertRaises(CredentialUnavailable):
            self.identity.deliver_one("alpha", sender_factory=sender, now=NOW)
        sender.assert_not_called()
        self.assertEqual(self.sql("""SELECT state,attempts FROM pac_keyway_deliveries
            WHERE tenant_id='alpha' ORDER BY rowid"""), [("pending", 0), ("pending", 0)])
        with self.assertRaises(EnrollmentDenied):
            self.identity.revoke("alpha", beta_token, self.subscriber)

        self.assertTrue(self.identity.deliver_one("beta", sender_factory=sender, now=NOW)["delivered"])
        self.assertEqual(sender.return_value.call_args.args[1]["X-PAC-Key-ID"], beta_key)
        self.assertEqual(DurableExecutionStore(self.pac_database).state("execution_a"), "completed")
        self.identity.revoke("alpha", self.token, self.subscriber)
        self.assertTrue(self.identity.deliver_one("alpha", sender_factory=sender, now=NOW)["delivered"])
        headers = sender.return_value.call_args.args[1]
        self.assertEqual((headers["X-PAC-Event-ID"], headers["X-PAC-Key-ID"]),
                         (event_id, sibling_key))
        self.assertEqual(dict(self.sql("""SELECT subscription_id,state FROM pac_keyway_deliveries
            WHERE tenant_id='alpha'""")), {self.subscriber: "dead", sibling: "delivered"})

    def test_unavailable_mount_after_claim_recovers_with_only_current_key(self):
        event_id = self.route_canonical_event()
        send = Mock(return_value=True)
        original = self.key_file.with_suffix(".offline")

        def factory(destination):
            self.key_file.rename(original)
            return send

        try:
            with self.assertRaises(CredentialUnavailable) as caught:
                self.identity.deliver_one("alpha", sender_factory=factory, now=NOW)
            self.assertNotIn(str(self.key_file), str(caught.exception))
            self.assertIsNone(caught.exception.__context__)
            send.assert_not_called()
            self.assertEqual(self.sql("SELECT state,attempts FROM pac_keyway_deliveries"),
                             [("leased", 1)])
        finally:
            if original.exists():
                original.rename(self.key_file)

        key_id, current = self.identity.rotate("alpha", self.token, self.subscriber)
        factory = Mock(return_value=send)
        self.assertIsNone(self.identity.deliver_one("alpha", sender_factory=factory, now=NOW + 29))
        factory.assert_not_called()
        outcome = self.identity.deliver_one("alpha", sender_factory=factory, now=NOW + 30)
        self.assertTrue(outcome["delivered"] and outcome["finalized"])
        send.assert_called_once()
        body, headers = send.call_args.args
        self.assertEqual(headers["X-PAC-Key-ID"], key_id)
        self.assertEqual(headers["X-PAC-Signature"], self.signature(current, event_id, body, NOW + 30))
        self.assertEqual(self.sql("SELECT state,attempts FROM pac_keyway_deliveries"),
                         [("delivered", 2)])

    def test_concurrent_rotation_then_revocation_denies_already_leased_worker(self):
        self.route_canonical_event()
        leased, release = threading.Event(), threading.Event()
        send = Mock()

        def factory(destination):
            leased.set()
            if not release.wait(5):
                raise TimeoutError("Delivery test did not release leased worker")
            return send

        with ThreadPoolExecutor(max_workers=1) as workers:
            dispatch = workers.submit(self.identity.deliver_one, "alpha", sender_factory=factory, now=NOW)
            try:
                self.assertTrue(leased.wait(5))
                self.identity.rotate("alpha", self.token, self.subscriber)
                self.identity.revoke("alpha", self.token, self.subscriber)
            finally:
                release.set()
            with self.assertRaisesRegex(CredentialUnavailable, "dispatch authorization"):
                dispatch.result(timeout=10)
        send.assert_not_called()
        self.assertEqual(self.sql("SELECT state,attempts,lease_until FROM pac_keyway_deliveries"),
                         [("dead", 1, None)])
        self.assertEqual(self.sql("SELECT key_id FROM pac_subscriber_credentials"), [])
        self.assertEqual(self.sql("""SELECT event FROM pac_enrollment_audit
            WHERE event IN ('subscriber_key_rotated', 'subscriber_revoked') ORDER BY sequence"""),
                         [("subscriber_key_rotated",), ("subscriber_revoked",)])
