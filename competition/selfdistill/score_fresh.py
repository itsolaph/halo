"""Wait for the fresh-item confirmation job, pull its rows and print the paired comparison. Reads only.

  HF_TOKEN=... python selfdistill/score_fresh.py JOB_ID [--no-wait]
"""
import collections
import json
import os
import random
import sys
import time

from huggingface_hub import HfApi, inspect_job

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUCKET = "olaphlol/halo-runs"
PREFIX = "evals/fresh9000_d61955a/"
DEST = os.path.join(ROOT, "selfdistill", "fresh_eval")
tok = os.environ["HF_TOKEN"]
api = HfApi(token=tok)
job_id = sys.argv[1]

stage = "not polled"
if "--no-wait" not in sys.argv:
    t0 = time.time()
    while time.time() - t0 < 1.3 * 3600:
        try:
            stage = inspect_job(job_id=job_id, token=tok).status.stage
        except Exception as e:
            stage = f"inspect failed: {type(e).__name__}"
        if stage in ("COMPLETED", "ERROR", "CANCELED", "DELETED", "TIMEOUT"):
            break
        time.sleep(90)
    print("waited", round((time.time() - t0) / 60), "min")
print("job", job_id, "stage", stage)

files = [f.path for f in api.list_bucket_tree(BUCKET, prefix=PREFIX, recursive=True)
         if getattr(f, "path", None) and getattr(f, "size", None)]
pairs = [(p, os.path.join(DEST, p[len(PREFIX):])) for p in files]
for _, d in pairs:
    os.makedirs(os.path.dirname(d), exist_ok=True)
if pairs:
    api.download_bucket_files(BUCKET, files=pairs)
print("downloaded", len(pairs), "files")


def mean(xs):
    return sum(xs) / len(xs) if xs else float("nan")


def boot(d, B=10000, seed=20261204):
    rng = random.Random(seed)
    n = len(d)
    st = sorted(sum(d[rng.randrange(n)] for _ in range(n)) / n for _ in range(B))
    return st[int(0.025 * B)], st[int(0.975 * B) - 1]


def perm_p(d, B=20000, seed=7):
    """Two-sided sign-flip permutation p-value for mean(d) = 0."""
    rng = random.Random(seed)
    obs = abs(mean(d))
    hits = sum(abs(sum(x if rng.random() < 0.5 else -x for x in d) / len(d)) >= obs - 1e-12 for _ in range(B))
    return (hits + 1) / (B + 1)


MODELS = ("base", "tuned", "ck12")
data = {}
for m in MODELS:
    for c in ("a", "b"):
        p = os.path.join(DEST, f"{m}_{c}", "extra.jsonl")
        if os.path.exists(p):
            data[(m, c)] = {r["target_id"]: r for r in map(json.loads, open(p))}
chunks = [c for c in ("a", "b") if all((m, c) in data for m in MODELS)]
print("complete chunks:", chunks, {k: len(v) for k, v in data.items()})
if not chunks:
    raise SystemExit("no complete chunk")
tids = [(c, t) for c in chunks for t in sorted(set.intersection(*[set(data[(m, c)]) for m in MODELS]))]
print("fresh targets scored by all three models:", len(tids))
print(f"\n{'model':6}  kill   valid  compile first_ok kill|valid")
for m in MODELS:
    R = [data[(m, c)][t] for c, t in tids]
    v = [r for r in R if r["passed"]]
    print(f"{m:6}  {mean([r['kill_rate'] for r in R]):.3f}  {mean([r['passed'] for r in R]):.3f}  "
          f"{mean([r['compiled'] for r in R]):.3f}   {mean([r['first_turn_stage'] == 'graded' for r in R]):.3f}    "
          f"{mean([r['kill_rate'] for r in v]):.3f}")
print("\npaired, per target (bootstrap over targets, 95% CI; sign-flip permutation p)")
for a, b in (("ck12", "base"), ("ck12", "tuned"), ("tuned", "base")):
    for metric in ("kill_rate", "passed"):
        d = [float(data[(a, c)][t][metric]) - float(data[(b, c)][t][metric]) for c, t in tids]
        lo, hi = boot(d)
        print(f"{a:5} - {b:5} {metric:9}: {100 * mean(d):+.2f} pp (CI {100 * lo:+.2f} .. {100 * hi:+.2f}) p={perm_p(d):.4f} "
              f"W/L {sum(x > 1e-9 for x in d)}/{sum(x < -1e-9 for x in d)}")
print("\nper chunk and per family, kill rate")
for c in chunks:
    print(" chunk", c, {m: round(mean([data[(m, c)][t]["kill_rate"] for cc, t in tids if cc == c]), 3) for m in MODELS})
fam = collections.defaultdict(list)
for c, t in tids:
    fam[data[("base", c)][t]["family"]].append((c, t))
for f, ts in sorted(fam.items()):
    print(" ", f, len(ts), {m: round(mean([data[(m, c)][t]["kill_rate"] for c, t in ts]), 3) for m in MODELS})
