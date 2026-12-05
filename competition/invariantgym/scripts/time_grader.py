"""Grader-only latency: re-grade recorded final test files on the training mutant sample, no model in the loop.

usage: python scripts/time_grader.py data/base_gemma26b.jsonl [--parallel 1]
Prints per-stage wall time (guard/compile-fail, fail-on-original, full kill pass) and p50/p90.
"""

import argparse
import concurrent.futures as cf
import json
import statistics
import sys
import time
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from invariantgym import protocol  # noqa: E402
from invariantgym.grader import Target, grade  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def load_target(tid):
    path = next(ROOT.glob(f"targets/*/{tid}.json"))
    d = json.loads(path.read_text())
    return Target.from_json(d), d.get("killable")


def one(rec):
    t, killable = load_target(rec["target_id"])
    ids = protocol.sample_mutants(t, 24, zlib.crc32(t.target_id.encode()), killable)
    t0 = time.time()
    r = grade(rec["code"], t, ids)
    return rec["target_id"], r.stage, time.time() - t0, len(r.killed), len(ids)


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs")
    ap.add_argument("--parallel", type=int, default=1)
    a = ap.parse_args()
    recs = [json.loads(line) for line in open(a.runs)]
    recs = [r for r in recs if r.get("code")]
    t0 = time.time()
    with cf.ThreadPoolExecutor(a.parallel) as ex:
        out = list(ex.map(one, recs))
    wall = time.time() - t0
    by = {}
    for tid, stage, secs, k, n in out:
        by.setdefault(stage, []).append(secs)
        if stage == "graded":
            print(f"{tid:28s} graded {k}/{n} {secs:5.1f}s")
    for stage, xs in sorted(by.items()):
        print(f"{stage:8s} n={len(xs):2d} p50={pct(xs, .5):5.1f}s p90={pct(xs, .9):5.1f}s max={max(xs):5.1f}s")
    allx = [s for _, _, s, _, _ in out]
    print(f"ALL      n={len(allx)} p50={pct(allx, .5):.1f}s p90={pct(allx, .9):.1f}s mean={statistics.mean(allx):.1f}s "
          f"| parallel={a.parallel} wall={wall:.0f}s throughput={len(out) / wall * 60:.1f} grades/min")


if __name__ == "__main__":
    main()
