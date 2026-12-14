"""Isolated I4-E2 experiment; not a production conformance authority."""
import copy
import hashlib
import http.client
import itertools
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
    if git("status", "--porcelain", "--untracked-files=no"):
        raise RuntimeError("Tracked checkout must be clean")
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
    yield "schema", dict(fixture(), action="true"), 400, False, "schema"
    yield "nested", dict(fixture(), target={"id": 1, "type": "test"}), 400, False, "schema"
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


def direct(payload):
    # Separate process; no validator imported into the HTTP client.
    result = subprocess.check_output([sys.executable, "-c",
        "import json,sys; from pac_contract_validator import validate_canonical; "
        "r=validate_canonical(json.load(sys.stdin)); r.pop('exit_code',None); print(json.dumps(r))"],
        cwd=ROOT, input=json.dumps(payload), text=True, timeout=10)
    return json.loads(result)


def run():
    evidence = {"identity": identity(), "python": sys.version, "records": [],
                "complete": False, "execution_authority": False}
    records = evidence["records"]
    def record(name, ok, **details):
        records.append({"case": name, "pass": bool(ok), **details})
    for name, states, expected in predicate_cases():
        observed = evaluate(states)
        record(name, observed == expected, states=states, expected=expected, observed=observed)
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
                record(name, canonical_match(actual, body, status, valid, category) and parity,
                       payload=payload, expected_status=status, status=actual, response=body, parity=parity)
            for name, credential, payload, raw, expected in (
                ("missing-bearer", None, fixture(), False, 401),
                ("wrong-bearer", "incorrect", fixture(), False, 401),
                ("malformed", key, "{", True, 422),
                ("non-object", key, [1], False, 422)):
                status, body = request(port, credential, payload, raw)
                record(name, status == expected and type(body) is dict and set(body) == {"detail"},
                       status=status, expected_status=expected)
            for name, payload in (
                ("exploratory-bool-timestamp", dict(fixture(), proof_timestamp=True)),
                ("exploratory-malformed-state", dict(fixture(), current_state=[]))):
                status, body = request(port, key, payload)
                records.append({"case": name, "exploratory": True, "status": status, "response": body})
            keyfile.unlink()
            status, body = request(port, key, fixture())
            record("missing-key", status == 503 and type(body) is dict and set(body) == {"detail"}, status=status)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        status, body = request(port, key, fixture())
        record("unavailable", status is None and body is None, status=status)
    evidence["complete"] = True
    evidence["required_pass"] = all(r.get("pass") is True for r in records if not r.get("exploratory"))
    return evidence


if __name__ == "__main__":
    try:
        result = run()
    except Exception as exc:
        print(json.dumps({"complete": False, "error_type": type(exc).__name__,
                          "execution_authority": False}))
        sys.exit(1)
    print(json.dumps(result, sort_keys=True))
    sys.exit(0 if result["required_pass"] else 1)
