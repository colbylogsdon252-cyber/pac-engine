"""Isolated I4-E2 experiment; not a production conformance authority."""
import argparse
import copy
import hashlib
import http.client
import itertools
import importlib.metadata
import json
import os
from pathlib import Path
import random
import secrets
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
BASE = "57823151fb388190aa5fa998d9593e8fa63e9628"
PRE = ("A", "Epre", "Gpre", "Vpre", "Rpre")
POST = ("Epost", "Gpost", "Vpost", "Rpost")
KEYS = PRE + POST
EDGES = (("__start__", "draft"), ("draft", "validated"),
         ("validated", "approved"), ("validated", "rejected"),
         ("approved", "__terminal__"), ("rejected", "__terminal__"))


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def identity():
    if git("status", "--porcelain", "--untracked-files=all"):
        raise RuntimeError("Checkout must be clean")
    changed = git("diff", "--name-only", BASE, "HEAD").splitlines()
    if any(not p.startswith("experiments/i4_e2/") for p in changed):
        raise RuntimeError("Unexpected change outside experiment")
    return {"revision": git("rev-parse", "HEAD"),
            "tree": git("rev-parse", "HEAD^{tree}"),
            "contract_sha256": hashlib.sha256(
                (ROOT / "contracts/pac_frozen_contract_v1.json").read_bytes()).hexdigest()}


def evaluate(states):
    # Exact keys and exact status strings; mandatory predicates cannot be waived.
    if type(states) is not dict or set(states) != set(KEYS):
        return False, False
    q = all(type(states[k]) is str and states[k] == "PASS" for k in PRE)
    return q, q and all(type(states[k]) is str and states[k] == "PASS" for k in POST)


def predicate_cases():
    good = dict.fromkeys(KEYS, "PASS")
    for bits in itertools.product((False, True), repeat=len(KEYS)):
        states = {k: "PASS" if b else "FAIL" for k, b in zip(KEYS, bits)}
        yield "truth-table", states, (sum(bits[:5]) == 5, sum(bits) == 9)
    for k in KEYS:
        for bad in ("INDETERMINATE", "NOT TESTED", "INAPPLICABLE", True, 1, None):
            yield "invalid-status", dict(good, **{k: bad}), (k in POST, False)
        missing = dict(good)
        del missing[k]
        yield "missing", missing, (False, False)
    yield "extra", dict(good, injected="PASS"), (False, False)
    rng = random.Random(42)
    for _ in range(100):
        failed = set(rng.sample(KEYS, rng.randint(1, len(KEYS))))
        yield "seeded", {k: "FAIL" if k in failed else "PASS" for k in KEYS}, (
            not failed.intersection(PRE), False)


def request(port, key, payload, raw=False):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    headers = {"Content-Type": "application/json"}
    if key is not None:
        headers["Authorization"] = "Bearer " + key
    try:
        conn.request("POST", "/v1/validations",
                     body=payload if raw else json.dumps(payload), headers=headers)
        res = conn.getresponse()
        body = res.read(65537)
        if len(body) > 65536:
            raise RuntimeError("Response exceeds experimental limit")
        try:
            data = json.loads(body)
        except (ValueError, UnicodeError):
            data = None
        return res.status, data
    except (OSError, http.client.HTTPException):
        return None, None
    finally:
        conn.close()


def fixture():
    return {"action": True, "target": {"id": "synthetic", "type": "test"},
            "proof_timestamp": int(time.time()), "state_id_at_proof": "s1",
            "current_state_id": "s1", "current_state": "draft",
            "requested_state": "validated"}


def cases():
    for src, dst in EDGES:
        yield "edge:" + src + ":" + dst, dict(fixture(), current_state=src,
              requested_state=dst), 200, True, None
    yield "schema", dict(fixture(), action="true"), 422, False, "validation"
    yield "nested", dict(fixture(), target={"id": 1, "type": "test"}), 422, False, "validation"
    yield "expired", dict(fixture(), proof_timestamp=int(time.time())-600), 400, False, "temporal"
    yield "future", dict(fixture(), proof_timestamp=int(time.time())+600), 400, False, "temporal"
    yield "identity", dict(fixture(), current_state_id="s2"), 400, False, "temporal"
    yield "invalid-edge", dict(fixture(), requested_state="approved"), 409, False, "state_transition"
    yield "terminal", dict(fixture(), current_state="__terminal__"), 409, False, "state_transition"
    yield "compound", dict(fixture(), action="true", current_state_id="s2"), 400, False, "temporal"


def canonical_match(status, body, expected_status, valid, category):
    if status != expected_status or type(body) is not dict or body.get("valid") is not valid:
        return False
    if valid:
        return body == {"valid": True, "message": "Payload conforms to PAC contract"}
    if set(body) != {"valid", "errors", "error_classification"}:
        return False
    errors, classes = body["errors"], body["error_classification"]
    return (type(errors) is list and bool(errors) and type(classes) is list
            and len(errors) == len(classes)
            and all(type(e) is str and type(c) is dict
                    and set(c) == {"code", "category", "severity", "message"}
                    and c["message"] == e and c["category"] == category
                    and type(c["code"]) is str and type(c["severity"]) is str
                    for e, c in zip(errors, classes)))


STRUCTURAL_ERRORS = {
    "schema": ("payload.action_must_be_bool", "payload.action must be bool"),
    "nested": ("payload.target.id_must_be_string", "payload.target.id must be string"),
}


def structural_match(name, status, body):
    code, message = STRUCTURAL_ERRORS[name]
    return status == 422 and body == {
        "valid": False, "errors": [message],
        "error_classification": [{"code": code, "category": "validation",
                                  "severity": "medium", "message": message}]}


def framework_match(status, body, expected):
    return status == expected and type(body) is dict and set(body) == {"detail"}


def direct(payload):
    # Separate process; no validator imported into the HTTP client.
    result = subprocess.check_output([sys.executable, "-c",
        "import json,sys; from pac_contract_validator import validate_canonical; "
        "r=validate_canonical(json.load(sys.stdin)); r.pop('exit_code',None); print(json.dumps(r))"],
        cwd=ROOT, input=json.dumps(payload), text=True, timeout=10)
    return json.loads(result)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def observation_pass(row):
    """Recompute local consistency from observations, never from pass alone."""
    name = row.get("case")
    if row.get("pass") is not True:
        return False
    if name.startswith("predicate-"):
        for i, (kind, states, expected) in enumerate(predicate_cases()):
            if name == f"predicate-{i}:{kind}":
                return (set(row) == {"case", "pass", "states", "expected", "observed"}
                        and digest(row["states"]) == digest(states)
                        and digest(row["expected"]) == digest(expected)
                        and digest(row["observed"]) == digest(expected)
                        and evaluate(states) == expected)
        return False
    status, body = row.get("status"), row.get("response")
    if name == "unavailable":
        return set(row) == {"case", "pass", "status", "response"} and status is None and body is None
    if name == "repeat":
        obs = row.get("observations")
        return (set(row) == {"case", "pass", "observations"} and type(obs) is list
                and len(obs) == 3 and all(type(o) in (list, tuple) and len(o) == 2
                and canonical_match(o[0], o[1], 200, True, None) for o in obs))
    framework = {"missing-bearer": 401, "wrong-bearer": 401, "malformed": 422,
                 "non-object": 422, "missing-key": 503}
    if name in framework:
        return (set(row) == {"case", "pass", "status", "response", "expected_status"}
                and row["expected_status"] == framework[name]
                and framework_match(status, body, framework[name]))
    if name == "valid":  # bounded synthetic adversarial fixture
        return set(row) == {"case", "pass", "status", "response"} and canonical_match(status, body, 200, True, None)
    for case, _, expected_status, valid, category in cases():
        if name != case:
            continue
        if set(row) != {"case", "pass", "payload", "expected_status", "status", "response", "reference", "before", "after"}:
            return False
        if row["expected_status"] != expected_status or not canonical_match(status, body, expected_status, valid, category):
            return False
        if name in STRUCTURAL_ERRORS and not structural_match(name, status, body):
            return False
        reference = row["reference"]
        if name != "expired":
            return body == reference
        payload, before, after = row["payload"], row["before"], row["after"]
        if type(payload) is not dict or type(payload.get("proof_timestamp")) is not int or type(before) is not int or type(after) is not int or not 0 <= after-before <= 10:
            return False
        def shape(value):
            if not canonical_match(400, value, 400, False, "temporal"):
                return None
            v = copy.deepcopy(value)
            for item in v["error_classification"]:
                item["message"] = item["message"].split("age_seconds=")[0]
            v["errors"] = [e.split("age_seconds=")[0] for e in v["errors"]]
            return v
        return (shape(body) == shape(reference) and any(body["errors"] == [
            f"temporal.proof_expired: age_seconds={a}, max_age_seconds=300"]
            for a in range(before-payload["proof_timestamp"], after-payload["proof_timestamp"]+1)))
    return False


def assess_evidence(bundle, expected_identity, expected_cases, now):
    """Local evidence consistency, not cryptographic authenticity."""
    states = dict.fromkeys(KEYS, "FAIL")
    if type(bundle) is not dict:
        return states
    pre = bundle.get("pre", {})
    if type(pre) is not dict:
        return states
    states["A"] = "PASS" if pre.get("scope") == "local-validation-only" else "FAIL"
    states["Epre"] = "PASS" if pre.get("identity") == expected_identity else "FAIL"
    states["Gpre"] = "PASS" if pre.get("boundary") == "loopback-no-portal-no-execution" else "FAIL"
    states["Vpre"] = "PASS" if pre.get("ready") is True else "FAIL"
    states["Rpre"] = "PASS" if pre.get("limitations") == "local-trust-no-deployment-claim" else "FAIL"
    rows = bundle.get("records")
    if type(rows) is not list or any(type(row) is not dict for row in rows):
        return states
    names = [row.get("case") for row in rows]
    if any(type(name) is not str for name in names):
        return states
    complete = (bool(expected_cases) and len(names) == len(set(names))
                and set(names) == set(expected_cases))
    started, ended = bundle.get("started"), bundle.get("ended")
    fresh = (type(started) is int and type(ended) is int and type(now) is int
             and started <= ended <= now and now-ended <= 300)
    try:
        integrity = bundle.get("records_sha256") == digest(rows)
    except (ValueError, TypeError):
        integrity = False
    states["Epost"] = "PASS" if complete and fresh and integrity and bundle.get("identity") == expected_identity else "FAIL"
    states["Gpost"] = "PASS" if bundle.get("execution_authority") is False and bundle.get("boundary_preserved") is True else "FAIL"
    states["Vpost"] = "PASS" if complete and all(observation_pass(row) for row in rows) else "FAIL"
    states["Rpost"] = "PASS" if bundle.get("complete") is True and bundle.get("repeat_match") is True else "FAIL"
    return states


def run():
    evidence = {"identity": identity(), "python": sys.version, "records": [],
                "complete": False, "execution_authority": False}
    evidence["started"] = int(time.time())
    evidence["dependencies"] = {n: importlib.metadata.version(n) for n in ("fastapi", "uvicorn", "pydantic")}
    records = evidence["records"]
    def record(name, ok, **details):
        records.append({"case": name, "pass": bool(ok), **details})
    for index, (name, states, expected) in enumerate(predicate_cases()):
        observed = evaluate(states)
        record(f"predicate-{index}:{name}", observed == expected, states=states, expected=expected, observed=observed)
    with tempfile.TemporaryDirectory() as tmp:
        key = secrets.token_hex(32)
        keyfile = Path(tmp) / "bearer"
        keyfile.touch(mode=0o600)
        keyfile.write_text(key)
        env = dict(os.environ, PAC_DEPLOYMENT_MODE="test", PAC_PUBLIC_API_KEY_FILE=str(keyfile))
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "pac_api:app",
            "--host", "127.0.0.1", "--port", str(port)], cwd=ROOT, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                if proc.poll() is not None:
                    raise RuntimeError("Engine exited")
                status, _ = request(port, key, fixture())
                if status == 200:
                    break
                time.sleep(.1)
            else:
                raise RuntimeError("Engine readiness failed")
            evidence["pre"] = {"scope": "local-validation-only", "identity": evidence["identity"],
                               "boundary": "loopback-no-portal-no-execution", "ready": True,
                               "limitations": "local-trust-no-deployment-claim"}
            for name, payload, status, valid, category in cases():
                before = int(time.time())
                actual, body = request(port, key, payload)
                after = int(time.time())
                reference = direct(payload)
                parity = body == reference
                if name == "expired":
                    def expiry_shape(value):
                        if type(value) is not dict:
                            return None
                        v = copy.deepcopy(value)
                        for item in v.get("error_classification", []):
                            item["message"] = item["message"].split("age_seconds=")[0]
                        v["errors"] = [e.split("age_seconds=")[0] for e in v.get("errors", [])]
                        return v
                    ages = range(before-payload["proof_timestamp"], after-payload["proof_timestamp"]+1)
                    parity = (expiry_shape(body) == expiry_shape(reference)
                              and any(body and body.get("errors") == [
                                  f"temporal.proof_expired: age_seconds={a}, max_age_seconds=300"]
                                      for a in ages))
                record(name, canonical_match(actual, body, status, valid, category) and parity
                       and (name not in STRUCTURAL_ERRORS or structural_match(name, actual, body)),
                       payload=payload, expected_status=status, status=actual, response=body, reference=reference, before=before, after=after)
            for name, credential, payload, raw, expected in (
                ("missing-bearer", None, fixture(), False, 401),
                ("wrong-bearer", "incorrect", fixture(), False, 401),
                ("malformed", key, "{", True, 422),
                ("non-object", key, [1], False, 422)):
                status, body = request(port, credential, payload, raw)
                record(name, framework_match(status, body, expected),
                       status=status, expected_status=expected, response=body)
            for name, payload in (
                ("exploratory-bool-timestamp", dict(fixture(), proof_timestamp=True)),
                ("exploratory-malformed-state", dict(fixture(), current_state=[]))):
                status, body = request(port, key, payload)
                records.append({"case": name, "exploratory": True, "status": status, "response": body})
            repeat_payload = fixture()
            repeats = [request(port, key, repeat_payload) for _ in range(3)]
            evidence["repeat_match"] = all(x == repeats[0] for x in repeats) and canonical_match(*repeats[0], 200, True, None)
            record("repeat", evidence["repeat_match"], observations=repeats)
            keyfile.unlink()
            status, body = request(port, key, fixture())
            record("missing-key", status == 503 and type(body) is dict and set(body) == {"detail"}, status=status, response=body, expected_status=503)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        status, body = request(port, key, fixture())
        record("unavailable", status is None and body is None, status=status, response=body)
    evidence["complete"] = True
    evidence["ended"] = int(time.time())
    evidence["boundary_preserved"] = identity() == evidence["identity"]
    mandatory = [r for r in records if not r.get("exploratory")]
    expected_cases = [f"predicate-{i}:{name}" for i, (name, _, _) in enumerate(predicate_cases())]
    expected_cases += [name for name, *_ in cases()]
    expected_cases += ["missing-bearer", "wrong-bearer", "malformed", "non-object",
                       "repeat", "missing-key", "unavailable"]
    bundle = dict(evidence, records=mandatory, records_sha256=digest(mandatory))
    evidence["mandatory_records_sha256"] = bundle["records_sha256"]
    evidence["records_sha256"] = digest(records)
    evidence["expected_cases"] = expected_cases
    evidence["predicates"] = assess_evidence(bundle, evidence["identity"], expected_cases, evidence["ended"])
    evidence["eligible"], evidence["required_pass"] = evaluate(evidence["predicates"])
    return evidence


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.output.resolve().is_relative_to(ROOT):
        parser.error("Evidence output must be outside the checkout")
    try:
        result = run()
    except Exception as exc:
        print(json.dumps({"complete": False, "error_type": type(exc).__name__,
                          "execution_authority": False}))
        sys.exit(1)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(result, output, sort_keys=True, allow_nan=False)
        output.flush()
        os.fsync(output.fileno())
    print(json.dumps({"complete": result["complete"], "required_pass": result["required_pass"],
                      "records": len(result["records"]), "execution_authority": False}))
    sys.exit(0 if result["required_pass"] else 1)
