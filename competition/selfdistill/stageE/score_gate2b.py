"""Score Stage E Gate 2B: full general check (base, ck12, e2_ep1) + 3-seed retrain stability (seeds 101, 202, 303)."""
import json
import os
import random
import statistics as st
import sys

G2B = os.path.dirname(os.path.abspath(__file__))
G2A = os.path.join(G2B, "gate2a")


def load_extra(path):
    return {r["target_id"]: r for r in map(json.loads, open(path))}


def paired_boot(a_map, b_map, tids):
    d = [a_map[t]["kill_rate"] - b_map[t]["kill_rate"] for t in tids]
    m = st.mean(d)
    rng = random.Random(0)
    boots = sorted(st.mean(rng.choices(d, k=len(d))) for _ in range(10000))
    perm = sum(abs(st.mean(x * rng.choice((1, -1)) for x in d)) >= abs(m) - 1e-12 for _ in range(10000))
    return {
        "pp": round(100 * m, 2),
        "ci95": [round(100 * boots[249], 2), round(100 * boots[9749], 2)],
        "p": round((perm + 1) / 10001, 4),
    }


def main():
    out = {"general": {}, "mmlu_full": {}, "think32k": {}, "retrains": {}}

    gen_dir = os.path.join(G2B, "gate2b", "gen")
    for arm in ["base", "ck12", "e2_ep1"]:
        p = os.path.join(gen_dir, f"gen_{arm}", "summary.json")
        if os.path.isfile(p):
            s = json.load(open(p))
            out["general"][arm] = {
                "ifeval_strict": round(100 * s["ifeval"]["prompt_strict"], 2),
                "ifeval_loose": round(100 * s["ifeval"]["prompt_loose"], 2),
                "gsm8k": round(100 * s["gsm8k"]["acc"], 2),
                "mmlu_500": round(100 * s["mmlu"]["acc"], 2),
                "bfcl": round(100 * s["bfcl"]["acc"], 2),
            }
    mp = os.path.join(gen_dir, "mmlu_full_e2_ep1", "summary.json")
    if os.path.isfile(mp):
        s = json.load(open(mp))
        out["mmlu_full"]["e2_ep1"] = {"n": s["mmlu"]["n"], "acc": round(100 * s["mmlu"]["acc"], 2)}
    for arm in ["base", "e2_ep1"]:
        tp = os.path.join(gen_dir, f"think32k_{arm}", "summary.json")
        if os.path.isfile(tp):
            s = json.load(open(tp))
            out["think32k"][arm] = {
                "ifeval_100": round(100 * s["ifeval"]["prompt_strict"], 1),
                "gsm8k_100": round(100 * s["gsm8k"]["acc"], 1),
            }

    ret_dir = os.path.join(G2B, "gate2b", "retrain")
    ck12_g2a = os.path.join(G2A, "fresh3_ck12_s0", "extra.jsonl")
    ck12_map = load_extra(ck12_g2a) if os.path.isfile(ck12_g2a) else None

    for arm in ["e2_ep1", "e2_s101", "e2_s202", "e2_s303"]:
        ep = os.path.join(ret_dir, f"retrain_{arm}", "extra.jsonl")
        if os.path.isfile(ep):
            m = load_extra(ep)
            rs = list(m.values())
            entry = {
                "n": len(rs),
                "kill": round(100 * st.mean(r["kill_rate"] for r in rs), 2),
                "valid": round(100 * st.mean(bool(r["passed"]) for r in rs), 1),
                "compile": round(100 * st.mean(bool(r["compiled"]) for r in rs), 1),
            }
            if ck12_map:
                tids = sorted(set(m) & set(ck12_map))
                entry["vs_ck12_s0"] = paired_boot(m, ck12_map, tids)
            out["retrains"][arm] = entry

    retrain_kills = [out["retrains"][a]["kill"] for a in ["e2_s101", "e2_s202", "e2_s303"] if a in out["retrains"]]
    if retrain_kills:
        out["retrain_summary"] = {
            "n_seeds": len(retrain_kills),
            "kills": retrain_kills,
            "mean": round(st.mean(retrain_kills), 2),
            "min": min(retrain_kills),
            "max": max(retrain_kills),
            "spread_pp": round(max(retrain_kills) - min(retrain_kills), 2),
        }

    print(json.dumps(out, indent=2))
    with open(os.path.join(G2B, "gate2b_result.json"), "w") as f:
        json.dump(out, f, indent=2)


if __name__ == "__main__":
    main()
