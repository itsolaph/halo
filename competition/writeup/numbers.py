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

    # ---- audits (post-hoc, not pre-registered) ----------------------------------------------------------
    # Each JSON in selfdistill/audit/ is written by the script of the same name from the stored rows (plus a
    # CPU-only regrade that records which mutants each passing suite kills). Copied here unchanged.
    AU = os.path.join(ROOT, "selfdistill", "audit")
    au = {k: json.load(open(os.path.join(AU, f"{k}.json")))
          for k in ("stageF_audit", "retrain_margin", "gaming_table", "funnel") if os.path.exists(os.path.join(AU, f"{k}.json"))}
    if au:
        N["audits"] = au
        print("\naudits (post-hoc, not pre-registered; scripts and outputs in selfdistill/audit/)")
        if "stageF_audit" in au and "gaming_table" in au:
            print("   kill-set regrade (same grader, mutant sample and fuzz seed; kill counts must match the stored rows):",
                  "stage F reproduced/passing", au["stageF_audit"]["regrade_reproduced"],
                  "| gate 2A passing suites, all asserted equal:", sum(v["passing_suites"] for v in au["gaming_table"]["arms"].values()))

        def cmp_line(name, c):
            return (f"      {name:<26} {c['pp']:+6.2f} pp  CI {c['ci95'][0]:+.2f}..{c['ci95'][1]:+.2f}  p={c['p']}"
                    + (f"  wins/losses/ties {c['wins']}/{c['losses']}/{c['ties']}" if "wins" in c else ""))
        if "stageF_audit" in au:
            a = au["stageF_audit"]
            d, z, h, m, e = a["denominators"], a["zero_kill"], a["harness_errors"], a["mutants"], a["equivalence_check"]
            print(f"   stage F contracts: {d['contracts']} = {d['third_party']} third-party + {d['others']} others;",
                  json.dumps(d["by_family"]), "| graded mutants", d["graded_mutants"], json.dumps(d["graded_mutants_by_family"]),
                  "| candidate mutants in the target files", d["candidate_mutants"], json.dumps(d["candidate_mutants_by_family"]))
            for f, o in d["others_detail"].items():
                print(f"      {f}: {o['n']} contracts, {o['graded_mutants']} graded mutants; {o['what']}")
            print(f"   stage F zero-kill contracts: {z['contracts']} ({z['third_party']} third-party)", json.dumps(z["by_family"]),
                  "| why:", json.dumps(z["why"]))
            print("      per arm, best episode of 3 seeds on those contracts:", json.dumps(z["per_arm_best_of_3_seeds"]))
            print("      contracts (of 84) where the arm never passes on the original:", json.dumps(z["contracts_where_arm_never_passes_of_84"]))
            print(f"   harness errors (HTTP 400, empty third turn): {h['episodes']}", json.dumps(h["by_arm"]), "by seed",
                  json.dumps(h["by_seed"]), f"| {h['on_zero_kill_contracts']} on zero-kill contracts | third-turn rescues:",
                  json.dumps({k: v["pct"] for k, v in h["third_turn_rescue_rate"].items()}), "| expected passes lost", h["expected_lost_passes"])
            print("   graded mutants:", json.dumps(m))
            print(f"   equivalence hand check, {e['sampled']} of {e['pool']} never-killed mutants ({e['pool_contracts']} contracts):",
                  json.dumps(e["verdicts"]), "| equivalent, Wilson 95%:", e["equivalent_wilson95"], "| equivalent or hard:",
                  e["equivalent_or_hard_wilson95"])
            print("      zero-kill contracts that did get a passing suite, every mutant read:", json.dumps(e["zero_kill_contracts_with_a_passing_suite"]))
            for part in ("all", "third_party"):
                k = a["killable_subset"][part]
                print(f"   killable subset ({part}: {k['contracts']} contracts, {k['killable_mutants']} mutants), kill %:", json.dumps(k["kill_pct"]))
                for name, c in k["comparisons"].items():
                    print(cmp_line(name, c))
            print("   killable mutants found by the arm in any seed:", json.dumps(a["killable_subset"]["found_in_any_seed"]))
        if "retrain_margin" in au:
            a = au["retrain_margin"]
            ck = a["checks"]
            print("   gate 2A row files checked:", len(ck), "| all on the 194 hashed contracts:",
                  all(c["contracts"] == 194 and c["same_194_as_hash_list"] for c in ck.values()),
                  "| decoding seeds:", json.dumps({k: c["seeds"] for k, c in ck.items()}))
            for key in ("four_adapters_vs_prompted_3seed", "four_adapters_vs_prompted_seed0"):
                g = a[key]
                print(f"   gate 2A, mean of 4 step-2 adapters vs {g['reference']} ({g['reference_kill']}): {g['mean_of_adapters_kill']},"
                      f" {g['margin_pp']:+.2f} pp, hierarchical CI {g['hier_ci95'][0]:+.2f}..{g['hier_ci95'][1]:+.2f}; lowest: {g['lowest']}")
                for name, p in g["per_adapter"].items():
                    c = next(v for kk, v in p.items() if kk != "kill")
                    print(cmp_line(f"{name} {p['kill']}", c))
            t = a["e2_ep1_seed0_two_runs"]
            print("   submitted adapter, seed 0, two serving runs:", t["gate2a"], t["retrain_check"], "|", cmp_line("rerun - gate 2A", t["rerun_minus_gate2a"]).strip())
        if "gaming_table" in au:
            a = au["gaming_table"]
            print("   gate 2A passing suites, median lines/tests/invariants/asserts/expectRevert | pass % | kill % of passing suites:")
            for arm, v in a["arms"].items():
                s = v["size_of_passing_suites"]
                print(f"      {arm:<9}", "/".join(str(s[k]["median"]) for k in ("lines", "tests", "invariants", "asserts", "expect_reverts")),
                      f"| {v['passes_original_pct']} | {v['kill_pct_of_passing_suites']} | mean lines {s['lines']['mean']}",
                      "| by size bin", a["size_bins_lines"]["labels"], [b["kill_pct"] for b in v["by_size_bin"]])
            print("   gate 2A kill % by Gambit operator, all episodes (mutants per operator", json.dumps(a["mutants_by_operator"]) + "):")
            for arm, v in a["arms"].items():
                print(f"      {arm:<9}", json.dumps(v["kill_pct_by_operator"]))
            print("   gate 2A kill % by Gambit operator, passing suites only:")
            for arm, v in a["arms"].items():
                print(f"      {arm:<9}", json.dumps(v["kill_pct_by_operator_passing_only"]))
            print("   gate 2A passing suites per arm:", json.dumps({k: v["passing_suites"] for k, v in a["arms"].items()}),
                  "| mean invariant_ functions per passing suite:",
                  json.dumps({k: v["size_of_passing_suites"]["invariants"]["mean"] for k, v in a["arms"].items()}))
            print("   pattern scan, hits in passing suites: gate 2A", json.dumps({k: v["scan_gate2a"]["hits_passing"] for k, v in a["arms"].items()}),
                  "stage F", json.dumps({k: v["hits_passing"] for k, v in a["scan_stageF"].items()}))
            print("      hits in all final suites: gate 2A", json.dumps({k: v["scan_gate2a"]["hits"] for k, v in a["arms"].items()}),
                  "stage F", json.dumps({k: v["hits"] for k, v in a["scan_stageF"].items()}))
        if "funnel" in au:
            a = au["funnel"]
            for part in ("gate2a", "stageF_all84", "stageF_third_party75"):
                print(f"   funnel {part}, % of episodes: compiles -> passes on the original -> kills >= 1 | kill % | kill % of passing suites")
                for arm, f in a[part].items():
                    print(f"      {arm:<9} {f['compiled_pct']} -> {f['passes_original_pct']} -> {f['kills_ge1_pct']} | {f['kill_pct']}"
                          f" | {f['kill_pct_when_passing']}  final stages {json.dumps(f['final_stage_counts'])}")

    def diff_line(name, c):
        return (f"      {name:<34} {c['pp']:+6.2f} pp  CI {c['ci95'][0]:+.2f}..{c['ci95'][1]:+.2f}  p={c['p']}"
                + (f"  wins/losses/ties {c['wins']}/{c['losses']}/{c['ties']}" if "wins" in c else ""))

    # ---- prompted arms on the judges' default split (follow-up, not pre-registered) ------------------------------
    # selfdistill/stageC/defaultsplit_prompt/summary.json is written by score_defaultsplit_prompt.py from the stored
    # rows of four clean-room arms (unseen_families, 111 contracts x decoding seeds 0-2). Copied here unchanged.
    DP = os.path.join(ROOT, "selfdistill", "stageC", "defaultsplit_prompt", "summary.json")
    if os.path.exists(DP):
        d = json.load(open(DP))
        N["defaultsplit_prompt"] = d
        print(f"\nprompted arms on the default split (unseen_families, {d['n_contracts']} contracts x seeds {d['seeds']};"
              " follow-up, not pre-registered; selfdistill/stageC/defaultsplit_prompt/)")
        for arm, x in d["arms"].items():
            print(f"   {arm:<7} kill {x['kill']['mean']:6.2f} per seed {x['kill']['per_seed']}  passing suite {x['valid']['mean']}"
                  f"  compiles {x['compile']['mean']}  first turn valid {x['first_turn_valid']['mean']}")
        for k, c in d["paired"].items():
            v = c["valid_diff"]
            print(f"   {k:<14} kill {c['diff_pp']:+6.2f} pp  CI {c['ci95'][0]:+.2f}..{c['ci95'][1]:+.2f}"
                  f"  contracts better/worse {c['contracts_better']}/{c['contracts_worse']}"
                  f" | passing suite {v['diff_pp']:+.2f} pp  CI {v['ci95'][0]:+.2f}..{v['ci95'][1]:+.2f}")

    # ---- frontier API baseline (post-hoc, not pre-registered) ------------------------------------------------------
    # selfdistill/frontier/frontier_result.json is written by score_frontier.py from the frontier model's rows (one
    # decoding seed) and our arms' stored rows (mean of seeds 0-2, and seed 0 alone). Copied here unchanged.
    FR = os.path.join(ROOT, "selfdistill", "frontier", "frontier_result.json")
    if os.path.exists(FR):
        fr = json.load(open(FR))
        N["frontier"] = fr
        print("\nfrontier API baseline (post-hoc, not pre-registered; selfdistill/frontier/):", fr["note"])
        for set_name, s in fr["sets"].items():
            for m, x in s["models"].items():
                u = x["usage"] or {}
                print(f"   {set_name} {m}: scored {x['scored']}/{s['targets']}, ${u.get('cost_usd')} (${u.get('cost_per_episode_usd')}"
                      f" per episode), reasoning tokens {u.get('reasoning_tokens')}, settings {json.dumps(x['settings'])}"
                      + (f", by endpoint {json.dumps(u['by_api'])}" if u.get("by_api") else ""))
            for sub, r in s["subsets"].items():
                print(f"   {set_name} / {sub} (n={r['n']}): ours", json.dumps({a: x["kill"] for a, x in r["arms"].items()}))
                for m, x in r["models"].items():
                    print(f"      {m} kill {x['kill']} CI {x['kill_ci95']}, passing suite {x['valid']}, compiles {x['compile']},"
                          f" first file passes {x['first_file_passes']}")
                    for arm, c in x["vs_arm_3seed_mean"].items():
                        print(diff_line(f"minus {arm} (3-seed mean)", c))
                    print(diff_line("minus e2_ep1 (seed 0)", x["vs_arm_seed0"]["e2_ep1"]))
            for k, x in s["pilot"].items():
                mr = x.get("main_run_same_contracts") or {}
                print(f"   {set_name} pilot {k}: n={x['n']} kill {x['kill']} (main run, same contracts: {mr.get('main_kill')};"
                      f" ours same contracts {json.dumps(x['arms_same_contracts'])}), ${x['usage']['cost_usd']}")

    json.dump(N, open(os.path.join(ROOT, "writeup", "numbers.json"), "w"), indent=1)
    print("\nwrote writeup/numbers.json")


if __name__ == "__main__":
    main()
