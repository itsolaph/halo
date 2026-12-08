"""Score Stage F: Real-Contract EVM Transfer Evaluation (OpenZeppelin v5.4.0 + Solmate + Solady + synth_b + real_bugs).

Computes 3-seed paired bootstrap (10,000 resamples over contracts) for base, prompted, ck12, and e2_ep1
overall across all real third-party contracts (OZ + Solmate + Solady) and broken down by codebase/kind.
"""
import argparse
import collections
import json
import os
import random
import re
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def load_arm_seeds(out_dir, arm, seeds=(0, 1, 2)):
    per_seed = []
    for s in seeds:
        p = os.path.join(out_dir, f"transfer_{arm}_s{s}", "extra.jsonl")
        if not os.path.isfile(p):
            return None
        per_seed.append({r["target_id"]: r for r in map(json.loads, open(p))})
    return per_seed


def paired_boot_multi(arm_a, arm_b, tids):
    # Average per contract across all decoding seeds, then paired bootstrap over contracts
    da = [st.mean(sd[t]["kill_rate"] for sd in arm_a) for t in tids]
    db = [st.mean(sd[t]["kill_rate"] for sd in arm_b) for t in tids]
    d = [a - b for a, b in zip(da, db)]
    m = st.mean(d)
    rng = random.Random(0)
    boots = sorted(st.mean(rng.choices(d, k=len(d))) for _ in range(10000))
    perm = sum(abs(st.mean(x * rng.choice((1, -1)) for x in d)) >= abs(m) - 1e-12 for _ in range(10000))
    wins = sum(x > 1e-9 for x in d)
    losses = sum(x < -1e-9 for x in d)
    ties = len(d) - wins - losses
    return {
        "n": len(d),
        "pp": round(100 * m, 2),
        "ci95": [round(100 * boots[249], 2), round(100 * boots[9749], 2)],
        "p": round((perm + 1) / 10001, 4),
        "wins": wins,
        "losses": losses,
        "ties": ties,
    }


def summarize_subset(arms_data, tids):
    res = {"n": len(tids), "arms": {}, "comparisons": {}}
    for arm, seeds in arms_data.items():
        per_s = [round(100 * st.mean(sd[t]["kill_rate"] for t in tids), 2) for sd in seeds]
        all_r = [sd[t] for sd in seeds for t in tids]
        res["arms"][arm] = {
            "kill": round(st.mean(per_s), 2),
            "per_seed": per_s,
            "valid": round(100 * st.mean(bool(r["passed"]) for r in all_r), 1),
            "compile": round(100 * st.mean(bool(r["compiled"]) for r in all_r), 1),
            "first_pass": round(100 * st.mean(r.get("first_turn_stage") == "pass" for r in all_r), 1),
        }
    for a, b in [("e2_ep1", "base"), ("e2_ep1", "ck12"), ("e2_ep1", "prompted"), ("ck12", "base"), ("ck12", "prompted")]:
        if a in arms_data and b in arms_data:
            res["comparisons"][f"{a}_minus_{b}"] = paired_boot_multi(arms_data[a], arms_data[b], tids)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=os.path.join(HERE, "out", "stageF_transfer"))
    ap.add_argument("--targets", default=os.path.join(HERE, "targets_all"))
    args = ap.parse_args()

    arms = ["base", "prompted", "ck12", "e2_ep1"]
    arms_data = {}
    for a in arms:
        d = load_arm_seeds(args.dir, a)
        if d is not None:
            arms_data[a] = d
    if len(arms_data) < 2:
        print(f"INCOMPLETE: found {list(arms_data)} in {args.dir}", file=sys.stderr)
        sys.exit(2)

    all_tids = sorted(set.intersection(*(set(sd) for seeds in arms_data.values() for sd in seeds)))

    # Load metadata (family + contract kind) from target JSONs
    meta = {}
    for tid in all_tids:
        p = os.path.join(args.targets, f"{tid}.json")
        if os.path.isfile(p):
            t = json.load(open(p))
            src = t["source"]
            if re.search(r"^\s*abstract\s+contract\b", src, re.M):
                kind = "abstract_contract"
            elif re.search(r"^\s*library\b", src, re.M):
                kind = "library"
            else:
                kind = "concrete_contract"
            meta[tid] = {"family": t.get("family", "?"), "kind": kind}

    real_3rd = [t for t in all_tids if meta.get(t, {}).get("family") in ("openzeppelin", "solmate", "solady")]
    out = {
        "total_targets": len(all_tids),
        "all_targets": summarize_subset(arms_data, all_tids),
        "real_third_party_all": summarize_subset(arms_data, real_3rd) if real_3rd else None,
        "by_family": {},
        "by_kind_third_party": {},
    }

    for fam in sorted({meta.get(t, {}).get("family", "?") for t in all_tids}):
        sub = [t for t in all_tids if meta.get(t, {}).get("family") == fam]
        out["by_family"][fam] = summarize_subset(arms_data, sub)

    for kind in sorted({meta.get(t, {}).get("kind", "?") for t in real_3rd}):
        sub = [t for t in real_3rd if meta.get(t, {}).get("kind") == kind]
        out["by_kind_third_party"][kind] = summarize_subset(arms_data, sub)

    print(json.dumps(out, indent=2))
    with open(os.path.join(HERE, "stageF_result.json"), "w") as f:
        json.dump(out, f, indent=2)


if __name__ == "__main__":
    main()
