"""Stage E Gate 2A scorer (matches PREREG_stageE.md & score_d1.py methodology).

Evaluates base, prompted, ck12, and e2_ep1 on brand-new held-out-family contracts (seeds 9200:9250)
across 3 decoding seeds (0, 1, 2). Paired bootstrap over targets (10,000 resamples, seed 0),
95% CI, two-sided sign-flip permutation p.
Gate 2A PASS iff:
  (1) e2_ep1 - ck12 >= +4.0 pp
  (2) e2_ep1 - prompted 95% CI lower bound > 0.0 pp
"""
import argparse
import json
import os
import random
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

ARMS = ["base", "prompted", "ck12", "e2_ep1"]


def load(d, arm, s):
    p = os.path.join(d, f"fresh3_{arm}_s{s}", "extra.jsonl")
    return {r["target_id"]: r for r in map(json.loads, open(p))}


def paired_test(a_map, b_map, tids):
    rng = random.Random(0)
    diffs = [a_map[t] - b_map[t] for t in tids]
    m = st.mean(diffs)
    boots = sorted(st.mean(rng.choices(diffs, k=len(diffs))) for _ in range(10000))
    perm = sum(abs(st.mean(x * rng.choice((1, -1)) for x in diffs)) >= abs(m) - 1e-12 for _ in range(10000))
    return {
        "pp": round(100 * m, 2),
        "ci95": [round(100 * boots[249], 2), round(100 * boots[9749], 2)],
        "p": round((perm + 1) / 10001, 4),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=os.path.join(HERE, "gate2a"))
    ap.add_argument("--out", default=os.path.join(HERE, "gate2a_result.json"))
    args = ap.parse_args()

    runs = {a: [load(args.dir, a, s) for s in range(3)] for a in ARMS}
    tids = sorted(set.intersection(*[set(r) for a in ARMS for r in runs[a]]))
    if not tids:
        print("ERROR: zero overlapping target_ids", file=sys.stderr)
        sys.exit(2)

    out = {
        "targets": len(tids),
        "episodes_per_arm": len(tids) * 3,
        "per_seed": {},
        "mean": {},
        "valid": {},
        "compile": {},
        "first_file_passes": {},
        "mean_turns": {},
        "comparisons": {},
    }
    per_t = {}
    for a in ARMS:
        out["per_seed"][a] = [round(100 * st.mean(r[t]["kill_rate"] for t in tids), 2) for r in runs[a]]
        per_t[a] = {t: st.mean(r[t]["kill_rate"] for r in runs[a]) for t in tids}
        out["mean"][a] = round(100 * st.mean(per_t[a].values()), 2)
        rows = [r[t] for r in runs[a] for t in tids]
        out["valid"][a] = round(100 * sum(bool(x["passed"]) for x in rows) / len(rows), 1)
        out["compile"][a] = round(100 * sum(bool(x["compiled"]) for x in rows) / len(rows), 1)
        # first file passes on the original contract: grader stage "graded" ("pass" is the stage at which a compiled
        # file FAILS on the original; counting it was a bug fixed on 8 Dec)
        out["first_file_passes"][a] = round(100 * sum(x.get("first_turn_stage") == "graded" for x in rows) / len(rows), 1)
        out["mean_turns"][a] = round(st.mean(x["turns"] for x in rows), 2)

    pairs = [
        ("e2_ep1", "ck12"),
        ("e2_ep1", "prompted"),
        ("e2_ep1", "base"),
        ("ck12", "base"),
        ("ck12", "prompted"),
    ]
    for a, b in pairs:
        out["comparisons"][f"{a}_minus_{b}"] = paired_test(per_t[a], per_t[b], tids)

    fam = {}
    for t in tids:
        f = t.split("_9")[0].replace("gen_", "")
        fam.setdefault(f, []).append(t)
    out["per_family"] = {
        f: {"n": len(ts), **{a: round(100 * st.mean(per_t[a][t] for t in ts), 1) for a in ARMS}}
        for f, ts in sorted(fam.items())
    }

    c_ck12 = out["comparisons"]["e2_ep1_minus_ck12"]
    c_prompt = out["comparisons"]["e2_ep1_minus_prompted"]
    pass_ck12 = c_ck12["pp"] >= 4.0
    pass_prompt = c_prompt["ci95"][0] > 0.0
    out["gate2a_checks"] = {
        "beat_ck12_ge_4pp": pass_ck12,
        "beat_prompted_ci95_gt_0": pass_prompt,
    }
    out["verdict"] = "PASS_GATE2A (proceed to Gate 2B)" if (pass_ck12 and pass_prompt) else "FAIL_GATE2A (keep ck12)"

    print(json.dumps(out, indent=2))
    with open(args.out, "w") as f:
        json.dump(out, f, indent=2)


if __name__ == "__main__":
    main()
