"""Wait for a round-2 job, then pull a bucket prefix. Reads only.

  HF_TOKEN=... python selfdistill/round2/wait_pull.py JOB_ID BUCKET_PREFIX DEST_DIR [--no-wait]
"""
import collections
import json
import os
import sys
import time

from huggingface_hub import HfApi, inspect_job

BUCKET = "olaphlol/halo-runs"
tok = os.environ["HF_TOKEN"]
api = HfApi(token=tok)
job_id, prefix, dest = sys.argv[1], sys.argv[2].rstrip("/") + "/", sys.argv[3]

stage = "not polled"
if "--no-wait" not in sys.argv:
    t0 = time.time()
    while time.time() - t0 < 1.5 * 3600:
        try:
            stage = inspect_job(job_id=job_id, token=tok).status.stage
        except Exception as e:
            stage = f"inspect failed: {type(e).__name__}"
        if stage in ("COMPLETED", "ERROR", "CANCELED", "DELETED", "TIMEOUT"):
            break
        time.sleep(60)
    print("waited", round((time.time() - t0) / 60), "min")
print("job", job_id, "stage", stage)

files = [f.path for f in api.list_bucket_tree(BUCKET, prefix=prefix, recursive=True)
         if getattr(f, "path", None) and getattr(f, "size", None)]
pairs = [(p, os.path.join(dest, p[len(prefix):])) for p in files]
for _, d in pairs:
    os.makedirs(os.path.dirname(d), exist_ok=True)
if pairs:
    api.download_bucket_files(BUCKET, files=pairs)
print("downloaded", len(pairs), "files")

for _, d in sorted(pairs):
    if d.endswith(".jsonl") and "/old_s" in d or "/new_s" in d and d.endswith(".jsonl"):
        rows = [json.loads(x) for x in open(d)]
        ok = [r for r in rows if r["passed"]]
        hi = [r for r in ok if r["kill_rate"] >= 0.8]
        c = collections.Counter(r["stages"][0] for r in rows)
        print(os.path.basename(d), "episodes", len(rows), "passed", len(ok), "kill>=0.8", len(hi),
              "targets_hi", len({r["target_id"] for r in hi}), "first_turn", dict(c))
