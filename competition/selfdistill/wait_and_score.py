"""Wait for the self-distill eval job, pull its results from the bucket, and print paired numbers
against the base / GRPO rows already measured (nothink_eval). Reads only; launches nothing.

  HF_TOKEN=... python selfdistill/wait_and_score.py JOB_ID [--no-wait]
"""
import json
import os
import random
import sys
import time

from huggingface_hub import HfApi, inspect_job

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUCKET = "olaphlol/halo-runs"
PREFIX = "evals/nothink_selfdistill_d61955a/"
DEST = os.path.join(ROOT, "selfdistill", "eval")
REF = os.path.join(ROOT, "nothink_eval")
job_id = sys.argv[1]
tok = os.environ["HF_TOKEN"]
api = HfApi(token=tok)

stage = "?"
if "--no-wait" not in sys.argv:
    t0 = time.time()
    while time.time() - t0 < 2.4 * 3600:
        try:
            stage = inspect_job(job_id=job_id, token=tok).status.stage
        except Exception as e:  # network blip: keep waiting
            stage = f"inspect failed: {type(e).__name__}"
        if stage in ("COMPLETED", "ERROR", "CANCELED", "DELETED", "TIMEOUT"):
            break
        time.sleep(90)
print("job", job_id, "stage", stage, "waited", "n/a" if "--no-wait" in sys.argv else f"{(time.time() - t0) / 60:.0f} min")

files = [(f.path, getattr(f, "size", 0)) for f in api.list_bucket_tree(BUCKET, prefix=PREFIX, recursive=True)
         if getattr(f, "path", None) and getattr(f, "size", None)]
pairs = [(p, os.path.join(DEST, p[len(PREFIX):])) for p, _ in files]
for _, d in pairs:
    os.makedirs(os.path.dirname(d), exist_ok=True)
if pairs:
    api.download_bucket_files(BUCKET, files=pairs)
print("downloaded", len(pairs), "files")


def load(d, split="unseen_families"):
    p = os.path.join(d, f"{split}.jsonl")
    if not os.path.exists(p):
        return None
    return {r["target_id"]: r for r in map(json.loads, open(p)) if r}


def rows(root, name, split="unseen_families"):
    out = {}
    for s in (0, 1, 2):
        r = load(os.path.join(root, f"{name}_s{s}"), split)
        if r:
            out[s] = r
    return out


def mean(xs):
    return sum(xs) / len(xs) if xs else float("nan")


def boot(d, B=10000, seed=20261204):
    rng = random.Random(seed)
    n = len(d)
    st = sorted(sum(d[rng.randrange(n)] for _ in range(n)) / n for _ in range(B))
    return st[int(0.025 * B)], st[int(0.975 * B) - 1]


ref = {m: rows(REF, m) for m in ("base", "tuned")}
names = sorted({p[len(PREFIX):].split("_s")[0] for p, _ in files if "/" in p[len(PREFIX):]})
print("\nunseen_families (kill = mean mutation kill rate; first_ok = suite passes on turn 1)")
print(f"{'model':8} seeds  n   kill   valid  compile first_ok kill|valid")
table = dict(ref)
for n in names:
    table[n] = rows(DEST, n)
for m, by in table.items():
    R = [r for s in by for r in by[s].values()]
    if not R:
        print(f"{m:8} no rows"); continue
    v = [r for r in R if r["passed"]]
    print(f"{m:8} {len(by)}     {len(R):3} {mean([r['kill_rate'] for r in R]):.3f}  {mean([r['passed'] for r in R]):.3f}  "
          f"{mean([r['compiled'] for r in R]):.3f}   {mean([r['first_turn_stage'] == 'graded' for r in R]):.3f}    "
          f"{mean([r['kill_rate'] for r in v]):.3f}")

print("\npaired differences on shared targets and shared seeds (target bootstrap, 95% CI)")
for n in names:
    for other in ("base", "tuned"):
        seeds = sorted(set(table[n]) & set(table[other]))
        if not seeds:
            continue
        tids = sorted(set.intersection(*[set(table[n][s]) & set(table[other][s]) for s in seeds]))
        for metric in ("kill_rate", "passed"):
            d = [mean([float(table[n][s][t][metric]) - float(table[other][s][t][metric]) for s in seeds]) for t in tids]
            lo, hi = boot(d)
            w = sum(x > 1e-9 for x in d); l = sum(x < -1e-9 for x in d)
            print(f"{n} - {other:5} {metric:9} seeds {seeds} targets {len(tids)}: {100 * mean(d):+.2f} pp "
                  f"(CI {100 * lo:+.2f} .. {100 * hi:+.2f})  W/L {w}/{l}")

print("\nother splits and general (from summary.json)")
for n in names:
    for s in (0, 1, 2):
        p = os.path.join(DEST, f"{n}_s{s}", "summary.json")
        if os.path.exists(p):
            j = json.load(open(p))
            sp = j["splits"]
            print(n, "seed", s, {k: round(sp[k]["kill_rate"], 3) for k in sp}, "general", j.get("general"), "secs", j.get("secs"))
        else:
            print(n, "seed", s, "summary missing")
for m in ("base", "tuned"):
    for s in (0, 1, 2):
        j = json.load(open(os.path.join(REF, f"{m}_s{s}", "summary.json")))
        print(m, "seed", s, {k: round(j["splits"][k]["kill_rate"], 3) for k in j["splits"]}, "general", j.get("general"))
