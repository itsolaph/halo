"""Wait until the selection job has scored both round-2 checkpoints on both decoding seeds, compute the selection
by the pre-registered rule, then stop that job before it starts the confirmation evals.

  HF_TOKEN=... python selfdistill/round2/wait_selection.py JOB_ID      (last line printed: r2e1 or r2e2)
"""
import json
import os
import sys
import time

from huggingface_hub import HfApi, cancel_job, inspect_job

BUCKET, P = "olaphlol/halo-runs", "evals/round2_d61955a/"
DEST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "eval")
tok = os.environ["HF_TOKEN"]
api = HfApi(token=tok)
job_id = sys.argv[1]
need = [f"{P}sel_{m}_s{s}/summary.json" for m in ("r2e1", "r2e2") for s in (0, 1)]
t0 = time.time()
while True:
    have = {f.path for f in api.list_bucket_tree(BUCKET, prefix=P, recursive=True) if getattr(f, "size", None)}
    if all(n in have for n in need):
        break
    stage = inspect_job(job_id=job_id, token=tok).status.stage
    if stage != "RUNNING" or time.time() - t0 > 40 * 60:
        raise SystemExit(f"selection incomplete: job {stage}, have {sorted(h for h in have if 'summary' in h)}")
    time.sleep(20)
try:
    cancel_job(job_id=job_id, token=tok)
except Exception as e:
    print("cancel failed:", type(e).__name__, e)
print("selection files complete after", round((time.time() - t0) / 60, 1), "min; job stage now",
      inspect_job(job_id=job_id, token=tok).status.stage)
pull = [p for p in have if p[len(P):].startswith("sel_") or p.endswith("epoch_checkpoints.txt")]
pairs = [(p, os.path.join(DEST, p[len(P):])) for p in pull]
for _, d in pairs:
    os.makedirs(os.path.dirname(d), exist_ok=True)
api.download_bucket_files(BUCKET, files=pairs)


def k(m):
    n = t = 0
    for s in (0, 1):
        v = json.load(open(os.path.join(DEST, f"sel_{m}_s{s}", "summary.json")))["splits"]["unseen_families"]
        n += v["episodes"]
        t += v["kill_rate"] * v["episodes"]
    return t / n


a, b = k("r2e1"), k("r2e2")
sel = "r2e2" if b > a else "r2e1"
json.dump({"r2e1": a, "r2e2": b, "selected": sel, "computed": "locally, same rule as the job"},
          open(os.path.join(DEST, "selection.json"), "w"))
print(json.dumps({"r2e1": round(a, 4), "r2e2": round(b, 4)}))
print(sel)
