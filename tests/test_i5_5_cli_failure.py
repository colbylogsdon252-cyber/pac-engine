"""I5.5.2 isolated command-line exception-path acceptance; no network or execution."""
import ast
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from experiments.i5 import harness


class CommandLineFailureAcceptance(unittest.TestCase):
    def test_cli_exception_persists_prior_records_and_denies_authority(self):
        source_path = Path(harness.__file__)
        tree = ast.parse(source_path.read_text(), filename=str(source_path))
        main_blocks = [
            node for node in tree.body
            if isinstance(node, ast.If)
            and isinstance(node.test, ast.Compare)
            and isinstance(node.test.left, ast.Name)
            and node.test.left.id == "__name__"
            and len(node.test.comparators) == 1
            and isinstance(node.test.comparators[0], ast.Constant)
            and node.test.comparators[0].value == "__main__"
        ]
        self.assertEqual(len(main_blocks), 1, "exactly one real CLI entrypoint required")
        entry = compile(ast.Module(body=main_blocks, type_ignores=[]), str(source_path), "exec")
        observed = {"client": "synthetic", "case": "captured-before-interruption", "pass": True}

        def interrupt(checkpoint=None):
            self.assertIsNotNone(checkpoint)
            checkpoint({"complete": False, "required_pass": False,
                        "execution_authority": False, "records": [observed]})
            raise RuntimeError("injected acceptance interruption")

        with tempfile.TemporaryDirectory(prefix="pac-i5-cli-") as directory:
            output = Path(directory) / "interrupted.json"
            namespace = dict(vars(harness), __name__="__main__")
            namespace["run"] = interrupt
            stderr = io.StringIO()
            with patch.object(sys, "argv", [str(source_path), "--output", str(output)]):
                with contextlib.redirect_stderr(stderr):
                    with self.assertRaises(RuntimeError):
                        exec(entry, namespace)
            self.assertTrue(output.is_file())
            evidence = json.loads(output.read_text())
            self.assertEqual(evidence["records"], [observed])
            self.assertIs(evidence["complete"], False)
            self.assertIs(evidence["required_pass"], False)
            self.assertIs(evidence["execution_authority"], False)
            self.assertEqual(evidence["failure_type"], "RuntimeError")
            self.assertIn('"failure_type": "RuntimeError"', stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
