import copy
import unittest
from unittest.mock import patch
import harness as h


class HarnessTests(unittest.TestCase):
    def setUp(self):
        self.identity = {"revision": "test", "tree": "test", "contract_sha256": "test"}
        self.rows = [{"case": "valid", "pass": True, "status": 200, "response": {"valid": True, "message": "Payload conforms to PAC contract"}}, {"case": "unavailable", "pass": True, "status": None, "response": None}]
        self.bundle = {"identity": self.identity, "started": 900, "ended": 1000,
                       "records": self.rows, "records_sha256": h.digest(self.rows),
                       "execution_authority": False, "boundary_preserved": True,
                       "complete": True, "repeat_match": True,
                       "pre": {"scope": "local-validation-only", "identity": self.identity,
                               "boundary": "loopback-no-portal-no-execution", "ready": True,
                               "limitations": "local-trust-no-deployment-claim"}}

    def assess(self, bundle):
        return h.evaluate(h.assess_evidence(bundle, self.identity, ["valid", "unavailable"], 1000))

    def test_predicate_matrix(self):
        count = 0
        for name, states, expected in h.predicate_cases():
            with self.subTest(index=count, name=name):
                self.assertEqual(h.evaluate(states), expected)
            count += 1
        self.assertEqual(count, 676)

    def test_positive_evidence(self):
        self.assertEqual(self.assess(self.bundle), (True, True))

    def test_evidence_mutations(self):
        for field, value in (("identity", {}), ("ended", 699), ("ended", 1001),
                             ("records_sha256", "wrong"), ("complete", False),
                             ("repeat_match", False), ("execution_authority", True),
                             ("boundary_preserved", False), ("records", [])):
            with self.subTest(field=field, value=value):
                b = dict(self.bundle, **{field: value})
                self.assertFalse(self.assess(b)[1])

    def test_duplicate_and_contradictory_records(self):
        for rows in ([self.rows[0], self.rows[0]], self.rows + [{"case": "valid", "pass": False}],
                     [{"case": "valid", "pass": True}, {"case": "unavailable", "pass": False}]):
            b = dict(self.bundle, records=rows, records_sha256=h.digest(rows))
            self.assertFalse(self.assess(b)[1])

    def test_observation_regressions(self):
        for mutation in (
            lambda b: b["records"][0].update(status=500, response=None),
            lambda b: b.update(records=[{"case": n, "pass": True} for n in ("valid", "unavailable")]),
            lambda b: b["records"][0].update(status=None, response=None),
            lambda b: b["records"][0]["response"].update(execution_authority=True),
        ):
            b = copy.deepcopy(self.bundle)
            mutation(b)
            b["records_sha256"] = h.digest(b["records"])
            self.assertFalse(self.assess(b)[1])

    def test_precondition_mutations(self):
        for field in self.bundle["pre"]:
            b = copy.deepcopy(self.bundle)
            del b["pre"][field]
            self.assertEqual(self.assess(b), (False, False))

    def test_canonical_oracle(self):
        valid = {"valid": True, "message": "Payload conforms to PAC contract"}
        self.assertTrue(h.canonical_match(200, valid, 200, True, None))
        self.assertFalse(h.canonical_match(200, valid, 400, False, "schema"))
        self.assertFalse(h.canonical_match(400, {"valid": False}, 200, True, None))
        self.assertFalse(h.canonical_match(200, dict(valid, proof_token="injected"), 200, True, None))

    def test_structural_oracle_regression(self):
        expected = {
            "schema": "payload.action must be bool",
            "nested": "payload.target.id must be string",
        }
        fixtures = {name: (status, valid, category) for name, _, status, valid, category in h.cases()}
        for name, msg in expected.items():
            self.assertEqual(fixtures[name], (422, False, "validation"))
            body = {"valid": False, "errors": [msg], "error_classification": [
                {"code": msg.replace(" ", "_"), "category": "validation",
                 "severity": "medium", "message": msg}]}
            self.assertTrue(h.structural_match(name, 422, body))
            self.assertFalse(h.structural_match(name, 400, body))
            self.assertFalse(h.framework_match(422, body, 422))
            self.assertTrue(h.framework_match(422, {"detail": []}, 422))
            self.assertFalse(h.structural_match(name, 422, {"detail": []}))
            for field in ("code", "category", "severity", "message"):
                bad = copy.deepcopy(body)
                bad["error_classification"][0][field] = "wrong"
                self.assertFalse(h.structural_match(name, 422, bad))

    def test_fixture_inventory(self):
        self.assertEqual(len(list(h.cases())), 14)
        self.assertEqual(len(h.EDGES), 6)

    def test_no_runtime_on_import(self):
        with patch("subprocess.Popen", side_effect=AssertionError("runtime forbidden")):
            self.assertTrue(callable(h.run))


if __name__ == "__main__":
    unittest.main()
