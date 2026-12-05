"""Same null-mutant check as layout_check.py, on the training rows instead of the eval rows.

A training row was kept because its suite passed on the original contract and killed at least 0.8 of its
mutant sample. If the suite only "kills" because of the src/ versus mut/ layout difference described in
layout_check.py, the row taught the model a test that is wrong. This counts such rows.

  python3 writeup/layout_check_train.py     # CPU only, no network; writes writeup/layout_check_train.json
"""
import concurrent.futures as cf
import glob
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "invariantgym"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from invariantgym.grader import Target, extract_solidity, static_guard  # noqa: E402
from layout_check import GRADER, run  # noqa: E402

SETS = {"round1": os.path.join(ROOT, "invariantgym", "data", "selfdistill"),
        "round2": os.path.join(ROOT, "invariantgym", "data", "selfdistill_r2")}


def one(job):
    name, row, tpath = job
    out = {"set": name, "target_id": row["target_id"], "family": row["family"], "kind": row["kind"], "kill_rate": row["kill_rate"]}
    try:
        t = Target.from_json(json.load(open(tpath)))
        code = extract_solidity(row["messages"][-1]["content"]) or ""
        if not code or static_guard(code, t):
            return {**out, "status": "no_code_or_guard"}
        a, b = run(code, t, [t.source], True)
        if a == "build_failed":
            return {**out, "status": "build_failed"}
        if not a or not b[0]:
            return {**out, "status": "no_tests"}
        return {**out, "status": "ok", "a_pass": all(a.values()), "b_pass": all(b[0].values()),
                "b_fail": sorted(n for n, ok in b[0].items() if not ok)}
    except subprocess.TimeoutExpired:
        return {**out, "status": "timeout"}
    except Exception as e:
        return {**out, "status": "error", "error": repr(e)[:300]}


def main():
    tfile = {}
    for p in glob.glob(os.path.join(ROOT, "invariantgym", "targets", "**", "*.json"), recursive=True) + \
            glob.glob(os.path.join(ROOT, "selfdistill", "**", "*.json"), recursive=True):
        tfile.setdefault(os.path.basename(p)[:-5], p)
    jobs, missing, seen = [], 0, set()
    for name, d in SETS.items():
        for split in ("train", "val"):
            for line in open(os.path.join(d, f"{split}.jsonl")):
                r = json.loads(line)
                if r["kind"] == "general":
                    continue
                key = (r["target_id"], r["messages"][-1]["content"])
                if key in seen:      # round 2 contains the round-1 rows
                    continue
                seen.add(key)
                if r["target_id"] not in tfile:
                    missing += 1
                    continue
                jobs.append((name, r, tfile[r["target_id"]]))
    print(f"{len(jobs)} distinct task rows, {missing} without a local target file", flush=True)
    out = []
    with cf.ProcessPoolExecutor(max_workers=int(os.environ.get("WORKERS", "4"))) as ex:
        for i, r in enumerate(ex.map(one, jobs)):
            out.append(r)
            if (i + 1) % 100 == 0:
                print(f"  {i + 1}/{len(jobs)}", flush=True)
    name = "layout_check_train" + ("_fixed" if GRADER == "fixed" else "") + ".json"
    json.dump(out, open(os.path.join(ROOT, "writeup", name), "w"), indent=1)
    for name in SETS:
        rows = [r for r in out if r["set"] == name]
        ok = [r for r in rows if r["status"] == "ok"]
        print(name, "rows", len(rows), "status", {s: sum(r["status"] == s for r in rows) for s in sorted({r["status"] for r in rows})},
              "| passes in src layout", sum(r["a_pass"] for r in ok), "| passes there but fails on the null mutant",
              sum(r["a_pass"] and not r["b_pass"] for r in ok))
    print("grader:", GRADER, "| wrote writeup/" + name)


if __name__ == "__main__":
    main()
