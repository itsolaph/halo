"""Stage D1 analysis, exactly as PREREG_stageD.md says: kill rate per arm and seed; ck12 minus base and ck12 minus
prompted base, paired per target (mean over seeds 0-2), bootstrap over targets (10,000), 95% CI, two-sided
sign-flip permutation p. Also per family, first-file pass share and mean turns. Reads only."""
import json
import os
import random
import statistics as st

_HERE = os.path.dirname(os.path.abspath(__file__))
D = next((os.path.join(_HERE, c) for c in ("stageD_d1", "d1") if os.path.isdir(os.path.join(_HERE, c))), os.path.join(_HERE, "d1"))
ARMS = ["base", "ck12", "prompted"]


def load(arm, s):
    return {r["target_id"]: r for r in map(json.loads, open(os.path.join(D, f"fresh3_{arm}_s{s}", "extra.jsonl")))}


def main():
    runs = {a: [load(a, s) for s in range(3)] for a in ARMS}
    tids = sorted(set.intersection(*[set(r) for a in ARMS for r in runs[a]]))
    out = {"targets": len(tids), "per_seed": {}, "mean": {}, "first_file_passes": {}, "mean_turns": {}}
    per_t = {}
    for a in ARMS:
        out["per_seed"][a] = [round(100 * st.mean(r[t]["kill_rate"] for t in tids), 1) for r in runs[a]]
        per_t[a] = {t: st.mean(r[t]["kill_rate"] for r in runs[a]) for t in tids}
        out["mean"][a] = round(100 * st.mean(per_t[a].values()), 1)
        rows = [r[t] for r in runs[a] for t in tids]
        out["first_file_passes"][a] = round(100 * sum(x.get("first_turn_stage") == "pass" for x in rows) / len(rows), 1)
        out["mean_turns"][a] = round(st.mean(x["turns"] for x in rows), 2)
    rng = random.Random(0)
    for other in ["base", "prompted"]:
        d = [per_t["ck12"][t] - per_t[other][t] for t in tids]
        m = st.mean(d)
        boots = sorted(st.mean(rng.choices(d, k=len(d))) for _ in range(10000))
        perm = sum(abs(st.mean(x * rng.choice((1, -1)) for x in d)) >= abs(m) - 1e-12 for _ in range(10000))
        out[f"ck12_minus_{other}"] = {"pp": round(100 * m, 2), "ci95": [round(100 * boots[249], 2), round(100 * boots[9749], 2)],
                                      "p": round((perm + 1) / 10001, 4)}
    fam = {}
    for t in tids:
        f = t.split("_9")[0].replace("gen_", "")
        fam.setdefault(f, []).append(t)
    out["per_family"] = {f: {"n": len(ts), **{a: round(100 * st.mean(per_t[a][t] for t in ts), 1) for a in ARMS}} for f, ts in fam.items()}
    print(json.dumps(out, indent=1))
    json.dump(out, open(os.path.join(os.path.dirname(D), "d1_result.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
