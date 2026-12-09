"""Pull the six prompted-arm jobs (jobs.txt) from the bucket into ../<run>/ and print state, minutes and cost."""
import os
from huggingface_hub import HfApi
HERE = os.path.dirname(os.path.abspath(__file__))
ST = os.path.dirname(HERE)
BUCKET = "olaphlol/halo-runs"
api = HfApi(token=os.environ["HF_TOKEN"])
tot = 0.0
for l in open(os.path.join(HERE, "jobs.txt")):
    if not l.strip() or l.startswith("#"):
        continue
    name, jid, run, _ = l.split()
    j = api.inspect_job(job_id=jid)
    secs = j.durations.running_secs if getattr(j, "durations", None) and getattr(j.durations, "running_secs", None) else float("nan")
    tot += 0 if secs != secs else secs
    files = [f.path for f in api.list_bucket_tree(BUCKET, prefix=f"evals/{run}/", recursive=True) if getattr(f, "path", None) and getattr(f, "size", None)]
    pairs = []
    for p in files:
        dest = os.path.join(ST, run, p[len(f"evals/{run}/"):])
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        pairs.append((p, dest))
    if pairs:
        api.download_bucket_files(BUCKET, files=pairs)
    t = os.path.join(ST, run, "timing.txt")
    print(f"{name:9s} {jid} {j.status.stage:10s} {secs/60:5.1f} min ${secs/3600*5:5.2f} | {open(t).read().strip().splitlines()[-1] if os.path.exists(t) else ''}")
print(f"total {tot/60:.1f} H200-min ${tot/3600*5:.2f}")
