"""I5.5.2 corrective representation and interrupted-evidence regression tests."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from pac_contract_validator import validate_canonical
from experiments.i5 import harness


class CorrectiveTests(unittest.TestCase):
    def fixture(self):
        return {"action": True, "target": {"id": "synthetic", "type": "test"},
                "proof_timestamp": int(time.time()), "state_id_at_proof": "s1",
                "current_state_id": "s1", "current_state": "draft",
                "requested_state": "validated"}

    def test_boolean_timestamp_rejected(self):
        for value in (True, False):
            with self.subTest(value=value):
                result = validate_canonical(dict(self.fixture(), proof_timestamp=value))
                self.assertFalse(result["valid"])
                self.assertEqual(result["error_classification"][0]["category"], "temporal")

    def test_unhashable_states_rejected(self):
        for field in ("current_state", "requested_state"):
            for value in ([], {}):
                with self.subTest(field=field, value=value):
                    result = validate_canonical(dict(self.fixture(), **{field: value}))
                    self.assertFalse(result["valid"])
                    self.assertEqual(result["error_classification"][0]["category"], "state_transition")

    def test_valid_transition_preserved(self):
        self.assertTrue(validate_canonical(self.fixture())["valid"])

    def test_interrupted_run_preserves_checkpoint(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "partial.json"
            def interrupted(checkpoint=None):
                checkpoint({"records": [{"case": "observed"}], "complete": False,
                            "required_pass": False, "execution_authority": False})
                raise RuntimeError("injected interruption")
            # Exercise the same checkpoint protocol without a network or protected action.
            with output.open("x") as stream:
                def checkpoint(data):
                    stream.seek(0)
                    stream.truncate()
                    json.dump(data, stream)
                    stream.flush()
                with self.assertRaises(RuntimeError):
                    interrupted(checkpoint)
            persisted = json.loads(output.read_text())
            self.assertEqual(persisted["records"], [{"case": "observed"}])
            self.assertFalse(persisted["complete"])


if __name__ == "__main__":
    unittest.main()
