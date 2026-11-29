"""Verify explicit opt-in and separation of webhook and core PAC storage."""

from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock

from pac_authoritative_event_router import AuthoritativeEventRouter
from pac_integration_identity import EnrollmentDenied, IntegrationIdentity
from pac_protected_execution import DurableExecutionStore
from pac_subscriber_credentials import CredentialUnavailable
from pac_webhook_keyway import WebhookKeyway


class OptionalIntegrationBoundaryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    @staticmethod
    def schema(path):
        with closing(sqlite3.connect(path)) as db:
            return db.execute("SELECT name FROM sqlite_schema ORDER BY name").fetchall()

    def test_same_database_paths_and_aliases_are_rejected_without_schema_changes(self):
        database = self.root / "pac.db"
        with self.assertRaisesRegex(ValueError, "separate databases"):
            AuthoritativeEventRouter(database, database)
        self.assertFalse(database.exists())
        DurableExecutionStore(database)
        baseline = self.schema(database)
        symlink, hardlink = self.root / "symlink.db", self.root / "hardlink.db"
        symlink.symlink_to(database)
        os.link(database, hardlink)
        for alias in (symlink, hardlink):
            with self.subTest(alias=alias.name), self.assertRaisesRegex(ValueError, "separate databases"):
                AuthoritativeEventRouter(database, alias)
        self.assertEqual(self.schema(database), baseline)

    def test_existing_databases_reject_the_opposite_role(self):
        canonical, integration = self.root / "pac.db", self.root / "keyway.db"
        DurableExecutionStore(canonical)
        WebhookKeyway(integration)
        baseline_canonical, baseline_integration = self.schema(canonical), self.schema(integration)
        with self.assertRaisesRegex(ValueError, "dedicated database"):
            WebhookKeyway(canonical)
        with self.assertRaisesRegex(ValueError, "separate canonical database"):
            AuthoritativeEventRouter(integration, canonical)
        self.assertEqual(self.schema(canonical), baseline_canonical)
        self.assertEqual(self.schema(integration), baseline_integration)

    def test_core_startup_validation_and_protected_execution_without_integration_imports(self):
        child = """
import importlib.abc
import sqlite3
import sys
import time

class BlockIntegration(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path, target=None):
        if fullname.startswith(('pac_webhook', 'pac_integration_identity',
                                'pac_subscriber_credentials', 'pac_authoritative_event_router',
                                'cryptography')):
            raise AssertionError(f'Optional import requested: {fullname}')

sys.meta_path.insert(0, BlockIntegration())
from pac_api import validate, validate_startup_configuration
from pac_proof_token import issue_proof_token
from pac_protected_execution import ExecutionReplayStore, execute_protected

validate_startup_configuration({'PAC_DEPLOYMENT_MODE': 'test'})
payload = {
    'action': True,
    'target': {'id': 'T-001', 'type': 'example'},
    'proof_timestamp': int(time.time()),
    'current_state': 'draft',
    'requested_state': 'validated',
    'state_id_at_proof': 'STATE-A',
    'current_state_id': 'STATE-A',
}
assert validate(payload)['valid']
secret = 'local-proof-test-secret-with-adequate-length'
token = issue_proof_token(payload, secret)
store = ExecutionReplayStore(sys.argv[1])
calls = []
def action():
    calls.append(True)
    return 'executed'

bad_token = dict(token, signature='bad')
assert not execute_protected(payload, bad_token, secret, action, store)['executed']
assert execute_protected(payload, token, secret, action, store)['executed']
assert not execute_protected(payload, token, secret, action, store)['executed']
assert calls == [True]
with sqlite3.connect(sys.argv[1]) as db:
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
assert 'pac_notification_outbox' in tables
assert all(not name.startswith(('pac_keyway', 'pac_integration', 'pac_subscriber',
                               'pac_enrollment', 'pac_subject_tenants')) for name in tables)
"""
        result = subprocess.run([sys.executable, "-c", child, str(self.root / "core.db")],
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(list(self.root.glob("keyway*")), [])

    def test_integration_key_loss_denies_optional_operations_and_core_still_commits(self):
        canonical, integration = self.root / "pac.db", self.root / "keyway.db"
        router = AuthoritativeEventRouter(canonical, integration)
        key = self.root / "key"
        key.write_bytes(os.urandom(32))
        key.chmod(0o600)
        identity = IntegrationIdentity(router.keyway, key)
        token = identity.issue_tenant("alpha")
        identity.enroll("alpha", token, "https://example.com/hook")
        router.bind_subject("alpha", "execution-a")
        key.unlink()

        with self.assertRaises(EnrollmentDenied):
            identity.issue_tenant("beta")
        store = DurableExecutionStore(canonical)
        self.assertTrue(store.claim("execution-a"))
        store.complete("execution-a", {"ok": True})
        self.assertEqual(store.state("execution-a"), "completed")
        with closing(sqlite3.connect(canonical)) as db:
            event_id = db.execute("SELECT event_id FROM pac_notification_outbox").fetchone()[0]
        self.assertEqual(router.route_one("alpha", event_id), 1)
        sender = Mock()
        with self.assertRaises(CredentialUnavailable):
            identity.deliver_one("alpha", sender_factory=sender, now=9999999999)
        sender.assert_not_called()
        with closing(router.keyway.connect()) as db:
            self.assertEqual(db.execute("SELECT state,attempts FROM pac_keyway_deliveries").fetchall(),
                             [("pending", 0)])
        self.assertEqual(store.state("execution-a"), "completed")
