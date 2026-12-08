"""Stage E Gate 1 scorer (matches stageE/PREREG_stageE.md).

Compares live control ck12 vs e1_ep1, e1_ep2, e2_ep1 on the 191 fixed-grader contracts (seed 0),
plus 100-item GSM8K + 100-item IFEval thinking-off drift checks. Prints paired bootstrap CI and
Gate 1 verdict (>= +4.0 pp over live ck12 AND <= 2.0 pp drop on GSM8K-100 & IFEval-100).
"""
import argparse
import json
import os
import random
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def load_task(path):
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
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=os.path.join(HERE, "gate1"))
    args = ap.parse_args()
    d = args.dir
    arms = ["ck12", "e1_ep1", "e1_ep2", "e2_ep1"]
    present = [a for a in arms if os.path.isfile(os.path.join(d, f"task_{a}", "extra.jsonl"))]
    if "ck12" not in present or len(present) < 2:
        print(f"INCOMPLETE: found arms {present} in {d}", file=sys.stderr)
        sys.exit(2)

    runs = {a: load_task(os.path.join(d, f"task_{a}", "extra.jsonl")) for a in present}
    tids = sorted(set.intersection(*(set(r) for r in runs.values())))
    out = {"targets": len(tids), "arms": {}, "vs_ck12": {}, "gate1_pass": []}

    gen = {}
    for a in present:
        gp = os.path.join(d, f"gen_{a}", "summary.json")
        if os.path.isfile(gp):
            g = json.load(open(gp))
            gen[a] = {
                "ifeval_100": round(100 * g["ifeval"]["prompt_strict"], 1),
                "gsm8k_100": round(100 * g["gsm8k"]["acc"], 1),
            }

    for a in present:
        rs = [runs[a][t] for t in tids]
        out["arms"][a] = {
            "kill": round(100 * st.mean(r["kill_rate"] for r in rs), 2),
            "valid": round(100 * st.mean(bool(r["passed"]) for r in rs), 1),
            "compile": round(100 * st.mean(bool(r["compiled"]) for r in rs), 1),
            # first file passes on the original contract: grader stage "graded" ("pass" is the stage at which a
            # compiled file FAILS on the original; counting it was a bug fixed on 8 Dec)
            "first_pass": round(100 * st.mean(r.get("first_turn_stage") == "graded" for r in rs), 1),
            "general": gen.get(a),
        }

    for a in present:
        if a == "ck12":
            continue
        diff = paired_boot(runs[a], runs["ck12"], tids)
        out["vs_ck12"][a] = diff
        g_ok = True
        if a in gen and "ck12" in gen:
            g_ok = (
                (gen[a]["ifeval_100"] - gen["ck12"]["ifeval_100"]) >= -2.0
                and (gen[a]["gsm8k_100"] - gen["ck12"]["gsm8k_100"]) >= -2.0
            )
        if diff["pp"] >= 4.0 and g_ok:
            out["gate1_pass"].append(a)

    out["verdict"] = f"PASS ({', '.join(out['gate1_pass'])})" if out["gate1_pass"] else "STOP_KEEP_CK12"
    print(json.dumps(out, indent=2))
    with open(os.path.join(HERE, "gate1_result.json"), "w") as f:
        json.dump(out, f, indent=2)


if __name__ == "__main__":
    main()
