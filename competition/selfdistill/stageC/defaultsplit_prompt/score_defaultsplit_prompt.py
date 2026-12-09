"""Score the prompted arms on the judges' default split (unseen_families, 111 contracts, seeds 0-2).

Arms: base, tuned (existing clean-room rows, ../cleanroom_e2_{base,tuned}_s<N>_fc0f46b9), pbase (base +
prompts/strong_baseline.md) and ptuned (tuned adapter + same prompt) (../cleanroom_e2_{pbase,ptuned}_s<N>_dc10320f).
Paired bootstrap: resample the 111 contracts with replacement (10,000 draws, seed 20261209); each contract's value is
its mean over the 3 seeds, so the pair is contract+seed averaged within contract. Writes rows.jsonl and summary.json.

  python3 score_defaultsplit_prompt.py
"""
import json
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
STAGEC = os.path.dirname(HERE)
SRC = {"base": "cleanroom_e2_base_s{s}_fc0f46b9/base_s{s}", "tuned": "cleanroom_e2_tuned_s{s}_fc0f46b9/tuned_s{s}",
       "pbase": "cleanroom_e2_pbase_s{s}_dc10320f/pbase_s{s}", "ptuned": "cleanroom_e2_ptuned_s{s}_dc10320f/ptuned_s{s}"}
SEEDS = (0, 1, 2)
KEEP = ("target_id", "family", "stages", "compiled", "passed", "kill_rate", "killed", "graded", "first_turn_stage", "turns")

rows = {}  # arm -> seed -> {target: row}
for arm, pat in SRC.items():
    rows[arm] = {}
    for s in SEEDS:
        p = os.path.join(STAGEC, pat.format(s=s), "unseen_families.jsonl")
        rows[arm][s] = {r["target_id"]: r for r in map(json.loads, open(p))}
targets = sorted(rows["base"][0])
for arm in rows:
    for s in SEEDS:
        assert sorted(rows[arm][s]) == targets, (arm, s)
assert len(targets) == 111

with open(os.path.join(HERE, "rows.jsonl"), "w") as f:
    for arm in rows:
        for s in SEEDS:
            for t in targets:
                f.write(json.dumps({"arm": arm, "seed": s, **{k: rows[arm][s][t].get(k) for k in KEEP}}) + "\n")


def per_contract(arm, key=lambda r: r["kill_rate"]):
    return {t: sum(key(rows[arm][s][t]) for s in SEEDS) / len(SEEDS) for t in targets}


def pct(arm, s, key):
    return 100 * sum(key(rows[arm][s][t]) for t in targets) / len(targets)


METRICS = {"kill": lambda r: r["kill_rate"], "valid": lambda r: float(r["passed"]),
           "compile": lambda r: float(r["compiled"]), "first_turn_valid": lambda r: float(r["first_turn_stage"] == "graded")}
out = {"n_contracts": len(targets), "seeds": list(SEEDS), "arms": {}, "paired": {}}
for arm in rows:
    a = {}
    for m, key in METRICS.items():
        per_seed = [pct(arm, s, key) for s in SEEDS]
        a[m] = {"per_seed": [round(x, 2) for x in per_seed], "mean": round(sum(per_seed) / 3, 2)}
    out["arms"][arm] = a

rng = random.Random(20261209)
B = 10000
idx = [[rng.randrange(len(targets)) for _ in targets] for _ in range(B)]


def paired(x, y, key=lambda r: r["kill_rate"]):
    dx, dy = per_contract(x, key), per_contract(y, key)
    d = [100 * (dx[t] - dy[t]) for t in targets]
    mean = sum(d) / len(d)
    bs = sorted(sum(d[i] for i in ix) / len(ix) for ix in idx)
    wins = sum(1 for v in d if v > 1e-9)
    losses = sum(1 for v in d if v < -1e-9)
    # same, per seed (resample contracts, pair by contract within the seed)
    ps = []
    for s in SEEDS:
        ds = [100 * (key(rows[x][s][t]) - key(rows[y][s][t])) for t in targets]
        ps.append(round(sum(ds) / len(ds), 2))
    return {"diff_pp": round(mean, 2), "ci95": [round(bs[int(0.025 * B)], 2), round(bs[int(0.975 * B) - 1], 2)],
            "contracts_better": wins, "contracts_worse": losses, "per_seed_diff_pp": ps}


PAIRS = [("pbase", "base"), ("tuned", "base"), ("ptuned", "base"), ("ptuned", "tuned"), ("tuned", "pbase"),
         ("ptuned", "pbase")]
for x, y in PAIRS:
    out["paired"][f"{x}-{y}"] = paired(x, y)
    out["paired"][f"{x}-{y}"]["valid_diff"] = paired(x, y, lambda r: float(r["passed"]))
json.dump(out, open(os.path.join(HERE, "summary.json"), "w"), indent=1)

print(f"{'arm':8s} {'kill s0/s1/s2':24s} {'mean':>6s} {'valid':>6s} {'compile':>7s}")
for arm, a in out["arms"].items():
    print(f"{arm:8s} {'/'.join('%.2f' % v for v in a['kill']['per_seed']):24s} {a['kill']['mean']:6.2f} "
          f"{a['valid']['mean']:6.2f} {a['compile']['mean']:7.2f}")
for k, v in out["paired"].items():
    print(f"{k:14s} {v['diff_pp']:+6.2f} pp  CI {v['ci95'][0]:+.2f}..{v['ci95'][1]:+.2f}  better/worse {v['contracts_better']}/"
          f"{v['contracts_worse']}  per seed {v['per_seed_diff_pp']}")
