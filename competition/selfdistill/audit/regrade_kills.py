"""Which mutants each passing suite killed, for Gate 2A and Stage F. Post-hoc audit input; CPU only, no model calls.

The eval rows keep every episode's final suite (`code`) and how many mutants it killed (`killed`), but not which
ones. This regrades each passing final suite with the same grader (`invariantgym/grader.py`), the same mutant
sample (`protocol.sample_mutants`, seeded by crc32 of the target id, as in `halo_eval.py`) and the same fixed fuzz
seed, and writes down the killed mutant ids. Failing episodes are not regraded: they score 0 whatever the mutant.

The full target files (with mutant sources) are not in this repo. Point --targets at a folder that holds them; each
file is checked against the stored SHA-256 list before use.
  gate2a: the 194 files from `python3 -m invariantgym.generate --families escrow_fsm,tally_vote,interval_map,fixed_point
          --seeds 9200:9250 --split fresh`, hashed in selfdistill/stageE_targets_gate2_sha256.txt
  stageF: the 84 files in targets_stageF.tgz, hashed in selfdistill/stageF_targets_sha256.txt

  python3 selfdistill/audit/regrade_kills.py --stage gate2a --targets DIR [--jobs 5]
  python3 selfdistill/audit/regrade_kills.py --stage stageF --targets DIR [--jobs 5]

Writes selfdistill/audit/regrade_<stage>.jsonl (one row per passing episode: arm, seed, target, stored kill count,
regraded killed ids) and selfdistill/audit/mutants_<stage>.json (graded mutant ids per target with their Gambit
operator and line), so the analysis scripts run without the full target files.
"""
import argparse
import concurrent.futures as cf
import hashlib
import json
import os
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
ARMS = ("base", "prompted", "ck12", "e2_ep1")
SEEDS = (0, 1, 2)
STAGES = {
    "gate2a": ("selfdistill/stageE/gate2a/fresh3_{arm}_s{seed}/extra.jsonl", "selfdistill/stageE_targets_gate2_sha256.txt"),
    "stageF": ("selfdistill/stageF/out/stageF_transfer/transfer_{arm}_s{seed}/extra.jsonl", "selfdistill/stageF_targets_sha256.txt"),
}
MUTANTS = 24  # halo_eval.MUTANTS


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=sorted(STAGES), required=True)
    ap.add_argument("--targets", required=True, help="folder with the full <target_id>.json files")
    ap.add_argument("--sha256", help="hash list (default: the stage's list under selfdistill/)")
    ap.add_argument("--jobs", type=int, default=5)
    a = ap.parse_args()

    sys.path.insert(0, os.path.join(ROOT, "invariantgym"))
    from invariantgym import grader, protocol
    grader.warm_template()

    rows_pat, sha_rel = STAGES[a.stage]
    want = {}
    for line in open(a.sha256 or os.path.join(ROOT, sha_rel)):
        h, name = line.split()
        want[name] = h
    rows = []
    for arm in ARMS:
        for seed in SEEDS:
            for line in open(os.path.join(ROOT, rows_pat.format(arm=arm, seed=seed))):
                r = json.loads(line)
                rows.append((arm, seed, r))
    targets, graded, meta = {}, {}, {}
    for tid in sorted({r["target_id"] for _, _, r in rows}):
        raw = open(os.path.join(a.targets, tid + ".json"), "rb").read()
        if hashlib.sha256(raw).hexdigest() != want[tid + ".json"]:
            raise SystemExit(f"{tid}.json does not match the stored hash")
        d = json.loads(raw)
        t = grader.Target.from_json(d)
        mids = protocol.sample_mutants(t, MUTANTS, zlib.crc32(t.target_id.encode()), d.get("killable"))
        targets[tid], graded[tid] = t, mids
        by_id = {m["id"]: m for m in d["mutants"]}
        meta[tid] = {}
        for m in mids:
            meta[tid][m] = {"op": by_id[m]["op"], "line": int(by_id[m]["line"])}

    todo = [(arm, seed, r) for arm, seed, r in rows if r["passed"]]
    for arm, seed, r in todo:
        assert r["graded"] == len(graded[r["target_id"]]), (arm, seed, r["target_id"])

    def one(job):
        arm, seed, r = job
        g = grader.grade(r["code"], targets[r["target_id"]], graded[r["target_id"]])
        return {"arm": arm, "seed": seed, "target_id": r["target_id"], "stored_killed": r["killed"],
                "stage": g.stage, "killed": sorted(g.killed), "n_graded": len(g.graded_mutants)}

    out = []
    with cf.ThreadPoolExecutor(a.jobs) as ex:
        for i, res in enumerate(ex.map(one, todo)):
            out.append(res)
            if (i + 1) % 50 == 0:
                print(f"{i + 1}/{len(todo)}", flush=True)
    with open(os.path.join(HERE, f"regrade_{a.stage}.jsonl"), "w") as f:
        for res in out:
            f.write(json.dumps(res, sort_keys=True) + "\n")
    json.dump(meta, open(os.path.join(HERE, f"mutants_{a.stage}.json"), "w"), indent=0, sort_keys=True)
    same = sum(len(x["killed"]) == x["stored_killed"] and x["stage"] == "graded" for x in out)
    print(f"{a.stage}: regraded {len(out)} passing suites; kill count reproduced exactly on {same}")


if __name__ == "__main__":
    main()
