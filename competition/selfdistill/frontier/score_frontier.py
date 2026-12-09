"""Score frontier API models against our arms on the Gate 2A and Stage F contracts (same InvariantGym harness).

Inputs (paths relative to this folder):
  gate2a/<model>/extra.jsonl   one frontier model, decoding seed 0, the 194 Gate 2A contracts (generator seeds 9200:9250)
  stageF/<model>/extra.jsonl   one frontier model, decoding seed 0, the 84 Stage F targets
  <set>/<model>/usage.jsonl    every API call of the run: tokens, reasoning tokens, finish reason, gateway cost
  ../stageE/gate2a/fresh3_<arm>_s<seed>/extra.jsonl                 our arms, decoding seeds 0/1/2
  ../stageF/out/stageF_transfer/transfer_<arm>_s<seed>/extra.jsonl  our arms, decoding seeds 0/1/2
  ../stageF/targets_all/<target>.json                               family of each Stage F target

Statistics as in ../stageE/score_gate2a.py and ../stageF/score_stageF.py: kill rate per episode (0 when the suite
does not pass on the original contract), paired bootstrap over contracts (10,000 resamples, seed 0, 95% CI) and a
two-sided sign-flip permutation p. Each frontier model ran ONE decoding seed, so it is compared twice with each arm:
with the arm's 3-seed mean per contract (the published numbers) and with the arm's seed-0 run alone.
"first_file_passes" = the first file passes on the original contract (grader stage "graded"), the fixed definition of
score_gate2a.py; score_stageF.py's "first_pass" field counts the stage "pass" instead and is not comparable.

    python3 score_frontier.py        # writes frontier_result.json next to this file and prints the tables
"""
import argparse
import collections
import json
import os
import random
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ARMS = ["base", "prompted", "ck12", "e2_ep1"]
SEEDS = (0, 1, 2)
THIRD_PARTY = ("openzeppelin", "solmate", "solady")


def read_rows(p):
    return {r["target_id"]: r for r in map(json.loads, open(p))}


def arm_rows(set_name, arm, s):
    if set_name == "gate2a":
        p = os.path.join(HERE, "..", "stageE", "gate2a", f"fresh3_{arm}_s{s}", "extra.jsonl")
    else:
        p = os.path.join(HERE, "..", "stageF", "out", "stageF_transfer", f"transfer_{arm}_s{s}", "extra.jsonl")
    return read_rows(p)


def boot_ci(vals):
    rng = random.Random(0)
    boots = sorted(st.mean(rng.choices(vals, k=len(vals))) for _ in range(10000))
    return [round(100 * boots[249], 2), round(100 * boots[9749], 2)]


def paired(a_map, b_map, tids):
    """score_gate2a.paired_test plus wins/losses/ties (score_stageF.paired_boot_multi)."""
    rng = random.Random(0)
    d = [a_map[t] - b_map[t] for t in tids]
    m = st.mean(d)
    boots = sorted(st.mean(rng.choices(d, k=len(d))) for _ in range(10000))
    perm = sum(abs(st.mean(x * rng.choice((1, -1)) for x in d)) >= abs(m) - 1e-12 for _ in range(10000))
    wins, losses = sum(x > 1e-9 for x in d), sum(x < -1e-9 for x in d)
    return {"n": len(d), "pp": round(100 * m, 2), "ci95": [round(100 * boots[249], 2), round(100 * boots[9749], 2)],
            "p": round((perm + 1) / 10001, 4), "wins": wins, "losses": losses, "ties": len(d) - wins - losses}


def describe(rows):
    n = len(rows)
    return {"valid": round(100 * sum(bool(r["passed"]) for r in rows) / n, 1),
            "compile": round(100 * sum(bool(r["compiled"]) for r in rows) / n, 1),
            "first_file_passes": round(100 * sum(r.get("first_turn_stage") == "graded" for r in rows) / n, 1),
            "no_code_turns": sum(s == "no_code" for r in rows for s in r["stages"]),
            "mean_turns": round(st.mean(r["turns"] for r in rows), 2)}


def usage(set_dir):
    p = os.path.join(set_dir, "usage.jsonl")
    if not os.path.isfile(p):
        return None
    eps = [json.loads(line) for line in open(p)]
    calls = [c for e in eps for c in e["calls"]]
    tot = collections.Counter()
    for c in calls:
        for k in ("prompt_tokens", "completion_tokens", "reasoning_tokens", "cached_tokens"):
            tot[k] += c.get(k, 0) or 0
    ok = [e for e in eps if e["status"] == "ok"]
    out = {"episodes_logged": len(eps), "episodes_infra_failed": len(eps) - len(ok), "calls": len(calls), **tot,
           "cost_usd": round(sum(e["cost"] for e in eps), 4),
           "cost_per_episode_usd": round(sum(e["cost"] for e in ok) / len(ok), 4) if ok else None,
           "finish": dict(collections.Counter(str(c.get("finish")) for c in calls)),
           "rejected_requests": sum(1 for c in calls if c.get("rejected")),
           "turns_without_code": sum(1 for c in calls if not c.get("has_code")),
           "served_models": dict(collections.Counter(str(c.get("served_model")) for c in calls))}
    if any("api" in c for c in calls):
        # which endpoint served each call (run_frontier.py --fallback-base-url); calls logged before the runner
        # recorded it had only the primary endpoint, the Nous API
        api = lambda x: x.get("api") or "nous"  # noqa: E731
        out["by_api"] = {k: {"episodes": sum(1 for e in eps if api(e) == k),
                             "calls": sum(1 for c in calls if api(c) == k),
                             "cost_usd": round(sum(c.get("cost") or 0 for c in calls if api(c) == k), 4)}
                         for k in sorted({api(e) for e in eps} | {api(c) for c in calls})}
        ups = collections.Counter(str(c.get("upstream_provider")) for c in calls if c.get("upstream_provider"))
        if ups:
            out["upstream_providers"] = dict(ups)
    return out


def score_subset(models, arms, tids):
    """models: {name: {tid: row}}; arms: {arm: [seed0 rows, seed1 rows, seed2 rows]}; tids: contracts to use."""
    out = {"n": len(tids), "arms": {}, "models": {}}
    arm_mean = {a: {t: st.mean(sd[t]["kill_rate"] for sd in seeds) for t in tids} for a, seeds in arms.items()}
    arm_s0 = {a: {t: seeds[0][t]["kill_rate"] for t in tids} for a, seeds in arms.items()}
    for a, seeds in arms.items():
        out["arms"][a] = {"kill": round(100 * st.mean(arm_mean[a].values()), 2),
                          "kill_ci95": boot_ci(list(arm_mean[a].values())),
                          "per_seed": [round(100 * st.mean(sd[t]["kill_rate"] for t in tids), 2) for sd in seeds],
                          **describe([sd[t] for sd in seeds for t in tids])}
    for m, rows in models.items():
        km = {t: rows[t]["kill_rate"] for t in tids}
        res = {"kill": round(100 * st.mean(km.values()), 2), "kill_ci95": boot_ci(list(km.values())),
               **describe([rows[t] for t in tids]), "vs_arm_3seed_mean": {}, "vs_arm_seed0": {}}
        for a in arms:
            res["vs_arm_3seed_mean"][a] = paired(km, arm_mean[a], tids)
            res["vs_arm_seed0"][a] = paired(km, arm_s0[a], tids)
        out["models"][m] = res
    return out


def stagef_meta(tids):
    meta = {}
    for t in tids:
        p = os.path.join(HERE, "..", "stageF", "targets_all", f"{t}.json")
        meta[t] = json.load(open(p)).get("family", "?") if os.path.isfile(p) else "?"
    return meta


def pilot(set_name, arms, main_models):
    """pilot/<set>/<model>__<mode>/: short runs in another reasoning mode; scored only against the main run of the
    same model on the contracts both cover (descriptive, small n) and for token use."""
    pdir = os.path.join(HERE, "pilot", set_name)
    out = {}
    if not os.path.isdir(pdir):
        return out
    for d in sorted(os.listdir(pdir)):
        f = os.path.join(pdir, d, "extra.jsonl")
        if not os.path.isfile(f):
            continue
        rows = read_rows(f)
        summ = json.load(open(os.path.join(pdir, d, "summary.json")))
        tids = sorted(rows)
        res = {"api_model": summ["model"], "settings": summ["settings"], "n": len(tids),
               "kill": round(100 * st.mean(rows[t]["kill_rate"] for t in tids), 2), **describe([rows[t] for t in tids]),
               "arms_same_contracts": {a: round(100 * st.mean(st.mean(sd[t]["kill_rate"] for sd in seeds) for t in tids), 2)
                                       for a, seeds in arms.items()},
               "usage": usage(os.path.join(pdir, d))}
        base = d.split("__")[0]
        if base in main_models:
            both = [t for t in tids if t in main_models[base]]
            if both:
                res["main_run_same_contracts"] = {
                    "n": len(both), "main_kill": round(100 * st.mean(main_models[base][t]["kill_rate"] for t in both), 2),
                    "pilot_kill": round(100 * st.mean(rows[t]["kill_rate"] for t in both), 2)}
        out[d] = res
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "frontier_result.json"))
    a = ap.parse_args()
    result = {"note": "frontier models: one decoding seed (0); our arms: decoding seeds 0/1/2. Claude not run.",
              "sets": {}}
    for set_name in ("gate2a", "stageF"):
        arms = {arm: [arm_rows(set_name, arm, s) for s in SEEDS] for arm in ARMS}
        full = sorted(set.intersection(*(set(sd) for seeds in arms.values() for sd in seeds)))
        mdir = os.path.join(HERE, set_name)
        names = sorted(d for d in os.listdir(mdir) if os.path.isfile(os.path.join(mdir, d, "extra.jsonl"))) \
            if os.path.isdir(mdir) else []
        models = {m: read_rows(os.path.join(mdir, m, "extra.jsonl")) for m in names}
        sres = {"targets": len(full), "models": {}}
        for m, rows in models.items():
            extra = sorted(set(rows) - set(full))
            if extra:
                sys.exit(f"{set_name}/{m}: rows for targets outside the {len(full)}-contract set: {extra[:3]}")
            summ = json.load(open(os.path.join(mdir, m, "summary.json")))
            sres["models"][m] = {"api_model": summ["model"], "scored": len(rows), "complete": len(rows) == len(full),
                                 "settings": summ["settings"], "usage": usage(os.path.join(mdir, m))}
        # every model is scored on the contracts ALL models cover (a run stopped by the budget covers a prefix of one
        # fixed random order, the same for every model), paired with our arms on exactly those contracts
        covered = sorted(set.intersection(*(set(r) for r in models.values()))) if models else []
        sres["coverage"] = {"contracts_in_set": len(full), "covered_by_every_model": len(covered),
                            "complete": len(covered) == len(full)}
        if set_name == "stageF":
            meta = stagef_meta(full)
            groups = {"all": None, "real_third_party": lambda t: meta[t] in THIRD_PARTY}
            groups.update({f"family_{f}": (lambda t, f=f: meta[t] == f) for f in sorted(set(meta.values()))})
        else:
            fam = lambda t: t.split("_9")[0].replace("gen_", "")  # noqa: E731
            groups = {"all": None}
            groups.update({f"family_{f}": (lambda t, f=f: fam(t) == f) for f in sorted({fam(t) for t in full})})
        pick = lambda ts, g: [t for t in ts if g is None or g(t)]  # noqa: E731
        # our arms on the whole set (the published numbers) and on the covered contracts: is the subset typical?
        sres["arms_on_whole_set"] = {g: score_subset({}, arms, pick(full, fn))["arms"] for g, fn in groups.items()
                                     if g in ("all", "real_third_party")}
        sres["subsets"] = {}
        for g, fn in groups.items():
            tids = pick(covered, fn)
            if tids:
                sres["subsets"][g] = score_subset(models, arms, tids)
        for m, rows in models.items():
            if len(rows) > len(covered):
                for g in ("all", "real_third_party") if set_name == "stageF" else ("all",):
                    sres["subsets"][f"{g}__own_coverage_{m}"] = score_subset({m: rows}, arms, pick(sorted(rows), groups[g]))
        sres["pilot"] = pilot(set_name, arms, models)
        result["sets"][set_name] = sres

    with open(a.out, "w") as f:
        json.dump(result, f, indent=2)
        f.write("\n")

    for set_name, sres in result["sets"].items():
        heads = [k for k in sres["subsets"] if not k.startswith("family_")]
        for sub in heads:
            r = sres["subsets"][sub]
            print(f"\n{set_name} / {sub} (n={r['n']} of {sres['targets']})")
            print(f"{'arm/model':28s} {'kill %':>7s} {'95% CI':>16s} {'valid':>6s} {'1st ok':>6s} {'turns':>5s}"
                  f"  {'minus e2_ep1 3-seed: pp [95% CI] p':>40s}  {'minus e2_ep1 s0: pp [95% CI]':>28s}")
            for a_, x in r["arms"].items():
                print(f"{'ours: ' + a_:28s} {x['kill']:7.2f} {str(x['kill_ci95']):>16s} {x['valid']:6.1f}"
                      f" {x['first_file_passes']:6.1f} {x['mean_turns']:5.2f}")
            for m, x in r["models"].items():
                c3, c0 = x["vs_arm_3seed_mean"]["e2_ep1"], x["vs_arm_seed0"]["e2_ep1"]
                print(f"{m:28s} {x['kill']:7.2f} {str(x['kill_ci95']):>16s} {x['valid']:6.1f}"
                      f" {x['first_file_passes']:6.1f} {x['mean_turns']:5.2f}  {c3['pp']:+7.2f} {str(c3['ci95']):>18s}"
                      f" p={c3['p']:<7} {c0['pp']:+7.2f} {str(c0['ci95']):>18s}")
        for d, x in sres["pilot"].items():
            mr = x.get("main_run_same_contracts", {})
            print(f"pilot {set_name}/{d}: n={x['n']} kill {x['kill']:.2f} (main run same contracts {mr.get('main_kill')},"
                  f" e2_ep1 {x['arms_same_contracts']['e2_ep1']}) ${x['usage']['cost_usd']}")
    print()
    for set_name, sres in result["sets"].items():
        for m, x in sres["models"].items():
            u = x["usage"] or {}
            print(f"{set_name:7s} {m:24s} scored {x['scored']:3d}/{sres['targets']}  ${u.get('cost_usd', 0):7.3f}"
                  f" (${u.get('cost_per_episode_usd')}/ep)  calls {u.get('calls', 0):4d}  in {u.get('prompt_tokens', 0):>9,d}"
                  f"  out {u.get('completion_tokens', 0):>9,d}  reasoning {u.get('reasoning_tokens', 0):>7,d}  finish {u.get('finish')}")
            if u.get("by_api"):
                print(f"{'':7s} {'':24s} by endpoint {json.dumps(u['by_api'])}"
                      + (f"  upstream {json.dumps(u['upstream_providers'])}" if u.get("upstream_providers") else ""))


if __name__ == "__main__":
    main()
