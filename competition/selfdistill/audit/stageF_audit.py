"""Stage F audit: why 44 of the 84 contracts have no kill at all, how many mutants look equivalent, and kill rates on
the mutants someone actually killed. Post-hoc, not pre-registered; reads stored rows only.

Inputs: the Stage F rows (stageF/out/stageF_transfer/*/extra.jsonl), the contract list (stageF/targets_all),
regrade_stageF.jsonl and mutants_stageF.json (from regrade_kills.py: which mutant ids each passing suite killed),
equivalence_sample.json (from equivalence_sample.py) and the hand verdicts in equivalence_labels.json.

  python3 selfdistill/audit/stageF_audit.py      # -> selfdistill/audit/stageF_audit.json
"""
import collections
import json
import math
import os

from common import ARMS, HERE, SD, SEEDS, THIRD_PARTY, mean, mutants, paired, regrade, stageF_family, stageF_rows, write

PRE = {  # what the 9 contracts that are not third-party code are (wording from selfdistill/PREREG_stageF.md)
    "synth_b": "hand-written concrete fixtures written for this project and never seen in training",
    "real_bugs": "historical audit bug classes: small contracts written for this project, each mutant is a hand-made "
                 "bug (2-step ownership, role pause, fee cap; ERC-4626 rounding direction and virtual offset)",
}


def wilson(k, n, z=1.96):
    if n == 0:
        return [None, None]
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round(100 * (c - h) / d, 1), round(100 * (c + h) / d, 1)]


def main():
    rows = stageF_rows()
    fam = stageF_family()
    rg = regrade("stageF")
    mu = mutants("stageF")
    tids = sorted(fam)
    third = [t for t in tids if fam[t] in THIRD_PARTY]
    eps = collections.defaultdict(list)  # target -> [(arm, row)]
    for arm in ARMS:
        assert len(rows[arm]) == 3 * len(tids)
        for r in rows[arm]:
            eps[r["target_id"]].append((arm, r))

    # 0. the regrade must reproduce every stored kill count before any mutant-level number is used
    n_pass = sum(r["passed"] for arm in ARMS for r in rows[arm])
    same = sum(len(rg[(arm, r["seed"], r["target_id"])]) == r["killed"] for arm in ARMS for r in rows[arm] if r["passed"])
    assert same == n_pass == len(rg), (same, n_pass, len(rg))

    # 1. denominators
    fams = collections.Counter(fam.values())
    den = {"contracts": len(tids), "third_party": len(third), "others": len(tids) - len(third),
           "by_family": dict(sorted(fams.items(), key=lambda kv: -kv[1])),
           "others_detail": {f: {"n": fams[f], "what": PRE[f], "contracts": sorted(t for t in tids if fam[t] == f),
                                 "graded_mutants": sum(len(mu[t]) for t in tids if fam[t] == f)}
                             for f in ("synth_b", "real_bugs")},
           "graded_mutants_by_family": {f: sum(len(mu[t]) for t in tids if fam[t] == f) for f in sorted(fams)},
           "episodes": sum(len(v) for v in rows.values()), "graded_mutants": sum(len(v) for v in mu.values())}
    # candidate mutants in the target files (counted by equivalence_sample.py, which reads the hash-checked files)
    cand = json.load(open(os.path.join(HERE, "equivalence_sample.json")))["candidate_mutants_per_target"]
    assert sorted(cand) == sorted(tids)
    den["candidate_mutants"] = sum(cand.values())
    den["candidate_mutants_by_family"] = {f: sum(cand[t] for t in tids if fam[t] == f) for f in sorted(fams)}

    # 2. zero-kill contracts and why
    zero = [t for t in tids if all(r["killed"] == 0 for _, r in eps[t])]

    def outcome(rs):
        if any(r["passed"] for r in rs):
            return "passed_but_killed_nothing" if all(r["killed"] == 0 for r in rs) else "killed"
        if any(r["compiled"] for r in rs):
            return "compiled_never_passed"
        return "never_compiled"

    why = {t: outcome([r for _, r in eps[t]]) for t in zero}
    per_arm = {arm: collections.Counter(outcome([r for a, r in eps[t] if a == arm]) for t in zero) for arm in ARMS}
    last = {arm: collections.Counter(r["stages"][-1] for t in zero for a, r in eps[t] if a == arm) for arm in ARMS}
    never_pass_any84 = {arm: sum(not any(r["passed"] for a, r in eps[t] if a == arm) for t in tids) for arm in ARMS}

    # 3. harness errors: an empty reply is scored as stage "no_code". In Stage F all of them are third turns, and they
    # line up one to one with the server's HTTP 400 answers: 6 on seed 0 and 2 on seed 2, 4 attempts each, so 24 and 8
    # "400 Bad Request" lines in vllm_s0.log and vllm_s2.log (the logs are not in this repo).
    no_code = [{"arm": arm, "seed": r["seed"], "target_id": r["target_id"], "stages": r["stages"],
                "zero_kill_contract": r["target_id"] in why}
               for arm in ARMS for r in rows[arm] if "no_code" in r["stages"]]
    third_turn = [(arm, r) for arm in ARMS for r in rows[arm] if len(r["stages"]) == 3 and r["stages"][2] != "no_code"]
    rescue = {arm: [sum(r["stages"][2] == "graded" for a, r in third_turn if a == arm),
                    sum(1 for a, _ in third_turn if a == arm)] for arm in ARMS}
    others_on_same = {}
    for e in no_code:
        rs = [r for _, r in eps[e["target_id"]]]
        others_on_same[e["target_id"]] = {"episodes": len(rs), "passed": sum(r["passed"] for r in rs)}
    harness = {
        "episodes": len(no_code), "by_arm": dict(collections.Counter(e["arm"] for e in no_code)),
        "by_seed": {str(k): c for k, c in sorted(collections.Counter(e["seed"] for e in no_code).items())},
        "all_on_turn_3": all(e["stages"].index("no_code") == 2 for e in no_code),
        "on_zero_kill_contracts": sum(e["zero_kill_contract"] for e in no_code),
        "contracts": others_on_same, "list": no_code,
        "third_turn_rescue_rate": {arm: {"passed": k, "third_turns": n, "pct": round(100 * k / n, 1) if n else None}
                                   for arm, (k, n) in rescue.items()},
        "expected_lost_passes": round(sum(rescue[e["arm"]][0] / rescue[e["arm"]][1] for e in no_code), 2),
    }

    # 4. mutant level: which mutants were ever up against a passing suite, and which of those nobody killed
    killed_any = {t: set() for t in tids}
    passing_suites = collections.Counter()
    for (arm, seed, t), ks in rg.items():
        killed_any[t] |= ks
        passing_suites[t] += 1
    exercised = sum(len(mu[t]) for t in tids if passing_suites[t])
    killable = sum(len(killed_any[t]) for t in tids)
    mut = {"graded": den["graded_mutants"],
           "on_contracts_without_any_passing_suite": den["graded_mutants"] - exercised,
           "faced_a_passing_suite": exercised, "killed_by_some_suite": killable,
           "faced_a_passing_suite_but_never_killed": exercised - killable,
           "contracts_with_a_passing_suite": sum(1 for t in tids if passing_suites[t])}

    # 5. hand check of the never-killed pool
    samp = json.load(open(os.path.join(HERE, "equivalence_sample.json")))
    labels = json.load(open(os.path.join(HERE, "equivalence_labels.json")))
    lab = labels["labels"]
    keys = [s["key"] for s in samp["sample"]]
    assert sorted(keys) == sorted(lab), "every sampled mutant needs exactly one verdict"
    assert samp["pool_mutants"] == mut["faced_a_passing_suite_but_never_killed"]
    v = collections.Counter(lab[k][0] for k in keys)
    n = len(keys)
    equiv = {"pool": samp["pool_mutants"], "pool_contracts": samp["pool_contracts"], "sampled": n,
             "verdicts": dict(v), "pct": {k: round(100 * c / n, 1) for k, c in v.items()},
             "equivalent_wilson95": wilson(v["equivalent"], n),
             "equivalent_or_hard_wilson95": wilson(v["equivalent"] + v["hard"], n),
             "by_family": {f: dict(collections.Counter(lab[k][0] for k in keys if fam[k.split("/")[0]] == f))
                           for f in sorted({fam[k.split("/")[0]] for k in keys})}}
    # the zero-kill contracts where a suite did pass: every mutant read, not a sample
    zk = labels["zero_kill_with_passing_suite"]
    full = [e["key"] for e in samp["all_mutants_of_those"]]
    assert sorted(full) == sorted(zk)
    assert samp["zero_kill_contracts_with_a_passing_suite"] == sorted(t for t, w in why.items() if w == "passed_but_killed_nothing")
    assert all(lab[k][0] == zk[k][0] for k in set(lab) & set(zk)), "a mutant in both lists needs the same verdict"
    equiv["zero_kill_contracts_with_a_passing_suite"] = {
        t: dict(collections.Counter(zk[k][0] for k in full if k.split("/")[0] == t))
        for t in samp["zero_kill_contracts_with_a_passing_suite"]}

    # 6. post-hoc: kill rate counted only over mutants some arm's suite killed in some seed
    kt = [t for t in tids if killed_any[t]]
    score = {arm: {} for arm in ARMS}
    for t in kt:
        for arm in ARMS:
            score[arm][t] = mean(len(rg.get((arm, r["seed"], t), ())) / len(killed_any[t])
                                 for a, r in eps[t] if a == arm)
    sub = {}
    for name, keys_ in (("all", kt), ("third_party", [t for t in kt if fam[t] in THIRD_PARTY])):
        sub[name] = {"contracts": len(keys_), "killable_mutants": sum(len(killed_any[t]) for t in keys_),
                     "kill_pct": {arm: round(100 * mean(score[arm][t] for t in keys_), 2) for arm in ARMS},
                     "comparisons": {f"e2_ep1_minus_{b}": paired(score["e2_ep1"], score[b], keys_)
                                     for b in ("base", "prompted", "ck12")}}
    # how much of the killable pool each arm finds in at least one of its three seeds
    found = {arm: sum(len(set().union(*[rg.get((arm, s, t), set()) for s in SEEDS])) for t in kt) for arm in ARMS}

    out = {"note": "post-hoc audit, not pre-registered", "denominators": den,
           "zero_kill": {"contracts": len(zero), "third_party": sum(fam[t] in THIRD_PARTY for t in zero),
                         "by_family": dict(collections.Counter(fam[t] for t in zero)),
                         "why": dict(collections.Counter(why.values())), "why_by_contract": why,
                         "per_arm_best_of_3_seeds": {a: dict(c) for a, c in per_arm.items()},
                         "per_arm_last_stage_counts": {a: dict(c) for a, c in last.items()},
                         "contracts_where_arm_never_passes_of_84": never_pass_any84},
           "harness_errors": harness, "mutants": mut, "equivalence_check": equiv,
           "killable_subset": dict(sub, found_in_any_seed={arm: [found[arm], killable] for arm in ARMS}),
           "regrade_reproduced": [same, n_pass]}
    write("stageF_audit.json", out)

    z = out["zero_kill"]
    print(f"denominators: {den['contracts']} = {den['third_party']} third-party + {den['others']} others {den['by_family']}")
    print(f"zero-kill: {z['contracts']} ({z['third_party']} third-party) {z['by_family']}; why: {z['why']}")
    for arm in ARMS:
        print(f"   {arm:<9} best of 3 seeds on the zero-kill contracts: {z['per_arm_best_of_3_seeds'][arm]}; "
              f"last stages {z['per_arm_last_stage_counts'][arm]}; never passes on {never_pass_any84[arm]} of 84")
    print(f"harness: {harness['episodes']} empty third turns {harness['by_arm']}, {harness['on_zero_kill_contracts']} "
          f"on zero-kill contracts; third-turn rescue rates {json.dumps(harness['third_turn_rescue_rate'])}; "
          f"expected passes lost ~{harness['expected_lost_passes']}")
    print(f"mutants: {mut}")
    print(f"equivalence: {equiv['verdicts']} of {n} sampled from {equiv['pool']} (equivalent {equiv['equivalent_wilson95']}); "
          f"zero-kill contracts with a passing suite, all mutants: {equiv['zero_kill_contracts_with_a_passing_suite']}")
    for name, s in sub.items():
        print(f"killable subset ({name}, {s['contracts']} contracts, {s['killable_mutants']} mutants): {s['kill_pct']}")
        for k, c in s["comparisons"].items():
            print(f"   {k:<20} {c['pp']:+6.2f} pp  CI {c['ci95'][0]:+.2f}..{c['ci95'][1]:+.2f}  p={c['p']}  "
                  f"w/l/t {c['wins']}/{c['losses']}/{c['ties']}")
    print(f"found in any seed (of {killable}): {json.dumps({a: found[a] for a in ARMS})}")


if __name__ == "__main__":
    main()
