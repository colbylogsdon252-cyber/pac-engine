"""Read-only, revision-pinned verification of recorded I5 evidence.

This tool evaluates an existing artifact; it does not execute PAC, modify Git,
grant authority, or establish that recorded HTTP observations were independently rerun.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys


class VerificationError(Exception):
    pass


def git(repo, *args):
    result = subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, check=False
    )
    if result.returncode:
        raise VerificationError("Git verification failed: " + " ".join(args[:2]))
    return result.stdout.strip()


def verify(repo, source, expected_tree, contract_digest, publication, artifact_path,
           expected_count=50):
    if not (len(source) == 40 and all(c in "0123456789abcdef" for c in source)):
        raise VerificationError("source must be an exact commit SHA")
    if not (len(publication) == 40 and all(c in "0123456789abcdef" for c in publication)):
        raise VerificationError("publication must be an exact commit SHA")
    for name, value in (("tree", expected_tree), ("contract", contract_digest)):
        if len(value) != 40 if name == "tree" else len(value) != 64:
            raise VerificationError("invalid expected " + name + " digest")
        if any(c not in "0123456789abcdef" for c in value):
            raise VerificationError("invalid expected " + name + " digest")
    if expected_count < 1:
        raise VerificationError("expected record count must be positive")
    if artifact_path.is_absolute() or ".." in artifact_path.parts or not artifact_path.parts:
        raise VerificationError("artifact must be a repository-relative path")
    if git(repo, "status", "--porcelain", "--untracked-files=all"):
        raise VerificationError("clean checkout required")
    if git(repo, "rev-parse", source + "^{commit}") != source:
        raise VerificationError("source commit mismatch")
    if git(repo, "rev-parse", publication + "^{commit}") != publication:
        raise VerificationError("publication commit mismatch")
    if git(repo, "rev-parse", source + "^{tree}") != expected_tree:
        raise VerificationError("source tree mismatch")
    # A publication must descend from the exact tested source revision.
    ancestor = subprocess.run(
        ["git", "merge-base", "--is-ancestor", source, publication],
        cwd=repo, capture_output=True, check=False
    )
    if ancestor.returncode != 0:
        raise VerificationError("publication is not descended from source")
    contract = subprocess.run(
        ["git", "show", source + ":contracts/pac_frozen_contract_v1.json"],
        cwd=repo, capture_output=True, check=False
    )
    if contract.returncode:
        raise VerificationError("frozen contract unavailable")
    if hashlib.sha256(contract.stdout).hexdigest() != contract_digest:
        raise VerificationError("frozen contract digest mismatch")
    artifact = subprocess.run(
        ["git", "show", publication + ":" + artifact_path.as_posix()],
        cwd=repo, capture_output=True, check=False
    )
    if artifact.returncode:
        raise VerificationError("published evidence unavailable")
    evidence_digest = hashlib.sha256(artifact.stdout).hexdigest()
    try:
        evidence = json.loads(artifact.stdout)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise VerificationError("invalid published JSON") from exc
    if not isinstance(evidence, dict):
        raise VerificationError("evidence must be an object")
    identity = evidence.get("identity")
    if not isinstance(identity, dict) or identity.get("revision") != source:
        raise VerificationError("evidence source revision mismatch")
    if identity.get("contract_sha256") != contract_digest:
        raise VerificationError("evidence contract digest mismatch")
    if evidence.get("complete") is not True or evidence.get("required_pass") is not True:
        raise VerificationError("evidence is incomplete or required checks failed")
    if evidence.get("execution_authority") is not False:
        raise VerificationError("execution authority must be false")
    if evidence.get("scope") != "local-loopback-validation-only":
        raise VerificationError("unexpected evidence scope")
    records = evidence.get("records")
    if not isinstance(records, list) or len(records) != expected_count:
        raise VerificationError("record count mismatch")
    seen = set()
    clients = {}
    for index, record in enumerate(records):
        if not isinstance(record, dict) or record.get("pass") is not True:
            raise VerificationError("failed or malformed record at index " + str(index))
        case, observation = record.get("case"), record.get("observation")
        client = record.get("client")
        if not isinstance(case, dict) or not isinstance(observation, dict):
            raise VerificationError("missing case or observation")
        case_id = case.get("id")
        if client not in ("python", "node") or not isinstance(case_id, str):
            raise VerificationError("unexpected client or case")
        pair = (client, case_id)
        if pair in seen:
            raise VerificationError("duplicate client/case")
        seen.add(pair)
        clients[client] = clients.get(client, 0) + 1
        if observation.get("id") != case_id:
            raise VerificationError("observation identity mismatch")
        if case_id == "unavailable":
            if observation.get("transport") != "unavailable" or observation.get("status") is not None:
                raise VerificationError("unavailable transport mismatch")
        elif (observation.get("transport") != "http"
              or type(case.get("expected")) is not int
              or observation.get("status") != case["expected"]):
            raise VerificationError("HTTP outcome mismatch")
        if case.get("valid") is True and observation.get("body", {}).get("valid") is not True:
            raise VerificationError("positive validation mismatch")
        if case.get("valid") is False and observation.get("body", {}).get("valid") is not False:
            raise VerificationError("negative validation mismatch")
    if clients.get("python") != expected_count // 2 or clients.get("node") != expected_count // 2:
        raise VerificationError("client record distribution mismatch")
    if expected_count % 2:
        raise VerificationError("expected count must be even")
    return {
        "verified": True, "source_revision": source, "source_tree": expected_tree,
        "publication_revision": publication, "contract_sha256": contract_digest,
        "evidence_sha256": evidence_digest, "records": len(records),
        "clients": clients, "execution_authority": False,
        "scope": "recorded-evidence-verification-only",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--source", required=True)
    parser.add_argument("--expected-tree", required=True)
    parser.add_argument("--contract-sha256", required=True)
    parser.add_argument("--publication", required=True)
    parser.add_argument("--artifact", type=Path, default=Path("evidence/i5/independent-acceptance-i57.json"))
    parser.add_argument("--expected-count", type=int, default=50)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.repo, args.source, args.expected_tree,
                                args.contract_sha256, args.publication,
                                args.artifact, args.expected_count), sort_keys=True))
    except VerificationError as exc:
        print(json.dumps({"verified": False, "execution_authority": False,
                          "error": str(exc)}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
