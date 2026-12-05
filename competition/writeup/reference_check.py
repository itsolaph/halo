"""Do the reference suites that decide which mutants count still hold on the fixed grader?

Every target carries a ``killable`` list: the mutants at least one reference suite kills. Mutants are sampled
from that list only. Those lists were computed with the grader as it was before ``dynamic_test_linking = false``
(see layout_check.py). A reference suite with the affected pattern would have passed on the original and then
failed on every mutant copy, marking unkillable mutants as killable.

For every reference suite this runs the suite twice on the fixed grader: importing ``src/<Target>.sol`` and
importing an unmutated copy under ``mut/m0/``. Both must pass. If they do, the suite's kills were real and the
stored ``killable`` list stands.

Covers the generator's own reference suite stored in each generated target (fresh sets, eval set, training
pool) and the model-written reference suites for the curated targets (data/ref*.jsonl, passing rows only).

  python3 writeup/reference_check.py     # CPU only, no network; writes writeup/reference_check.json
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
os.environ["GRADER"] = "fixed"
from invariantgym.grader import Target, static_guard  # noqa: E402
from layout_check import run  # noqa: E402

GROUPS = {"fresh1": os.path.join(ROOT, "selfdistill", "fresh", "*", "fresh", "*.json"),
          "fresh2": os.path.join(ROOT, "selfdistill", "round2", "fresh", "fresh2", "*.json"),
          "eval": os.path.join(ROOT, "invariantgym", "targets", "eval", "**", "*.json"),
          "gen": os.path.join(ROOT, "invariantgym", "targets", "gen", "**", "*.json")}
CURATED = [os.path.join(ROOT, "invariantgym", "targets", d, "**", "*.json") for d in ("train", "heldout", "real_bugs")]


def one(job):
    group, tpath, code, who = job
    d = json.load(open(tpath))
    out = {"group": group, "target_id": d["target_id"], "suite": who}
    try:
        t = Target.from_json(d)
        if static_guard(code, t):
            return {**out, "status": "guard"}
        a, b = run(code, t, [t.source], True)
        if a == "build_failed":
            return {**out, "status": "build_failed"}
        if not a or not b[0]:
            return {**out, "status": "no_tests"}
        return {**out, "status": "ok", "src_pass": all(a.values()), "null_pass": all(b[0].values()),
                "fail": sorted({n for r in (a, b[0]) for n, ok in r.items() if not ok})}
    except subprocess.TimeoutExpired:
        return {**out, "status": "timeout"}
    except Exception as e:
        return {**out, "status": "error", "error": repr(e)[:300]}


def main():
    jobs = []
    for group, pat in GROUPS.items():
        for p in sorted(glob.glob(pat, recursive=True)):
            d = json.load(open(p))
            if d.get("reference_suite"):
                jobs.append((group, p, d["reference_suite"], "generator"))
    curated = {os.path.basename(p)[:-5]: p for pat in CURATED for p in glob.glob(pat, recursive=True)}
    for f in sorted(glob.glob(os.path.join(ROOT, "invariantgym", "data", "ref*.jsonl"))):
        for line in open(f):
            r = json.loads(line)
            if r.get("passed") and r.get("code") and r["target_id"] in curated:
                jobs.append(("curated", curated[r["target_id"]], r["code"], f"{r.get('model', '?')}#{r.get('sample', 0)}"))
    print(f"{len(jobs)} reference suites", flush=True)
    out = []
    with cf.ProcessPoolExecutor(max_workers=int(os.environ.get("WORKERS", "4"))) as ex:
        for i, r in enumerate(ex.map(one, jobs)):
            out.append(r)
            if (i + 1) % 100 == 0:
                print(f"  {i + 1}/{len(jobs)}", flush=True)
    json.dump(out, open(os.path.join(ROOT, "writeup", "reference_check.json"), "w"), indent=1)
    for group in list(GROUPS) + ["curated"]:
        rows = [r for r in out if r["group"] == group]
        ok = [r for r in rows if r["status"] == "ok"]
        print(group, "suites", len(rows), "status", {s: sum(r["status"] == s for r in rows) for s in sorted({r["status"] for r in rows})},
              "| pass on src/", sum(r["src_pass"] for r in ok), "| pass on the unmutated copy", sum(r["null_pass"] for r in ok),
              "| pass on both", sum(r["src_pass"] and r["null_pass"] for r in ok))
    print("wrote writeup/reference_check.json")


if __name__ == "__main__":
    main()
