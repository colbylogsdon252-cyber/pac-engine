"""I4-E2.4: independent synthetic adversarial assessment; no engine runtime."""
import copy
import itertools
import json
import random
import sys
from pathlib import Path
import harness as h

def run():
    keys = ("A","Epre","Gpre","Vpre","Rpre","Epost","Gpost","Vpost","Rpost")
    identity = {"revision":"synthetic-r","tree":"synthetic-t","contract_sha256":"synthetic-c"}
    names = ["valid","unavailable"]
    rows = [{"case":"valid","pass":True,"status":200,"response":{"valid":True,"message":"Payload conforms to PAC contract"}},
            {"case":"unavailable","pass":True,"status":None,"response":None}]
    base = {"identity":identity,"started":900,"ended":1000,"records":rows,
            "records_sha256":h.digest(rows),"execution_authority":False,
            "boundary_preserved":True,"complete":True,"repeat_match":True,
            "pre":{"scope":"local-validation-only","identity":identity,
                   "boundary":"loopback-no-portal-no-execution","ready":True,
                   "limitations":"local-trust-no-deployment-claim"}}
    records = []
    def record(name, expected, observed):
        records.append({"case":name,"expected":expected,"observed":observed,"pass":expected==observed})
    def assess(b):
        return h.evaluate(h.assess_evidence(b,identity,names,1000))[1]
    for i, values in enumerate(itertools.product(("PASS","FAIL","INDETERMINATE","NOT TESTED"),repeat=9)):
        expected = (values[:5]==("PASS",)*5,values==("PASS",)*9)
        record("matrix-"+str(i),expected,h.evaluate(dict(zip(keys,values))))
    record("positive",True,assess(base))
    for k in keys:
        for bad in (None,True,1,"INAPPLICABLE","pass",[],{}):
            b=dict.fromkeys(keys,"PASS"); b[k]=bad
            record("invalid-"+k+repr(bad),False,h.evaluate(b)[1])
        b=dict.fromkeys(keys,"PASS"); del b[k]
        record("missing-"+k,False,h.evaluate(b)[1])
    for field,value in (("identity",{}),("ended",699),("ended",1001),("started",1001),
                        ("execution_authority",True),("boundary_preserved",False),
                        ("complete",False),("repeat_match",False),("records_sha256","bad")):
        b=copy.deepcopy(base); b[field]=value
        record("field-"+field,False,assess(b))
    for field in base["pre"]:
        b=copy.deepcopy(base); del b["pre"][field]
        record("pre-"+field,False,assess(b))
    for name,mutate,rehash in (
        ("omission",lambda b:b["records"].pop(),True),
        ("duplicate",lambda b:b["records"].append(copy.deepcopy(b["records"][0])),True),
        ("contradiction",lambda b:b["records"][0].update({"pass":False}),True),
        ("tamper",lambda b:b["records"][0].update({"status":500}),False),
        ("rehash-false-observation",lambda b:b["records"][0].update({"status":500,"response":None}),True),
        ("fabricated-pass-only",lambda b:b.update(records=[{"case":n,"pass":True} for n in names]),True),
        ("transport-as-validation",lambda b:b["records"][0].update({"status":None,"response":None}),True),
        ("unexpected-authority",lambda b:b["records"][0]["response"].update({"execution_authority":True}),True)):
        b=copy.deepcopy(base); mutate(b)
        if rehash: b["records_sha256"]=h.digest(b["records"])
        record(name,False,assess(b))
    rng=random.Random(42)
    for i in range(1000):
        b=copy.deepcopy(base)
        for field in rng.sample(["complete","repeat_match","boundary_preserved"],rng.randint(1,3)):
            b[field]=False
        record("compound-"+str(i),False,assess(b))
    failures=[r for r in records if not r["pass"]]
    return {"complete":True,"required_pass":not failures,"count":len(records),
            "failures":failures,"execution_authority":False,"scope":"synthetic-local-consistency",
            "harness_revision":"3d23038ca7c7c635c4efc3e9b5b617cbcc542bd4"}

if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser(); p.add_argument("--output",type=Path,required=True); a=p.parse_args()
    if a.output.resolve().is_relative_to(h.ROOT): p.error("Output must be outside checkout")
    result=run()
    with a.output.open("x",encoding="utf-8") as f: json.dump(result,f,sort_keys=True)
    print(json.dumps(result,sort_keys=True))
    sys.exit(0 if result["required_pass"] else 1)
