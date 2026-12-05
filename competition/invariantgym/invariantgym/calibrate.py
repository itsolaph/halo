"""Mark which mutants count: those at least one reference suite kills.

A mutant no strong reference suite kills is either equivalent to the original (no test can kill it) or out of
reach; either way it would only add noise to the reward. Reference suites come from ``eval_openai --all-mutants
--ignore-killable`` runs of strong models. The union of their kills becomes the target's ``killable`` list, and
episodes sample mutants from it. The full mutant list stays in the file, so a final report can also score on all.

usage: python -m invariantgym.calibrate --targets targets --runs data/ref_*.jsonl [--min-refs 1]
"""

from __future__ import annotations

import argparse
import collections
import glob
import json
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--targets", required=True)
    ap.add_argument("--runs", nargs="+", required=True)
    ap.add_argument("--min-killable", type=int, default=8, help="flag targets with fewer killable mutants")
    a = ap.parse_args()
    kills = collections.defaultdict(set)
    passing = collections.Counter()
    for pattern in a.runs:
        for f in glob.glob(pattern):
            for line in open(f):
                r = json.loads(line)
                if r.get("passed") and r.get("graded", 0) and r.get("killed_ids") is not None:
                    kills[r["target_id"]] |= set(r["killed_ids"])
                    passing[r["target_id"]] += 1
    report = []
    for f in sorted(Path(a.targets).rglob("*.json")):
        d = json.loads(f.read_text())
        tid = d["target_id"]
        if not passing[tid]:
            d.pop("killable", None)
            d["calibration"] = {"reference_suites": 0}
            status = "uncalibrated"
        else:
            all_ids = [m["id"] for m in d["mutants"]]
            killable = [i for i in all_ids if i in kills[tid]]
            d["killable"] = killable
            d["calibration"] = {"reference_suites": passing[tid], "killable": len(killable), "total": len(all_ids)}
            status = "ok" if len(killable) >= a.min_killable else "thin"
        f.write_text(json.dumps(d))
        c = d["calibration"]
        report.append((tid, status, c))
        print(f"{tid:34s} {status:13s} refs={c['reference_suites']} "
              f"killable={c.get('killable', '-')}/{c.get('total', len(d['mutants']))}")
    print(collections.Counter(s for _, s, _ in report))


if __name__ == "__main__":
    main()
