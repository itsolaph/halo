"""Error funnel per arm: compiles -> passes on the original -> kills at least one mutant -> kill rate.

Post-hoc, not pre-registered; reads stored rows only. Gate 2A is the 194 fresh contracts x 3 decoding seeds; Stage F is
the 84 transfer contracts x 3 seeds, shown for all 84 and for the 75 third-party ones. Every episode is one row. The
contract sets are balanced (3 rows per contract per arm), so episode shares equal contract-averaged shares, and the
compile, pass and kill columns must reproduce the stage scorers' published numbers (asserted below).

Final stage of an episode (grader names): no_code = empty or unparseable reply, guard = banned cheatcode, compile =
did not compile, pass = compiled but failed on the original contract, graded = passed on the original and was run
against the mutants.

  python3 selfdistill/audit/funnel.py      # -> selfdistill/audit/funnel.json
"""
import collections
import json
import os

from common import ARMS, SD, THIRD_PARTY, mean, gate2a_rows, stageF_family, stageF_rows, write

STAGES = ("no_code", "guard", "compile", "pass", "graded")


def funnel(rows):
    n = len(rows)
    passed = [r for r in rows if r["passed"]]
    last = collections.Counter(r["stages"][-1] for r in rows)
    assert set(last) <= set(STAGES), last
    assert all(bool(r["passed"]) == (r["stages"][-1] == "graded") for r in rows)
    by_t = collections.defaultdict(list)
    for r in rows:
        by_t[r["target_id"]].append(r["kill_rate"])
    return {
        "episodes": n,
        "compiled_pct": round(100 * sum(bool(r["compiled"]) for r in rows) / n, 1),
        "passes_original_pct": round(100 * len(passed) / n, 1),
        "kills_ge1_pct": round(100 * sum(r["killed"] > 0 for r in rows) / n, 1),
        "kill_pct": round(100 * mean(mean(v) for v in by_t.values()), 2),
        "kill_pct_when_passing": round(100 * mean(r["kill_rate"] for r in passed), 1) if passed else None,
        "passing_suites_that_kill_nothing": sum(r["killed"] == 0 for r in passed),
        "first_file_passes_pct": round(100 * sum(r.get("first_turn_stage") == "graded" for r in rows) / n, 1),
        "final_stage_counts": {s: last.get(s, 0) for s in STAGES},
        "graded_split": {"killed_0": sum(r["killed"] == 0 for r in passed), "killed_ge1": sum(r["killed"] > 0 for r in passed)},
    }


def main():
    g2 = gate2a_rows()
    res2 = json.load(open(os.path.join(SD, "stageE", "gate2a_result.json")))
    out = {"note": "post-hoc audit, not pre-registered", "stages": STAGES, "gate2a": {}, "stageF_all84": {},
           "stageF_third_party75": {}}
    for arm in ARMS:
        f = funnel(g2[arm])
        assert f["episodes"] == res2["episodes_per_arm"]
        assert f["compiled_pct"] == res2["compile"][arm] and f["passes_original_pct"] == res2["valid"][arm]
        assert round(f["kill_pct"], 2) == res2["mean"][arm], (arm, f["kill_pct"], res2["mean"][arm])
        assert f["first_file_passes_pct"] == res2["first_file_passes"][arm]
        out["gate2a"][arm] = f

    sf = stageF_rows()
    fam = stageF_family()
    resF = json.load(open(os.path.join(SD, "stageF", "stageF_result.json")))
    for key, keep, res in (("stageF_all84", lambda t: True, resF["all_targets"]),
                           ("stageF_third_party75", lambda t: fam[t] in THIRD_PARTY, resF["real_third_party_all"])):
        for arm in ARMS:
            rows = [r for r in sf[arm] if keep(r["target_id"])]
            f = funnel(rows)
            assert f["episodes"] == 3 * res["n"]
            pub = res["arms"][arm]
            assert f["compiled_pct"] == pub["compile"] and f["passes_original_pct"] == pub["valid"], (key, arm)
            assert round(f["kill_pct"], 2) == pub["kill"], (key, arm, f["kill_pct"], pub["kill"])
            # score_stageF.py's "first_pass" field counts first files whose stage is "pass", which in the grader means
            # "compiled but failed on the original". Kept here under its real meaning next to the correct number.
            f["first_file_compiled_but_failed_pct"] = round(
                100 * sum(r.get("first_turn_stage") == "pass" for r in rows) / len(rows), 1)
            assert f["first_file_compiled_but_failed_pct"] == pub["first_pass"]
            out[key][arm] = f
    write("funnel.json", out)

    for key in ("gate2a", "stageF_all84", "stageF_third_party75"):
        print(key)
        print(f"   {'arm':<9} {'compiles':>8} {'passes':>7} {'kills>=1':>8} {'kill%':>6} {'kill%|pass':>10} "
              f"{'1st file':>8}  final stages")
        for arm in ARMS:
            f = out[key][arm]
            print(f"   {arm:<9} {f['compiled_pct']:>8} {f['passes_original_pct']:>7} {f['kills_ge1_pct']:>8} "
                  f"{f['kill_pct']:>6} {f['kill_pct_when_passing']:>10} {f['first_file_passes_pct']:>8}  "
                  f"{f['final_stage_counts']} {f['graded_split']}")


if __name__ == "__main__":
    main()
