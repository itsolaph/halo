"""Print job statuses and the last N trainer log lines without blocking on a live stream.

usage: hf_job_peek.py TRAINER_ID [VLLM_ID ...] [--n 15] [--secs 40]
"""
import argparse, threading
from huggingface_hub import HfApi

ap = argparse.ArgumentParser()
ap.add_argument("ids", nargs="+")
ap.add_argument("--n", type=int, default=15)
ap.add_argument("--secs", type=int, default=40)
ap.add_argument("--grep", default=None)
a = ap.parse_args()
api = HfApi()
for j in a.ids:
    print(j, api.inspect_job(job_id=j).status.stage)
lines = []
def pull():
    try:
        for l in api.fetch_job_logs(job_id=a.ids[0]):
            lines.append(l)
    except Exception as e:
        lines.append(f"[log error {e}]")
t = threading.Thread(target=pull, daemon=True); t.start(); t.join(a.secs)
sel = [l for l in lines if (a.grep is None or any(g in l for g in a.grep.split("|")))]
print(f"[{len(lines)} log lines]")
print("\n".join(s[:300] for s in sel[-a.n:]))
