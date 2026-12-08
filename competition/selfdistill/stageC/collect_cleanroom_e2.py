"""Collect the clean-room jobs of the submitted adapter (e2_ep1): job state, minutes, cost, and the eval numbers.

Reads cleanroom_e2_jobs.txt next to this file (name job_id run image), pulls evals/<run>/ from the bucket into
selfdistill/stageC/<run>/ (the retrained adapter's weights go to ../../cleanroom_e2_retrain/ instead: too big for
the fork), prints one line per job and the per-seed / mean kill rates on unseen_families.

  HF_TOKEN=... python selfdistill/stageC/collect_cleanroom_e2.py [--no-download]
"""
import datetime as dt
import json
import os
import sys

from huggingface_hub import HfApi

W = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BUCKET = "olaphlol/halo-runs"
HERE = os.path.join(W, "selfdistill", "stageC")
BIG = os.path.join(W, "cleanroom_e2_retrain")
USD_PER_MIN = 5.0 / 60  # h200, from /api/jobs/hardware
api = HfApi(token=os.environ["HF_TOKEN"])

jobs = [l.split() for l in open(os.path.join(HERE, "cleanroom_e2_jobs.txt")) if l.strip() and not l.startswith("#")]
now = dt.datetime.now(dt.timezone.utc)
total_min = 0.0
out = {"jobs": {}, "seeds": {}}
for name, jid, run, image in jobs:
    j = api.inspect_job(job_id=jid)
    st = j.status.stage
    t0 = getattr(j, "started_at", None) or j.created_at
    t1 = getattr(j, "finished_at", None) or (now if st in ("RUNNING", "PENDING") else None)
    mins = (t1 - t0).total_seconds() / 60 if (t0 and t1) else float("nan")
    total_min += 0 if mins != mins else mins
    out["jobs"][name] = {"id": jid, "run": run, "image": image, "stage": st, "minutes": round(mins, 1),
                         "usd": round(mins * USD_PER_MIN, 2)}
    if "--no-download" not in sys.argv:
        files = [f.path for f in api.list_bucket_tree(BUCKET, prefix=f"evals/{run}/", recursive=True)
                 if getattr(f, "path", None) and getattr(f, "size", None)]
        pairs = []
        for p in files:
            rel = p[len(f"evals/{run}/"):]
            dest = os.path.join(BIG, run, rel) if rel.endswith(".safetensors") else os.path.join(HERE, run, rel)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            pairs.append((p, dest))
        if pairs:
            api.download_bucket_files(BUCKET, files=pairs)
    d = os.path.join(HERE, run)
    timing = open(os.path.join(d, "timing.txt")).read().strip() if os.path.isfile(os.path.join(d, "timing.txt")) else ""
    print(f"{name:9s} {jid} {st:10s} {mins:6.1f} min ${mins * USD_PER_MIN:5.2f} | {timing.splitlines()[-1] if timing else ''}")
    for sub in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        p = os.path.join(d, sub, "summary.json")
        if os.path.isfile(p):
            s = json.load(open(p))
            u = s["splits"]["unseen_families"]
            out["seeds"][sub] = {"kill": 100 * u["kill_rate"], "valid": 100 * u["valid_suite"],
                                 "compile": 100 * u["compile"], "first_turn_valid": 100 * u["first_turn_valid"],
                                 "episodes": u["episodes"], "eval_secs": s.get("secs"),
                                 "other_splits": {k: round(100 * v["kill_rate"], 2) for k, v in s["splits"].items()
                                                  if k != "unseen_families"}}
print(f"total {total_min:.1f} H200-min, ${total_min * USD_PER_MIN:.2f}")
for k, v in sorted(out["seeds"].items()):
    print(f"  {k:12s} kill {v['kill']:6.2f}  valid {v['valid']:6.2f}  compile {v['compile']:6.2f}  "
          f"first-turn {v['first_turn_valid']:5.2f}  n {v['episodes']}  eval {v['eval_secs']} s  other {v['other_splits']}")
for arm in ("base", "tuned", "retrain"):
    ks = [out["seeds"][f"{arm}_s{s}"]["kill"] for s in (0, 1, 2) if f"{arm}_s{s}" in out["seeds"]]
    if ks:
        out[arm + "_mean"] = sum(ks) / len(ks)
        print(f"{arm} mean over {len(ks)} seeds: {sum(ks) / len(ks):.2f}  ({', '.join(f'{k:.2f}' for k in ks)})")
paired = [out["seeds"][f"tuned_s{s}"]["kill"] - out["seeds"][f"base_s{s}"]["kill"] for s in (0, 1, 2)
          if f"tuned_s{s}" in out["seeds"] and f"base_s{s}" in out["seeds"]]
if paired:
    print("tuned - base per seed:", ", ".join(f"{x:+.2f}" for x in paired))
json.dump(out, open(os.path.join(HERE, "cleanroom_e2_summary.json"), "w"), indent=1)
