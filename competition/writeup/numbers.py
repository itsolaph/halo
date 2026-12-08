"""Every number in the writeup, recomputed from the raw eval rows. Reads only, no network.

  python3 writeup/numbers.py            # prints the tables, writes writeup/numbers.json

Unit of analysis is the target (one contract). Where a target has several decoding seeds, its
score is the mean over seeds. Intervals: percentile bootstrap over targets (10,000 resamples).
Tests: two-sided paired sign-flip permutation (20,000 resamples).

Step 2 (Stage E, SMPO on top of ck12) is the exception: its numbers are read as-is from the stage
scorers' result files in selfdistill/stageE/ and land under the "stageE" key. Step 2 on real contracts
(Stage F) works the same way from selfdistill/stageF/ and lands under "stageF"; only its first-file
pass rate is counted from the rows.
"""
import collections
import glob
import json
import os
import random

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OLD = os.path.join(ROOT, "nothink_eval")
SD = os.path.join(ROOT, "selfdistill", "eval")
F1 = os.path.join(ROOT, "selfdistill", "fresh_eval")
R2 = os.path.join(ROOT, "selfdistill", "round2", "eval")
FAMS = ["escrow_fsm", "fixed_point", "interval_map", "tally_vote"]


def load(path):
    return [json.loads(l) for l in open(path)] if os.path.exists(path) else []


def mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else float("nan")


def by_target(rows):
    """target_id -> list of episode rows (one per decoding seed)."""
    d = collections.defaultdict(list)
    for r in rows:
        d[r["target_id"]].append(r)
    return dict(d)


def tmean(T, f):
    """mean over targets of the per-target mean of f(row)."""
    return mean(mean(f(r) for r in rs) for rs in T.values())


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


def kill(r):
    return float(r["kill_rate"])


def funnel(T):
    rows = [r for rs in T.values() for r in rs]
    valid = [r for r in rows if r["passed"]]
    return {
        "targets": len(T),
        "episodes": len(rows),
        "kill": tmean(T, kill),
        "valid": tmean(T, lambda r: bool(r["passed"])),
        "compile": tmean(T, lambda r: bool(r["compiled"])),
        "first_turn_valid": tmean(T, lambda r: r["first_turn_stage"] == "graded"),
        "first_turn_compile_fail": mean(r["first_turn_stage"] == "compile" for r in rows),
        "kill_if_valid": mean(kill(r) for r in valid),
        "mutants_killed_per_episode": mean(r["killed"] for r in rows),
        "mean_turns": mean(r["turns"] for r in rows),
        "all_three_turns": mean(r["turns"] == 3 for r in rows),
        "mean_secs": mean(r["secs"] for r in rows),
        "outcome": {
            "valid": sum(bool(r["passed"]) for r in rows),
            "compiles_fails_on_original": sum(bool(r["compiled"]) and not r["passed"] for r in rows),
            "never_compiles": sum(not r["compiled"] for r in rows),
        },
    }


def paired(A, B, f=kill, keys=None):
    keys = sorted(set(A) & set(B)) if keys is None else keys
    d = [mean(f(r) for r in A[k]) - mean(f(r) for r in B[k]) for k in keys]
    lo, hi = boot(d)
    return {"n": len(d), "diff_pp": 100 * mean(d), "ci_lo_pp": 100 * lo, "ci_hi_pp": 100 * hi, "p": perm_p(d),
            "wins": sum(x > 1e-9 for x in d), "losses": sum(x < -1e-9 for x in d),
            "ties": sum(abs(x) <= 1e-9 for x in d)}


def fam(tid):
    return next(f for f in FAMS if f in tid)


def per_family(models):
    out = {}
    for f in FAMS:
        out[f] = {"n": sum(fam(k) == f for k in next(iter(models.values())))}
        for m, T in models.items():
            out[f][m] = tmean({k: v for k, v in T.items() if fam(k) == f}, kill)
    return out


def show_funnel(name, models):
    print(f"\n{name}\n{'model':8} targets  kill   valid  compile first_ok kill|valid killed/24 turns")
    for m, T in models.items():
        x = funnel(T)
        print(f"{m:8} {x['targets']:4}   {x['kill']:.3f}  {x['valid']:.3f}  {x['compile']:.3f}   "
              f"{x['first_turn_valid']:.3f}    {x['kill_if_valid']:.3f}     {x['mutants_killed_per_episode']:.2f}    {x['mean_turns']:.2f}")


def show_pair(label, x):
    print(f"{label:38} n={x['n']:3} {x['diff_pp']:+6.2f} pp (CI {x['ci_lo_pp']:+6.2f} .. {x['ci_hi_pp']:+6.2f}) "
          f"p={x['p']:.4f} W/L/T {x['wins']}/{x['losses']}/{x['ties']}")
    return x


def main():
    N = {}

    # ---- selection set: 111 unseen-family targets x 3 decoding seeds --------------------------------
    old = {}
    for m, d, pre in (("base", OLD, "base"), ("teacher_sft", OLD, "sft"), ("grpo", OLD, "tuned"),
                      ("ck12", SD, "ck12"), ("ck24", SD, "ck24"), ("ck36", SD, "ck36")):
        rows = []
        for s in range(3):
            rows += load(os.path.join(d, f"{pre}_s{s}", "unseen_families.jsonl"))
        old[m] = by_target(rows)
    show_funnel("selection set (111 targets x 3 decoding seeds)", old)
    N["old"] = {m: funnel(T) for m, T in old.items()}
    N["old_pairs"] = {
        "grpo_base": show_pair("old: GRPO - base", paired(old["grpo"], old["base"])),
        "teacher_base": show_pair("old: teacher SFT - base", paired(old["teacher_sft"], old["base"])),
        "ck12_base": show_pair("old: ck12 - base (selection set)", paired(old["ck12"], old["base"])),
        "ck12_grpo": show_pair("old: ck12 - GRPO (selection set)", paired(old["ck12"], old["grpo"])),
        "ck24_ck12": show_pair("old: ck24 - ck12", paired(old["ck24"], old["ck12"])),
        "ck36_ck12": show_pair("old: ck36 - ck12", paired(old["ck36"], old["ck12"])),
    }
    gen = {}
    for m, d, pre in (("base", OLD, "base"), ("grpo", OLD, "tuned"), ("teacher_sft", OLD, "sft"), ("ck12", SD, "ck12")):
        s = json.load(open(os.path.join(d, f"{pre}_s0", "summary.json"))).get("general")
        if s:
            gen[m] = s
    sel = json.load(open(os.path.join(R2, "selection.json"))) if os.path.exists(os.path.join(R2, "selection.json")) else {}
    r2g = [json.load(open(p)).get("general") for p in glob.glob(os.path.join(R2, "fresh*_r2_*", "summary.json"))]
    r2g = [g for g in r2g if g]
    if r2g:
        gen["r2"] = r2g[0]
    N["general"] = gen
    print("\ngeneral check (100 GSM8K + 100 MMLU items):", json.dumps(gen))

    # ---- fresh sets ----------------------------------------------------------------------------------
    def chunks(d, pre, tag):
        # keys carry the set and chunk so that sorted order is the one selfdistill/round2/score_round2.py
        # (the pre-registered scorer) resamples in; the two scripts then print identical intervals
        out = {}
        for c in ("a", "b"):
            for r in load(os.path.join(d, f"{pre}_{c}", "extra.jsonl")):
                out.setdefault(f"{tag}{c}/{r['target_id']}" if tag == "1/" else f"{tag}{r['target_id']}", []).append(r)
        return out

    f1 = {"base": chunks(F1, "base", "1/"), "grpo": chunks(F1, "tuned", "1/"), "ck12": chunks(F1, "ck12", "1/"),
          "r2": chunks(R2, "fresh1_r2", "1/")}
    f2 = {"base": chunks(R2, "fresh2_base", "2/"), "ck12": chunks(R2, "fresh2_ck12", "2/"), "r2": chunks(R2, "fresh2_r2", "2/")}
    show_funnel("fresh1 (generator seeds 9000-9049, 190 targets, one decoding seed)", f1)
    show_funnel("fresh2 (generator seeds 9050-9099, 190 targets, one decoding seed)", f2)
    pool = {m: {**f1[m], **f2[m]} for m in ("base", "ck12", "r2")}
    show_funnel("fresh1 + fresh2 (380 targets)", pool)
    N["fresh1"] = {m: funnel(T) for m, T in f1.items()}
    N["fresh2"] = {m: funnel(T) for m, T in f2.items()}
    N["fresh"] = {m: funnel(T) for m, T in pool.items()}
    print()
    N["fresh_pairs"] = {
        "f1_ck12_base": show_pair("fresh1: ck12 - base", paired(f1["ck12"], f1["base"])),
        "f1_grpo_base": show_pair("fresh1: GRPO - base", paired(f1["grpo"], f1["base"])),
        "f1_ck12_grpo": show_pair("fresh1: ck12 - GRPO", paired(f1["ck12"], f1["grpo"])),
        "f2_ck12_base": show_pair("fresh2: ck12 - base", paired(f2["ck12"], f2["base"])),
        "ck12_base": show_pair("380: ck12 - base, kill", paired(pool["ck12"], pool["base"])),
        "ck12_base_valid": show_pair("380: ck12 - base, valid suite", paired(pool["ck12"], pool["base"], lambda r: float(bool(r["passed"])))),
        "ck12_base_compile": show_pair("380: ck12 - base, compiles", paired(pool["ck12"], pool["base"], lambda r: float(bool(r["compiled"])))),
        "r2_ck12": show_pair("380: round 2 - ck12", paired(pool["r2"], pool["ck12"])),
        "r2_base": show_pair("380: round 2 - base", paired(pool["r2"], pool["base"])),
    }
    N["fresh_family"] = per_family(pool)
    N["fresh_family_pairs"] = {}
    print("\nper family, 380 fresh targets (kill rate)")
    for f in FAMS:
        keys = [k for k in pool["base"] if fam(k) == f]
        x = paired(pool["ck12"], pool["base"], keys=keys)
        N["fresh_family_pairs"][f] = x
        row = N["fresh_family"][f]
        print(f"  {f:13} n={row['n']:3} base {row['base']:.3f} ck12 {row['ck12']:.3f} r2 {row['r2']:.3f} | ck12-base "
              f"{x['diff_pp']:+.1f} pp (CI {x['ci_lo_pp']:+.1f} .. {x['ci_hi_pp']:+.1f}) p={x['p']:.3f}")

    # ---- where the gain comes from -------------------------------------------------------------------
    b, c = N["fresh"]["base"], N["fresh"]["ck12"]
    validity = (c["valid"] - b["valid"]) * b["kill_if_valid"]
    quality = b["valid"] * (c["kill_if_valid"] - b["kill_if_valid"])
    inter = (c["valid"] - b["valid"]) * (c["kill_if_valid"] - b["kill_if_valid"])
    both = [k for k in pool["base"] if pool["base"][k][0]["passed"] and pool["ck12"][k][0]["passed"]]
    dboth = [kill(pool["ck12"][k][0]) - kill(pool["base"][k][0]) for k in both]
    trans = collections.Counter((bool(pool["base"][k][0]["passed"]), bool(pool["ck12"][k][0]["passed"])) for k in pool["base"])
    N["decomposition"] = {
        "total_pp": 100 * (c["kill"] - b["kill"]), "validity_pp": 100 * validity, "kill_if_valid_pp": 100 * quality,
        "interaction_pp": 100 * inter, "both_valid_targets": len(both), "both_valid_diff_pp": 100 * mean(dboth),
        "invalid_to_valid": trans[(False, True)], "valid_to_invalid": trans[(True, False)],
        "valid_both": trans[(True, True)], "invalid_both": trans[(False, False)],
    }
    print("\ndecomposition of the ck12 - base gain on 380 targets:", json.dumps({k: round(v, 2) for k, v in N["decomposition"].items()}))
    if sel:
        N["round2_selection"] = sel
        print("round-2 selection:", sel)

    # ---- grader layout artefact (see writeup/layout_check.py) ----------------------------------------
    lc_path = os.path.join(ROOT, "writeup", "layout_check.json")
    if os.path.exists(lc_path):
        lc = json.load(open(lc_path))
        hit = [r for r in lc if r["status"] == "ok" and r["a_pass"] and not r["b_pass"]]

        def adjusted(mode):
            P = {m: dict(T) for m, T in pool.items()}
            for r in hit:
                pre = "1/" if r["set"] == "fresh1" else "2/"
                key = next(k for k in P[r["model"]] if k.startswith(pre) and k.endswith("/" + r["target_id"]))
                row = dict(P[r["model"]][key][0])
                if mode == "null_mutant":      # count only kills by tests that pass on an unmutated copy
                    row["kill_rate"] = r["killed_by_tests_that_pass_on_null"] / r["n_mutants"]
                    row["killed"] = r["killed_by_tests_that_pass_on_null"]
                else:                          # what a grader with dynamic test linking off would record
                    row.update(passed=False, kill_rate=0.0, killed=0)
                P[r["model"]][key] = [row]
            return P

        print(f"\ngrader layout check: {len(lc)} compiled episodes regraded, {len(hit)} pass on src/ but fail on an unmutated "
              f"copy under mut/ ({collections.Counter(r['model'] for r in hit).most_common()})")
        fx_path = os.path.join(ROOT, "writeup", "layout_check_fixed.json")
        if os.path.exists(fx_path):   # the same answers on the fixed grader: only the affected suites may change
            key = lambda r: (r["model"], r["set"], r["target_id"])
            fx = {key(r): r for r in json.load(open(fx_path))}
            flipped = {key(r) for r in lc if r["a_pass"] != fx[key(r)]["a_pass"]}
            assert flipped == {key(r) for r in hit}, "fixed grader changed more than the affected suites"
            assert all(r["a_pass"] == r["b_pass"] for r in fx.values()), "layouts still disagree on the fixed grader"
            print(f"   fixed grader: {len(fx)} episodes regraded, {len(flipped)} change from pass to fail, layouts agree on all")
        N["layout_check"] = {"episodes_regraded": len(lc), "affected": [
            {k: r[k] for k in ("model", "set", "target_id", "rec_kill", "n_mutants", "killed_by_tests_that_pass_on_null", "b_fail")} for r in hit]}
        for mode, label in (("null_mutant", "kills by tests that pass on a null mutant"), ("linking_off", "affected suites scored 0")):
            P = adjusted(mode)
            N["layout_check"][mode] = {
                "kill": {m: tmean(T, kill) for m, T in P.items()},
                "ck12_base": show_pair(f"380: ck12 - base, {label}"[:38], paired(P["ck12"], P["base"])),
                "r2_ck12": show_pair(f"380: round 2 - ck12, {mode}"[:38], paired(P["r2"], P["ck12"])),
            }
            print("   kill rate:", {m: round(v, 4) for m, v in N["layout_check"][mode]["kill"].items()}, f"({label})")

    # ---- step 2: SMPO on top of ck12 (Stage E) --------------------------------------------------------
    # These come from the stage scorers (score_stageE.py, score_gate2a.py, score_gate2b.py), which ran the
    # pre-registered analysis on the stage's own rows. Copied here unchanged; nothing is recomputed.
    SE = os.path.join(ROOT, "selfdistill", "stageE")
    se = {k: json.load(open(os.path.join(SE, f"{k}_result.json")))
          for k in ("gate1", "gate2a", "gate2b") if os.path.exists(os.path.join(SE, f"{k}_result.json"))}
    if se:
        N["stageE"] = se
        if "gate1" in se:
            g = se["gate1"]
            print(f"\nstage E gate 1 ({g['targets']} selection targets, seed 0): "
                  + ", ".join(f"{m} {a['kill']}" for m, a in g["arms"].items()) + f" -> {g['verdict']}")
        if "gate2a" in se:
            g = se["gate2a"]
            print(f"stage E gate 2A ({g['targets']} fresh targets x 3 seeds): "
                  + ", ".join(f"{m} {v}" for m, v in g["mean"].items()))
            for k, c in g["comparisons"].items():
                print(f"   {k:<24} {c['pp']:+6.2f} pp  CI {c['ci95'][0]:+.2f}..{c['ci95'][1]:+.2f}  p={c['p']}")
        if "gate2b" in se:
            g = se["gate2b"]
            print("stage E gate 2B general check (thinking off):", json.dumps(g["general"]))
            print("   retrains, kill on the gate 2A targets (seed 0):",
                  {m: r["kill"] for m, r in g["retrains"].items()}, "spread", g["retrain_summary"]["spread_pp"], "pp")

    # ---- step 2 on real contracts (Stage F) ----------------------------------------------------------------
    # The pre-registered analysis is score_stageF.py's result file, copied here unchanged. Only the first-file
    # pass rate is counted from the rows: the scorer's "first_pass" counts the grader's "pass" stage, which is
    # where a compiled first file fails on the original contract.
    SF = os.path.join(ROOT, "selfdistill", "stageF")
    if os.path.exists(os.path.join(SF, "stageF_result.json")):
        g = json.load(open(os.path.join(SF, "stageF_result.json")))
        sf_fam = {os.path.basename(p)[:-5]: json.load(open(p))["family"] for p in glob.glob(os.path.join(SF, "targets_all", "*.json"))}
        first = {}
        reach = {}
        for arm in g["all_targets"]["arms"]:
            rows = [r for s in (0, 1, 2) for r in map(json.loads, open(os.path.join(
                SF, "out", "stageF_transfer", f"transfer_{arm}_s{s}", "extra.jsonl"))) if r]
            third = [r for r in rows if sf_fam[r["target_id"]] in ("openzeppelin", "solady", "solmate")]
            first[arm] = {"all": round(100 * sum(r["first_turn_stage"] == "graded" for r in rows) / len(rows), 1),
                          "third_party": round(100 * sum(r["first_turn_stage"] == "graded" for r in third) / len(third), 1),
                          "episodes": [len(rows), len(third)]}
            # contracts where this arm kills at least one mutant in at least one seed
            reach[arm] = {"all": sorted({r["target_id"] for r in rows if r["kill_rate"] > 0}),
                          "third_party": sorted({r["target_id"] for r in third if r["kill_rate"] > 0})}
        n_third = g["real_third_party_all"]["n"]
        reach_n = {"contracts_with_a_kill": {a: {k: len(v) for k, v in d.items()} for a, d in reach.items()},
                   "no_arm_kills_anything": {
                       "all": g["total_targets"] - len(set().union(*(d["all"] for d in reach.values()))),
                       "third_party": n_third - len(set().union(*(d["third_party"] for d in reach.values())))}}
        N["stageF"] = {"result": g, "first_file_passes": first, "reach": reach_n}
        print(f"\nstage F ({g['total_targets']} real contracts x 3 seeds, pre-registered; kill %, mean of 3 seeds)")
        for name, sub in [(f"{g['real_third_party_all']['n']} third-party", g["real_third_party_all"]),
                          (f"all {g['all_targets']['n']}", g["all_targets"])] + \
                         [(f"{k} ({v['n']})", v) for k, v in g["by_family"].items()] + \
                         [(f"third-party {k} ({v['n']})", v) for k, v in g["by_kind_third_party"].items()]:
            print(f"   {name}: " + ", ".join(f"{m} {a['kill']}" for m, a in sub["arms"].items()))
            for k, c in sub["comparisons"].items():
                print(f"      {k:<22} {c['pp']:+6.2f} pp  CI {c['ci95'][0]:+.2f}..{c['ci95'][1]:+.2f}  p={c['p']}  "
                      f"wins/losses/ties {c['wins']}/{c['losses']}/{c['ties']}")
        for name, sub in (("75 third-party", g["real_third_party_all"]), ("all 84", g["all_targets"])):
            print(f"   {name}, passing suite / compiles, % of episodes:",
                  ", ".join(f"{m} {a['valid']}/{a['compile']}" for m, a in sub["arms"].items()),
                  "| per seed kill:", json.dumps({m: a["per_seed"] for m, a in sub["arms"].items()}))
        print("   first file passes, % of episodes (first_turn_stage == graded):", json.dumps(first))
        print("   contracts with at least one kill in any seed, and contracts no arm kills anything on:", json.dumps(reach_n))

    json.dump(N, open(os.path.join(ROOT, "writeup", "numbers.json"), "w"), indent=1)
    print("\nwrote writeup/numbers.json")


if __name__ == "__main__":
    main()
