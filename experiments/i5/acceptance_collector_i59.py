"""I5.9 isolated acceptance collector: read-only repository, fail-closed results."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(os.environ.get("PAC_I59_OUTPUT", "/tmp/pac-i59-acceptance.json"))
SOURCE = "a1a9f7c300a9f9ba0d8d5e079c7007bdebc71de4"
TREE = "6d53f31843e6f58574a28ec794d2bc88677876d4"
CONTRACT = "6216fd85af2f49dfc33cc6eb15bf7ad4a7b6953240c5885d48e035e5e5f27f33"
PUBLICATION = "00051f29c3536d62abfb79526858f291b81af45d"
EVIDENCE = "evidence/i5/independent-acceptance-i57.json"
TEST = "test_i5_8_mandatory_case_substitution.py"


def run(args):
    return subprocess.run(args, cwd=ROOT, capture_output=True, text=True, check=False)


def git(*args):
    result = run(["git", *args])
    if result.returncode:
        raise RuntimeError("git query failed: " + " ".join(args[:2]))
    return result.stdout.strip()


def main():
    result = {
        "schema": "pac-i5.9-acceptance-v1",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "historical-recorded-evidence-and-isolated-test-only",
        "execution_authority": False,
        "verified": False,
        "source_commit": SOURCE,
        "source_tree": TREE,
        "contract_sha256": CONTRACT,
        "publication_commit": PUBLICATION,
        "evidence_path": EVIDENCE,
        "checks": [],
        "limitations": [
            "GitHub Actions runner is not an independent legal or execution authority",
            "Recorded historical HTTP observations are not rerun",
            "Fault-injection tests mock evidence retrieval and digest in process memory",
            "Artifacts expire; durable repository publication requires separate review",
            "No production, current-tip regression, or canonicalization claim",
        ],
    }
    try:
        if OUT.resolve().is_relative_to(ROOT.resolve()):
            raise RuntimeError("output must be outside repository")
        if git("status", "--porcelain", "--untracked-files=all"):
            raise RuntimeError("checkout not clean before acceptance")
        revision = git("rev-parse", "HEAD")
        result["verifier_revision"] = revision
        result["verifier_tree"] = git("rev-parse", "HEAD^{tree}")
        result["runner_python"] = sys.version.split()[0]
        result["verifier_sha256"] = hashlib.sha256(
            (ROOT / "experiments/i5/revision_pinned_verifier.py").read_bytes()
        ).hexdigest()
        result["test_sha256"] = hashlib.sha256(
            (ROOT / "tests" / TEST).read_bytes()
        ).hexdigest()
        result["evidence_sha256"] = hashlib.sha256(
            subprocess.run(
                ["git", "show", PUBLICATION + ":" + EVIDENCE],
                cwd=ROOT, capture_output=True, check=True,
            ).stdout
        ).hexdigest()
        cases = [
            ("approved-positive", [
                sys.executable, "-B", "experiments/i5/revision_pinned_verifier.py",
                "--source", SOURCE, "--expected-tree", TREE,
                "--contract-sha256", CONTRACT, "--publication", PUBLICATION,
            ], True, None),
            ("unauthorized-policy", [
                sys.executable, "-B", "experiments/i5/revision_pinned_verifier.py",
                "--source", PUBLICATION, "--expected-tree", TREE,
                "--contract-sha256", CONTRACT, "--publication", PUBLICATION,
            ], False, "acceptance policy mismatch"),
            ("mandatory-case-substitution", [
                sys.executable, "-B", "-m", "unittest", "discover",
                "-s", "tests", "-p", TEST, "-v",
            ], True, None),
        ]
        for name, command, positive, expected_error in cases:
            process = run(command)
            stdout, stderr = process.stdout, process.stderr
            entry = {
                "id": name,
                "exit_code": process.returncode,
                "stdout_sha256": hashlib.sha256(stdout.encode()).hexdigest(),
                "stderr_sha256": hashlib.sha256(stderr.encode()).hexdigest(),
                "stdout": stdout[-5000:],
                "stderr": stderr[-5000:],
                "pass": False,
            }
            if name == "mandatory-case-substitution":
                entry["pass"] = (
                    process.returncode == 0
                    and "Ran 1 test" in stderr and "\nOK" in stderr
                )
            else:
                try:
                    parsed = json.loads(stdout if positive else stderr)
                    entry["response"] = parsed
                    entry["pass"] = (
                        process.returncode == (0 if positive else 1)
                        and parsed.get("verified") is positive
                        and parsed.get("execution_authority") is False
                        and (parsed.get("records") == 50 if positive
                             else parsed.get("error") == expected_error)
                    )
                except (ValueError, AttributeError):
                    entry["pass"] = False
            result["checks"].append(entry)
        if git("status", "--porcelain", "--untracked-files=all"):
            raise RuntimeError("checkout not clean after acceptance")
        result["clean_checkout_after"] = True
        result["verified"] = len(result["checks"]) == 3 and all(
            item["pass"] for item in result["checks"]
        )
    except Exception as exc:
        result["error"] = str(exc)
        result["verified"] = False
    finally:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
        print(json.dumps({
            "verified": result["verified"],
            "execution_authority": False,
            "checks": {c["id"]: c["pass"] for c in result["checks"]},
            "output": str(OUT),
            "error": result.get("error"),
        }, sort_keys=True))
    return 0 if result["verified"] else 1


if __name__ == "__main__":
    sys.exit(main())
