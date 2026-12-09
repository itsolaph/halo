"""Stage F: draw the mutants for the hand check of "nobody kills it, so is it equivalent?". Post-hoc audit.

Pool: every graded mutant on a Stage F contract where at least one suite (any arm, any decoding seed) passed on the
original, that none of those passing suites killed. Real files have no reference suite, so some of these could be
equivalent mutants (same behaviour as the original) that no test can ever kill. The sample is a plain random draw
(seed 20261209) of 40 from that pool, so the share that looks equivalent estimates the share in the pool.

Needs the full target files for the mutant sources (see regrade_kills.py; checked against the stored hashes).

  python3 selfdistill/audit/equivalence_sample.py --targets DIR   # -> selfdistill/audit/equivalence_sample.json

It also dumps every mutant of the zero-kill contracts that did get a passing suite (no arm killed anything there even
though a suite passed on the original), so those can be read in full.

The verdicts are written by hand into equivalence_labels.json (one line of reasoning each); stageF_audit.py counts them.
"""
import argparse
import difflib
import hashlib
import json
import os
import random

from common import HERE, ROOT, mutants, regrade, stageF_rows

N_SAMPLE = 40


def pool():
    rows = stageF_rows()
    rg = regrade("stageF")
    mu = mutants("stageF")
    passing = {}
    for arm, rs in rows.items():
        for r in rs:
            if r["passed"]:
                passing.setdefault(r["target_id"], []).append(rg[(arm, r["seed"], r["target_id"])])
    out = []
    for tid, kill_sets in sorted(passing.items()):
        killed = set().union(*kill_sets)
        for mid in sorted(mu[tid], key=lambda m: (mu[tid][m]["line"], m)):
            if mid not in killed:
                out.append((tid, mid, len(kill_sets)))
    return out, passing


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--targets", required=True)
    ap.add_argument("--sha256", default=os.path.join(ROOT, "selfdistill", "stageF_targets_sha256.txt"))
    a = ap.parse_args()
    want = dict(reversed(line.split()) for line in open(a.sha256))
    p, passing = pool()
    rng = random.Random(20261209)
    pick = sorted(rng.sample(range(len(p)), N_SAMPLE))
    mu = mutants("stageF")
    out = {"pool_mutants": len(p), "pool_contracts": len({t for t, _, _ in p}),
           "contracts_with_a_passing_suite": len(passing), "sample": []}
    cache = {}

    def load(tid):
        if tid not in cache:
            raw = open(os.path.join(a.targets, tid + ".json"), "rb").read()
            if hashlib.sha256(raw).hexdigest() != want[tid + ".json"]:
                raise SystemExit(f"{tid}.json does not match the stored hash")
            cache[tid] = json.loads(raw)
        return cache[tid]

    def entry(tid, mid, n_suites):
        d = load(tid)
        m = next(x for x in d["mutants"] if x["id"] == mid)
        diff = "".join(difflib.unified_diff(d["source"].splitlines(True), m["source"].splitlines(True),
                                            "original", "mutant", n=3))
        return {"key": f"{tid}/{mid}", "op": mu[tid][mid]["op"], "line": mu[tid][mid]["line"],
                "passing_suites_on_contract": n_suites, "diff": diff}

    out["sample"] = [entry(*p[i]) for i in pick]
    pool_by_t = {}
    for tid, mid, n_suites in p:
        pool_by_t.setdefault(tid, []).append((tid, mid, n_suites))
    full = sorted(t for t, ms in pool_by_t.items() if len(ms) == len(mu[t]))  # a suite passed, nothing was killed
    out["zero_kill_contracts_with_a_passing_suite"] = full
    out["all_mutants_of_those"] = [entry(*x) for t in full for x in pool_by_t[t]]
    # every candidate mutant in the target files; each episode is graded on a sample of up to 24 of them
    out["candidate_mutants_per_target"] = {n[:-len(".json")]: len(load(n[:-len(".json")])["mutants"]) for n in sorted(want)}
    json.dump(out, open(os.path.join(HERE, "equivalence_sample.json"), "w"), indent=1)
    print(f"pool {out['pool_mutants']} mutants on {out['pool_contracts']} contracts; sampled {N_SAMPLE}; "
          f"plus all {len(out['all_mutants_of_those'])} mutants of {full}")


if __name__ == "__main__":
    main()
