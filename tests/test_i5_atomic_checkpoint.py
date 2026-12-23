"""Fault-injection tests for I5 atomic checkpoint publication."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from experiments.i5 import harness


class AtomicCheckpointTests(unittest.TestCase):
    def test_interrupted_replace_preserves_previous_valid_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "checkpoint.json"
            destination.write_text('{"complete":false,"records":[1]}')
            before = destination.read_bytes()
            def interrupt(source, target):
                self.assertTrue(Path(source).exists())
                self.assertEqual(json.loads(Path(source).read_text())["records"], [1, 2])
                raise InterruptedError("injected publication failure")
            with mock.patch.object(os, "replace", side_effect=interrupt):
                with self.assertRaises(InterruptedError):
                    harness.atomic_checkpoint(destination, {"complete": False, "records": [1, 2]})
            self.assertEqual(destination.read_bytes(), before)
            self.assertEqual(list(Path(directory).glob("*.tmp")), [])
            harness.atomic_checkpoint(destination, {"complete": False, "records": [1, 2]})
            self.assertEqual(json.loads(destination.read_text())["records"], [1, 2])

    def test_post_replace_directory_sync_failure_preserves_complete_json(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "checkpoint.json"
            destination.write_text('{"complete":false,"records":[]}')
            real_fsync = os.fsync
            calls = 0
            def fail_directory(fd):
                nonlocal calls
                calls += 1
                if calls == 2:
                    raise OSError("injected directory fsync failure")
                return real_fsync(fd)
            with mock.patch.object(os, "fsync", side_effect=fail_directory):
                with self.assertRaises(OSError):
                    harness.atomic_checkpoint(destination, {"complete": False, "records": [3]})
            self.assertEqual(json.loads(destination.read_text())["records"], [3])
            harness.atomic_checkpoint(destination, {"complete": False, "records": [4]})
            self.assertEqual(json.loads(destination.read_text())["records"], [4])

    def test_existing_output_is_not_overwritten_by_harness(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "checkpoint.json"
            destination.write_text('{"historical":true}')
            proc = subprocess.run([sys.executable, "-B", str(Path(harness.__file__)), "--output", str(destination)],
                                  capture_output=True, text=True, timeout=15)
            self.assertNotEqual(proc.returncode, 0)
            self.assertEqual(json.loads(destination.read_text()), {"historical": True})


if __name__ == "__main__":
    unittest.main()
