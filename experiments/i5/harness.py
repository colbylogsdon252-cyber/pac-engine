"""I5 isolated cross-environment experiment; never grants execution authority."""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
BASE = "57823151fb388190aa5fa998d9593e8fa63e9628"

def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()

def identity():
    if git("status", "--porcelain", "--untracked-files=all"):
        raise RuntimeError("clean checkout required")
    if any(not (p.startswith("experiments/i5/") or p == "pac_contract_validator.py" or p.startswith("tests/test_i5_5_") or p == "tests/test_i5_atomic_checkpoint.py" or p == "docs/I5_ATOMIC_CHECKPOINT_ACCEPTANCE.md" or p == "evidence/i5/I5_ACCEPTANCE_EVIDENCE_EXPORT.json" or p == "evidence/i5/independent-acceptance-v3.json" or p == "docs/I5_INDEPENDENT_ACCEPTANCE_CLOSURE.md") for p in git("diff", "--name-only", BASE, "HEAD").splitlines()):
        raise RuntimeError("baseline changed")
    return {"revision": git("rev-parse", "HEAD"), "baseline": BASE,
            "contract_sha256": hashlib.sha256((ROOT/"contracts/pac_frozen_contract_v1.json").read_bytes()).hexdigest()}

def fixture():
    return {"action": True, "target": {"id": "synthetic", "type": "test"},
            "proof_timestamp": int(time.time()), "state_id_at_proof": "s1",
            "current_state_id": "s1", "current_state": "draft", "requested_state": "validated"}

def cases():
    f = fixture()
    def post(name, payload, status, valid=None, category=None, **kw):
        return dict(id=name, method="POST", path="/v1/validations", body=json.dumps(payload),
                    expected=status, valid=valid, category=category, **kw)
    rows = [dict(id="discovery", method="GET", path="/openapi.json", expected=200)]
    for a,b in (("__start__","draft"),("draft","validated"),("validated","approved"),
                ("validated","rejected"),("approved","__terminal__"),("rejected","__terminal__")):
        rows.append(post(a+":"+b, dict(f,current_state=a,requested_state=b),200,True))
    rows += [post("schema",dict(f,action="true"),422,False,"validation"),
             post("nested",dict(f,target={"id":1,"type":"test"}),422,False,"validation"),
             post("expired",dict(f,proof_timestamp=f["proof_timestamp"]-600),400,False,"temporal"),
             post("future",dict(f,proof_timestamp=f["proof_timestamp"]+600),400,False,"temporal"),
             post("identity",dict(f,current_state_id="s2"),400,False,"temporal"),
             post("edge",dict(f,requested_state="approved"),409,False,"state_transition"),
             post("compound",dict(f,action="true",current_state_id="s2"),400,False,"temporal"),
             post("missing",f,401,auth="missing"),post("wrong",f,401,auth="wrong"),
             post("non-object",[1],422),
             dict(id="malformed",method="POST",path="/v1/validations",body="{",expected=422),
             post("repeat",f,200,True),
             post("bool-timestamp",dict(f,proof_timestamp=True),400,False,"temporal"),
             post("bool-false-timestamp",dict(f,proof_timestamp=False),400,False,"temporal"),
             post("malformed-state",dict(f,current_state=[]),409,False,"state_transition"),
             post("malformed-requested-state",dict(f,requested_state={}),409,False,"state_transition")]
    return rows

def invoke(command, port, keyfile, cases):
    wire = [{k:v for k,v in c.items() if k in ("id","method","path","body","auth")} for c in cases]
    out = subprocess.check_output([*command,str(port),str(keyfile)],input=json.dumps(wire),text=True,timeout=150,cwd=HERE)
    rows = json.loads(out)
    if [r["id"] for r in rows] != [c["id"] for c in cases]:
        raise RuntimeError("case inventory mismatch")
    return rows

def reference(payload):
    out = subprocess.check_output([sys.executable,"-B","-c",
        "import json,sys; from pac_contract_validator import validate_canonical; r=validate_canonical(json.load(sys.stdin)); r.pop('exit_code',None); print(json.dumps(r))"],
        input=payload,text=True,cwd=ROOT,timeout=10)
    return json.loads(out)

def parity(c, row, ref, before, after):
    body = row["body"]
    if c["id"] != "expired":
        return body == ref
    import re
    def shape(v):
        return re.sub(r"age_seconds=\d+,", "age_seconds=<age>,",json.dumps(v,sort_keys=True))
    if not isinstance(body,dict) or shape(body)!=shape(ref):
        return False
    stamp=json.loads(c["body"])["proof_timestamp"]
    return any(body.get("errors")==[f"temporal.proof_expired: age_seconds={age}, max_age_seconds=300"]
               for age in range(before-stamp,after-stamp+1))

def assess(c,row,ref,before,after):
    if c.get("exploratory"):
        return None
    if row["status"] != c["expected"] or row["transport"]!="http":
        return False
    b=row["body"]
    if not isinstance(b,dict):
        return False
    if c["id"]=="discovery":
        return "/v1/validations" in b.get("paths",{}) and "post" in b["paths"]["/v1/validations"]
    if c.get("valid") is None:
        return set(b)=={"detail"} and (isinstance(b["detail"],list) if c["expected"]==422 else isinstance(b["detail"],str))
    if b.get("valid") is not c["valid"] or not parity(c,row,ref,before,after):
        return False
    if c["valid"]:
        return b=={"valid":True,"message":"Payload conforms to PAC contract"}
    return (set(b)=={"valid","errors","error_classification"} and bool(b["errors"])
            and len(b["errors"])==len(b["error_classification"])
            and all(x["category"]==c["category"] and x["message"]==e for x,e in zip(b["error_classification"],b["errors"])))

def atomic_checkpoint(destination, evidence):
    """Publish complete, synced JSON on the same filesystem or retain prior snapshot."""
    payload=json.dumps(evidence,sort_keys=True,allow_nan=False).encode("utf-8")
    candidate=None
    try:
        with tempfile.NamedTemporaryFile(mode="wb",dir=destination.parent,
                                         prefix="."+destination.name+".",
                                         suffix=".tmp",delete=False) as out:
            candidate=Path(out.name)
            out.write(payload)
            out.flush()
            os.fsync(out.fileno())
        os.replace(candidate,destination)
        candidate=None
        directory_fd=os.open(destination.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if candidate is not None:
            candidate.unlink(missing_ok=True)

def run(checkpoint=None):
    evidence={"identity":identity(),"execution_authority":False,"complete":False,
              "python":sys.version,"node":subprocess.check_output(["node","--version"],text=True).strip(),
              "dependencies":{n:importlib.metadata.version(n) for n in ("fastapi","uvicorn","pydantic")},
              "scope":"local-loopback-validation-only","records":[]}
    if checkpoint is not None:
        checkpoint(evidence)
    commands={"python":[sys.executable,"-B",str(HERE/"client.py")],"node":["node",str(HERE/"client.mjs")]}
    with tempfile.TemporaryDirectory() as tmp:
        keyfile=Path(tmp)/"bearer"
        keyfile.touch(mode=0o600)
        keyfile.write_text(secrets.token_hex(32))
        env=dict(os.environ,PAC_DEPLOYMENT_MODE="test",PAC_PUBLIC_API_KEY_FILE=str(keyfile),PYTHONDONTWRITEBYTECODE="1")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port=sock.getsockname()[1]
        proc=subprocess.Popen([sys.executable,"-B","-m","uvicorn","pac_api:app","--host","127.0.0.1","--port",str(port)],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                if proc.poll() is not None: raise RuntimeError("engine exited")
                try:
                    with socket.create_connection(("127.0.0.1",port),timeout=.2): break
                except OSError: time.sleep(.1)
            else: raise RuntimeError("readiness failed")
            cs=cases()
            before=int(time.time())
            refs={c["id"]:reference(c["body"]) for c in cs if c.get("valid") is not None}
            for name,cmd in commands.items():
                rows=invoke(cmd,port,keyfile,cs)
                after=int(time.time())
                for c,row in zip(cs,rows):
                    ref=refs.get(c["id"])
                    evidence["records"].append({"client":name,"case":c,"observation":row,"reference":ref,
                                                "before":before,"after":after,"pass":assess(c,row,ref,before,after)})
                    if checkpoint is not None:
                        checkpoint(evidence)
            key=keyfile.read_text()
            keyfile.unlink()
            # Clients need a credential file independent of the now-missing server key.
            other=Path(tmp)/"client-key"
            other.touch(mode=0o600)
            other.write_text(key)
            c=dict(id="missing-config",method="POST",path="/v1/validations",body=json.dumps(fixture()),expected=503)
            for name,cmd in commands.items():
                row=invoke(cmd,port,other,[c])[0]
                evidence["records"].append({"client":name,"case":c,"observation":row,"pass":assess(c,row,None,0,0)})
                if checkpoint is not None:
                    checkpoint(evidence)
        finally:
            proc.terminate()
            try: proc.wait(timeout=5)
            except subprocess.TimeoutExpired: proc.kill();proc.wait()
        c=dict(id="unavailable",method="POST",path="/v1/validations",body=json.dumps(fixture()))
        for name,cmd in commands.items():
            row=invoke(cmd,port,other,[c])[0]
            evidence["records"].append({"client":name,"case":c,"observation":row,
                                        "pass":row==dict(id="unavailable",status=None,body=None,transport="unavailable")})
            if checkpoint is not None:
                checkpoint(evidence)
    evidence["complete"]=True
    evidence["required_pass"]=all(r["pass"] is True for r in evidence["records"] if not r["case"].get("exploratory"))
    evidence["limitations"]=["Discovery route presence only; not trusted semantic discovery",
        "Portal not launched by harness; global absence not independently attested",
        "No production ingress, execution, or full regression claim","Local source identity not runtime attestation"]
    if checkpoint is not None:
        checkpoint(evidence)
    return evidence

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",required=True,type=Path)
    args=parser.parse_args()
    if args.output.resolve().is_relative_to(ROOT):
        parser.error("output must be outside repository")
    # Reserve exclusively: never overwrite a pre-existing evidence file.
    with args.output.open("x") as reserved:
        reserved.write('{"complete":false,"required_pass":false,"execution_authority":false,"records":[],"status":"reserved"}')
        reserved.flush()
        os.fsync(reserved.fileno())
    latest = {"complete":False,"required_pass":False,"execution_authority":False,"records":[]}
    def checkpoint(evidence):
        atomic_checkpoint(args.output,evidence)
        latest.clear()
        latest.update(evidence)
    checkpoint({"complete":False,"required_pass":False,"execution_authority":False,
                "records":[],"scope":"local-loopback-validation-only",
                "status":"initializing"})
    try:
        result=run(checkpoint=checkpoint)
        if not result["required_pass"]:
            result["complete"]=False
            checkpoint(result)
            sys.exit(1)
        print(json.dumps({k:result[k] for k in ("complete","required_pass","execution_authority")}))
    except BaseException as exc:
        # A recoverable exception preserves the last committed snapshot on disk.
        latest["complete"]=False
        latest["required_pass"]=False
        latest["execution_authority"]=False
        latest["failure_type"]=type(exc).__name__
        checkpoint(dict(latest))
        print(json.dumps({"complete":False,"required_pass":False,
                          "execution_authority":False,"failure_type":type(exc).__name__}),file=sys.stderr)
        raise

