"""Score round 2 by the rules in PREREG_round2.md from rows already pulled. Reads only, no network.

  python selfdistill/round2/score_round2.py
"""
import collections
import json
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
EV = os.path.join(HERE, "eval")
F1 = os.path.join(os.path.dirname(HERE), "fresh_eval")
DUP = "gen_fixed_point_9091_5a6264"   # same contract source as an old-eval target, see PREREG_round2.md
MARGIN = 0.02


def rows(path):
    return {r["target_id"]: r for r in map(json.loads, open(path))} if os.path.exists(path) else {}


def mean(xs):
    return sum(xs) / len(xs) if xs else float("nan")


def boot(d, B=10000, seed=20261204):
    rng = random.Random(seed)
    n = len(d)
    st = sorted(sum(d[rng.randrange(n)] for _ in range(n)) / n for _ in range(B))
    return st[int(0.025 * B)], st[int(0.975 * B) - 1]


def perm_p(d, B=20000, seed=7):
    rng = random.Random(seed)
    obs = abs(mean(d))
    hits = sum(abs(sum(x if rng.random() < 0.5 else -x for x in d) / len(d)) >= obs - 1e-12 for _ in range(B))
    return (hits + 1) / (B + 1)


def table(name, data):
    print(f"\n{name}\n{'model':6}  n    kill   valid  compile first_ok kill|valid")
    for m, R in data.items():
        R = list(R.values())
        v = [r for r in R if r["passed"]]
        print(f"{m:6}  {len(R):3}  {mean([r['kill_rate'] for r in R]):.3f}  {mean([r['passed'] for r in R]):.3f}  "
              f"{mean([r['compiled'] for r in R]):.3f}   {mean([r['first_turn_stage'] == 'graded' for r in R]):.3f}    "
              f"{mean([r['kill_rate'] for r in v]):.3f}")


def paired(label, A, B, keys=None, metric="kill_rate"):
    keys = sorted(set(A) & set(B)) if keys is None else keys
    d = [float(A[k][metric]) - float(B[k][metric]) for k in keys]
    if not d:
        print(f"{label}: no paired rows")
        return float("nan")
    lo, hi = boot(d)
    print(f"{label:34} n={len(d):3} {100 * mean(d):+.2f} pp (CI {100 * lo:+.2f} .. {100 * hi:+.2f}) p={perm_p(d):.4f} "
          f"W/L {sum(x > 1e-9 for x in d)}/{sum(x < -1e-9 for x in d)}")
    return mean(d)


sel = os.path.join(EV, "selection.json")
print("selection (old eval set, unseen_families, seeds 0+1):", json.load(open(sel)) if os.path.exists(sel) else "MISSING")
ep = os.path.join(EV, "epoch_checkpoints.txt")
print("epoch checkpoints:", open(ep).read().strip() if os.path.exists(ep) else "MISSING",
      "| selection_failed:", os.path.exists(os.path.join(EV, "selection_failed.txt")))

f2 = {m: {**rows(os.path.join(EV, f"fresh2_{m}_a", "extra.jsonl")), **rows(os.path.join(EV, f"fresh2_{m}_b", "extra.jsonl"))}
      for m in ("base", "ck12", "r2")}
f1 = {"base": {}, "ck12": {}, "r2": {}}
for c in ("a", "b"):
    for m in ("base", "ck12"):
        f1[m].update({f"{c}/{k}": v for k, v in rows(os.path.join(F1, f"{m}_{c}", "extra.jsonl")).items()})
    f1["r2"].update({f"{c}/{k}": v for k, v in rows(os.path.join(EV, f"fresh1_r2_{c}", "extra.jsonl")).items()})
table("fresh2 (seeds 9050-9099, decoding seed 0)", f2)
table("fresh1 (seeds 9000-9049; base and ck12 rows from job 6b12d2c9dccc34da944dea0c)", f1)

print("\npaired per target, kill rate (bootstrap 95% CI over targets; sign-flip permutation p)")
paired("fresh2  r2   - ck12", f2["r2"], f2["ck12"])
paired("fresh2  r2   - base", f2["r2"], f2["base"])
paired("fresh2  ck12 - base", f2["ck12"], f2["base"])
paired("fresh1  r2   - ck12", f1["r2"], f1["ck12"])
paired("fresh1  r2   - base", f1["r2"], f1["base"])
allr = {**{f"1/{k}": v for k, v in f1["r2"].items()}, **{f"2/{k}": v for k, v in f2["r2"].items()}}
allc = {**{f"1/{k}": v for k, v in f1["ck12"].items()}, **{f"2/{k}": v for k, v in f2["ck12"].items()}}
allb = {**{f"1/{k}": v for k, v in f1["base"].items()}, **{f"2/{k}": v for k, v in f2["base"].items()}}
d = paired("fresh1+fresh2  r2 - ck12 (DECISION)", allr, allc)
paired("fresh1+fresh2  r2 - ck12, valid", allr, allc, metric="passed")
paired("  same, without the shared contract", allr, allc, [k for k in sorted(set(allr) & set(allc)) if not k.endswith(DUP)])
paired("fresh1+fresh2  r2   - base", allr, allb)
paired("fresh1+fresh2  ck12 - base", allc, allb)

expect = 380   # 190 fresh1 + 190 fresh2
print(f"\nrows: r2 {len(allr)}, ck12 {len(allc)}, base {len(allb)}; paired r2/ck12 {len(set(allr) & set(allc))} of {expect}")
fam = collections.defaultdict(list)
for k in sorted(set(allr) & set(allc)):
    fam[allc[k]["family"]].append(k)
for f, ks in sorted(fam.items()):
    print(" ", f, len(ks), {m: round(mean([D[k]["kill_rate"] for k in ks if k in D]), 3)
                            for m, D in (("base", allb), ("ck12", allc), ("r2", allr))})
g = os.path.join(EV, "fresh2_r2_a", "summary.json")
if os.path.exists(g):
    print("general check (r2):", json.dumps(json.load(open(g)).get("general"))[:400])
if len(set(allr) & set(allc)) < expect or len(allb) < expect:
    print("\nDECISION: INCOMPLETE - not every target has a round-2 row; no swap on partial data")
elif d >= MARGIN:
    print(f"\nDECISION: round 2 replaces checkpoint-12 ({100 * d:+.2f} pp >= +2.00)")
else:
    print(f"\nDECISION: checkpoint-12 stays ({100 * d:+.2f} pp < +2.00); round 2 is a negative result")
