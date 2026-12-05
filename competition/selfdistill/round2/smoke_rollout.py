"""Smoke test for selfdistill_rollout without a GPU: a stub server answers every chat with one target's own
reference suite, so the episode must come back passed with a transcript."""
import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

root = Path(sys.argv[1])
tdir = Path(sys.argv[2])
tdir.mkdir(parents=True, exist_ok=True)
src = sorted((root / "targets/gen/train").glob("*.json"))[0]
(tdir / src.name).write_text(src.read_text())
ref = json.loads(src.read_text())["reference_suite"]
ref = ref if isinstance(ref, str) else json.dumps(ref)
calls = []


class H(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        calls.append([m["role"] for m in body["messages"]])
        # first turn: no code, so the repair path is exercised; second turn: the reference suite
        text = "no code here" if len(calls) == 1 else f"```solidity\n{ref}\n```"
        out = json.dumps({"choices": [{"message": {"content": text}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


srv = HTTPServer(("127.0.0.1", 18765), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
out = tdir / "roll.jsonl"
p = subprocess.run([sys.executable, "-m", "invariantgym.selfdistill_rollout", "--model", "stub", "--seed", "10",
                    "--base-url", "http://127.0.0.1:18765/v1", "--targets", str(tdir), "--out", str(out),
                    "--workers", "1"], cwd=root, capture_output=True, text=True, timeout=500)
print(p.stdout[-600:], p.stderr[-1500:])
print("calls", calls)
r = json.loads(out.read_text().splitlines()[0])
print({k: (v if k not in ("code", "messages") else None) for k, v in r.items()})
print("roles", [m["role"] for m in r["messages"]] if r["messages"] else None, "code_len", len(r["code"] or ""))
