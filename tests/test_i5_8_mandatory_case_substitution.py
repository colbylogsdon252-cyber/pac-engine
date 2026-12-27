"""I5.8 isolated mandatory-case substitution test; no repository writes."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
VERIFIER_PATH = ROOT / "experiments/i5/revision_pinned_verifier.py"
SPEC = importlib.util.spec_from_file_location("i5_revision_pinned_verifier", VERIFIER_PATH)
verifier = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verifier)


class MandatoryCaseSubstitutionAcceptance(unittest.TestCase):
    def test_substituted_case_rejected_even_when_record_count_and_digest_gate_pass(self):
        # The approved historical artifact is read from Git, never rewritten.
        artifact_spec = (
            verifier.APPROVED_PUBLICATION + ":" +
            verifier.APPROVED_ARTIFACT.as_posix()
        )
        original_run = subprocess.run
        original_hash = hashlib.sha256
        source = original_run(
            ["git", "show", artifact_spec], cwd=ROOT,
            capture_output=True, check=True
        ).stdout
        self.assertEqual(
            original_hash(source).hexdigest(),
            verifier.APPROVED_EVIDENCE_SHA256,
        )
        altered = json.loads(source)
        self.assertEqual(len(altered["records"]), 50)
        self.assertEqual(altered["records"][0]["case"]["id"], "discovery")
        self.assertEqual(altered["records"][0]["client"], "python")

        # Substitute an unapproved unique case without reducing record count.
        replacement = altered["records"][0]
        replacement["case"]["id"] = "unauthorized-case-substitution"
        replacement["observation"]["id"] = "unauthorized-case-substitution"
        self.assertTrue(replacement["pass"])
        self.assertEqual(len(altered["records"]), 50)
        self.assertEqual(
            len({(r["client"], r["case"]["id"]) for r in altered["records"]}),
            50,
        )
        altered_bytes = json.dumps(altered, sort_keys=True).encode("utf-8")
        self.assertNotEqual(
            original_hash(altered_bytes).hexdigest(),
            verifier.APPROVED_EVIDENCE_SHA256,
        )

        def evidence_only_run(cmd, **kwargs):
            if cmd == ["git", "show", artifact_spec]:
                return subprocess.CompletedProcess(cmd, 0, stdout=altered_bytes)
            return original_run(cmd, **kwargs)

        class TestOnlyDigest:
            def hexdigest(self):
                return verifier.APPROVED_EVIDENCE_SHA256

        def evidence_only_hash(data=b""):
            if data == altered_bytes:
                return TestOnlyDigest()
            return original_hash(data)

        args = (
            ROOT, verifier.APPROVED_SOURCE, verifier.APPROVED_TREE,
            verifier.APPROVED_CONTRACT, verifier.APPROVED_PUBLICATION,
            verifier.APPROVED_ARTIFACT,
        )

        # Control: the real digest gate must reject the changed evidence.
        with patch.object(verifier.subprocess, "run", side_effect=evidence_only_run):
            with self.assertRaisesRegex(
                verifier.VerificationError, "^published evidence digest mismatch$"
            ):
                verifier.verify(*args)

        # Isolate the case-inventory guard by bypassing ONLY the altered
        # evidence's digest in process memory; contract hashing stays real.
        with patch.object(verifier.subprocess, "run", side_effect=evidence_only_run):
            with patch.object(verifier.hashlib, "sha256", side_effect=evidence_only_hash):
                with self.assertRaisesRegex(
                    verifier.VerificationError, "^unexpected mandatory case$"
                ):
                    verifier.verify(*args)

        # Re-read the committed artifact to confirm its bytes remain intact.
        after = original_run(
            ["git", "show", artifact_spec], cwd=ROOT,
            capture_output=True, check=True
        ).stdout
        self.assertEqual(source, after)
        self.assertEqual(
            original_hash(after).hexdigest(),
            verifier.APPROVED_EVIDENCE_SHA256,
        )


if __name__ == "__main__":
    unittest.main()
