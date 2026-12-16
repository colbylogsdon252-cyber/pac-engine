"""Independent Python HTTP client. No PAC imports."""
import http.client
import json
import sys
from pathlib import Path

def run(port, key, cases):
    rows = []
    for case in cases:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            headers = {"Content-Type": "application/json"}
            if case.get("auth") != "missing":
                headers["Authorization"] = "Bearer " + ("incorrect" if case.get("auth") == "wrong" else key)
            conn.request(case["method"], case["path"], body=case.get("body"), headers=headers)
            res = conn.getresponse()
            raw = res.read(65537)
            if len(raw) > 65536:
                raise ValueError("response limit")
            try:
                body = json.loads(raw)
            except (ValueError, UnicodeError):
                body = None
            rows.append({"id": case["id"], "status": res.status, "body": body, "transport": "http"})
        except (OSError, http.client.HTTPException):
            rows.append({"id": case["id"], "status": None, "body": None, "transport": "unavailable"})
        finally:
            conn.close()
    return rows

if __name__ == "__main__":
    print(json.dumps(run(int(sys.argv[1]), Path(sys.argv[2]).read_text().strip(), json.load(sys.stdin)), allow_nan=False))
