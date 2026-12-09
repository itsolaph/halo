"""Step 2 against the prompted base, averaged over the submitted adapter and its three retrains. Post-hoc audit.

The pre-registered Gate 2A margin over the prompted base (+5.6 points) is for the one submitted adapter, e2_ep1.
The Gate 2B retrain check trained step 2 again from scratch three times (training seeds 101, 202, 303) and ran
each once (decoding seed 0) on the same 194 Gate 2A contracts. This asks what the margin looks like if you average
over all four adapters, with an interval that also counts how much training seed moves the result.

Hierarchical bootstrap: each resample draws 4 adapters with replacement from the 4, and 194 contracts with
replacement (the same draw for every adapter, so the comparison stays paired by contract), and averages the
per-contract margin over both. 10,000 resamples.

  python3 selfdistill/audit/retrain_margin.py      # -> selfdistill/audit/retrain_margin.json
"""
import os
import random

from common import SD, SEEDS, boot, jsonl, mean, paired, per_target, write


def kill(r):
    return float(r["kill_rate"])


def hier_boot(scores, ref, keys, B=10000, seed=20261209):
    """scores: [target -> score] per adapter; ref: target -> score. CI of mean over adapters of mean over contracts."""
    rng = random.Random(seed)
    A, n = len(scores), len(keys)
    diffs = [[s[k] - ref[k] for k in keys] for s in scores]
    st = []
    for _ in range(B):
        ad = [rng.randrange(A) for _ in range(A)]
        ct = [rng.randrange(n) for _ in range(n)]
        st.append(mean(mean(diffs[a][c] for c in ct) for a in ad))
    st.sort()
    return st[int(0.025 * B)], st[int(0.975 * B) - 1]


def main():
    g2a = os.path.join(SD, "stageE", "gate2a")
    rt = os.path.join(SD, "stageE", "gate2b", "retrain")
    files = {f"gate2a/{a}_s{s}": os.path.join(g2a, f"fresh3_{a}_s{s}", "extra.jsonl") for a in ("prompted", "e2_ep1") for s in SEEDS}
    files.update({f"retrain/{a}": os.path.join(rt, f"retrain_{a}", "extra.jsonl") for a in ("e2_ep1", "e2_s101", "e2_s202", "e2_s303")})
    rows = {k: jsonl(p) for k, p in files.items()}
    listed = sorted(line.split()[1][:-5] for line in open(os.path.join(SD, "stageE_targets_gate2_sha256.txt")))
    check = {k: {"rows": len(v), "contracts": len({r["target_id"] for r in v}), "seeds": sorted({r["seed"] for r in v}),
                 "same_194_as_hash_list": sorted({r["target_id"] for r in v}) == listed} for k, v in rows.items()}
    keys = listed

    prompted3 = per_target([r for s in SEEDS for r in rows[f"gate2a/prompted_s{s}"]], kill)
    prompted0 = per_target(rows["gate2a/prompted_s0"], kill)
    e2_3 = per_target([r for s in SEEDS for r in rows[f"gate2a/e2_ep1_s{s}"]], kill)
    e2_0_gate2a = per_target(rows["gate2a/e2_ep1_s0"], kill)
    e2_0_rerun = per_target(rows["retrain/e2_ep1"], kill)
    retr = {a: per_target(rows[f"retrain/{a}"], kill) for a in ("e2_s101", "e2_s202", "e2_s303")}

    def level(t):
        return round(100 * mean(t[k] for k in keys), 2)

    def summary(adapters, ref, ref_name):
        names = list(adapters)
        lo, hi = hier_boot([adapters[a] for a in names], ref, keys)
        per = {a: dict(kill=level(adapters[a]), **{"minus_" + ref_name: paired(adapters[a], ref, keys)}) for a in names}
        est = mean(mean(adapters[a][k] - ref[k] for k in keys) for a in names)
        order = sorted(names, key=lambda a: level(adapters[a]))
        return {"adapters": names, "reference": ref_name, "reference_kill": level(ref),
                "mean_of_adapters_kill": round(mean(level(adapters[a]) for a in names), 2),
                "margin_pp": round(100 * est, 2), "hier_ci95": [round(100 * lo, 2), round(100 * hi, 2)],
                "per_adapter": per, "lowest": order[0], "highest": order[-1]}

    out = {
        "note": "post-hoc; not pre-registered. Retrains ran decoding seed 0 only.",
        "checks": check,
        # what was asked: the submitted adapter's pre-registered 3-seed score plus the three retrains (seed 0 each),
        # against the prompted base over its 3 seeds (42.04)
        "four_adapters_vs_prompted_3seed": summary(
            {"e2_ep1 (gate 2A, 3 seeds)": e2_3, **{k + " (seed 0)": v for k, v in retr.items()}}, prompted3, "prompted_3seed"),
        # like for like: all four adapters at decoding seed 0, from the same retrain check, against prompted seed 0
        "four_adapters_vs_prompted_seed0": summary(
            {"e2_ep1 (rerun in the retrain check, seed 0)": e2_0_rerun, **{k + " (seed 0)": v for k, v in retr.items()}},
            prompted0, "prompted_seed0"),
        # same adapter, same decoding seed, two separate runs: how much the run itself moves the score
        "e2_ep1_seed0_two_runs": {"gate2a": level(e2_0_gate2a), "retrain_check": level(e2_0_rerun),
                                  "rerun_minus_gate2a": paired(e2_0_rerun, e2_0_gate2a, keys)},
    }
    write("retrain_margin.json", out)
    for k in ("four_adapters_vs_prompted_3seed", "four_adapters_vs_prompted_seed0"):
        s = out[k]
        print(f"{k}: mean of 4 adapters {s['mean_of_adapters_kill']} vs {s['reference']} {s['reference_kill']} -> "
              f"{s['margin_pp']:+.2f} pp, hierarchical CI {s['hier_ci95'][0]:+.2f}..{s['hier_ci95'][1]:+.2f}; lowest {s['lowest']}")
        for a, v in s["per_adapter"].items():
            c = v["minus_" + s["reference"]]
            print(f"   {a:<46} {v['kill']:6.2f}  {c['pp']:+6.2f}  CI {c['ci95'][0]:+.2f}..{c['ci95'][1]:+.2f}  p={c['p']}")
    print("e2_ep1 seed 0, two runs:", out["e2_ep1_seed0_two_runs"])
    print("checks:", {k: (v["contracts"], v["seeds"], v["same_194_as_hash_list"]) for k, v in check.items()})


if __name__ == "__main__":
    main()
