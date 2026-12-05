"""Draw targets from the procedural families, mutate them and calibrate them with their reference suites.

    python -m invariantgym.generate --families ring_queue --seeds 0:40 --split train --out targets
    python -m invariantgym.generate --list

For each seed: render the contract and its reference suite, run Gambit on the contract (mutants deduplicated by
runtime bytecode, as in build_targets), grade the reference suite against every mutant, and keep the target only
if the reference suite passes on the original and kills at least ``--min-killable`` mutants. The killed set is the
target's ``killable`` list, exactly what ``invariantgym.calibrate`` produces from LLM reference runs.
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import hashlib
import json
import os
import sys
from pathlib import Path

from .build_targets import mutate, solc_path
from .gen import load_all
from .grader import Target, grade

SOLC = "0.8.28"


def parse_seeds(s: str) -> list[int]:
    out = []
    for part in s.split(","):
        if ":" in part:
            a, b = part.split(":")
            out.extend(range(int(a), int(b)))
        elif part:
            out.append(int(part))
    return out


def build_one(fam, seed: int, split: str, max_mutants: int, min_killable: int) -> tuple[dict | None, str]:
    g = fam.generate(seed)
    mutants, n_raw = mutate(g.source, g.file_name, [g.contract], solc_path(SOLC))
    if len(mutants) > max_mutants:
        mutants.sort(key=lambda m: hashlib.sha256((g.target_id + m["id"]).encode()).hexdigest())
        mutants = sorted(mutants[:max_mutants], key=lambda m: m["line"])
    t = {"target_id": g.target_id, "family": g.family, "split": split, "file_name": g.file_name, "source": g.source,
         "prompt_files": [], "spec": g.spec, "mutate": [g.contract], "solc": SOLC,
         "origin": f"InvariantGym generator, family {fam.name}, seed {seed}", "license": "MIT",
         "n_gambit": n_raw, "mutants": mutants, "params": g.params, "seed": seed}
    res = grade(g.reference_suite, Target.from_json(t), None, test_timeout=300)
    if not res.passed_original:
        return None, f"reference suite {res.stage}: {res.feedback[:600]}"
    t["killable"] = list(res.killed)
    t["calibration"] = {"reference_suites": 1, "killable": len(res.killed), "total": len(mutants),
                        "source": "generator reference suite"}
    t["reference_suite"] = g.reference_suite
    if len(res.killed) < min_killable:
        return None, f"thin: {len(res.killed)}/{len(mutants)} killable"
    return t, f"{len(res.killed)}/{len(mutants)} killable ({n_raw} gambit), {res.secs.get('total')}s"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--families", default="")
    ap.add_argument("--seeds", default="0:10")
    ap.add_argument("--split", default="train")
    ap.add_argument("--out", default="targets")
    ap.add_argument("--max-mutants", type=int, default=48)
    ap.add_argument("--min-killable", type=int, default=8)
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 4) // 2))
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    fams = load_all()
    if a.list:
        print("\n".join(sorted(fams)))
        return
    names = a.families.split(",") if a.families else sorted(fams)
    jobs = [(fams[n], s) for n in names for s in parse_seeds(a.seeds)]
    out = Path(a.out) / a.split
    out.mkdir(parents=True, exist_ok=True)
    seen, ok, bad = set(), 0, 0

    def run(job):
        fam, seed = job
        try:
            return fam.name, seed, *build_one(fam, seed, a.split, a.max_mutants, a.min_killable)
        except Exception as e:  # noqa: BLE001
            return fam.name, seed, None, f"error: {e!r}"[:600]

    with cf.ThreadPoolExecutor(a.jobs) as ex:
        for name, seed, t, msg in ex.map(run, jobs):
            if t is None:
                bad += 1
                print(f"[skip] {name}:{seed} {msg}", flush=True)
                continue
            h = hashlib.sha256(t["source"].encode()).hexdigest()
            if h in seen:
                print(f"[dup] {name}:{seed}", flush=True)
                continue
            seen.add(h)
            (out / f"{t['target_id']}.json").write_text(json.dumps(t))
            ok += 1
            print(f"[ok] {t['target_id']} {msg}", flush=True)
    print(f"done: {ok} kept, {bad} skipped", flush=True)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
