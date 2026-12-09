"""Grader parity check: re-grade stored suites on this machine and compare with the stored row.

Each row from halo_eval keeps the last graded file (`code`), its final stage and the kill count on the 24 sampled
mutants. Re-grading that file here with the same grader, template and mutant sample must give the same stage and
the same kill count, or local grading is not comparable with the Colab / HF Jobs runs.

    python3 grader_parity.py --igym ../../invariantgym --rows ../stageE/gate2a/fresh3_e2_ep1_s0/extra.jsonl \
        --targets DIR --n 8 --jobs 3 --out parity_E.json
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import random
import sys
import time
import zlib
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--igym", required=True, help="directory holding the invariantgym package")
    ap.add_argument("--rows", required=True, nargs="+")
    ap.add_argument("--targets", required=True)
    ap.add_argument("--n", type=int, default=8, help="rows per file (half passing, half not, when available)")
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    sys.path.insert(0, str(Path(a.igym).resolve()))
    from invariantgym import protocol
    from invariantgym.grader import Target, grade

    picks = []
    for rf in a.rows:
        rows = [json.loads(l) for l in open(rf)]
        rng = random.Random(a.seed)
        ok = [r for r in rows if r["passed"] and r["code"]]
        bad = [r for r in rows if not r["passed"] and r["code"]]
        k_ok = min(len(ok), (a.n + 1) // 2)
        k_bad = min(len(bad), a.n - k_ok)
        picks += [(rf, r) for r in rng.sample(ok, k_ok) + rng.sample(bad, k_bad)]

    def one(item):
        rf, r = item
        d = json.loads((Path(a.targets) / f"{r['target_id']}.json").read_text())
        t = Target.from_json(d)
        mids = protocol.sample_mutants(t, 24, zlib.crc32(t.target_id.encode()), d.get("killable"))
        t0 = time.time()
        g = grade(r["code"], t, mids)
        stored_stage = [s for s in r["stages"] if s != "no_code"][-1]
        same = (g.stage == stored_stage) and (len(g.killed) == r["killed"] if r["passed"] else True)
        return {"rows": rf, "target_id": r["target_id"], "stored_stage": stored_stage, "stored_killed": r["killed"],
                "regrade_stage": g.stage, "regrade_killed": len(g.killed) if g.stage == "graded" else 0,
                "graded": len(mids), "secs": round(time.time() - t0, 1), "match": same,
                "feedback": g.feedback[:300] if not same else ""}

    with cf.ThreadPoolExecutor(a.jobs) as ex:
        res = list(ex.map(one, picks))
    for x in res:
        print(f"{'OK ' if x['match'] else 'MISMATCH'} {x['target_id']:58s} stored {x['stored_stage']}/{x['stored_killed']}"
              f" regrade {x['regrade_stage']}/{x['regrade_killed']} {x['secs']}s", flush=True)
    out = {"n": len(res), "matches": sum(x["match"] for x in res), "rows": res}
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({k: out[k] for k in ("n", "matches")}))


if __name__ == "__main__":
    main()
