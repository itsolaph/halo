"""Why do episodes end without a valid suite? Regrades the final test file of every failed episode on the
380 fresh targets (compile and run on the original contract only, no mutants) and buckets the error.

  python3 writeup/failure_modes.py --regrade   # ~15 min on 4 cores, CPU only; writes writeup/failure_modes.json
  python3 writeup/failure_modes.py             # re-bucket the stored forge output, instant

Only the last turn's code is stored in the eval rows, so this describes where an episode ends up after its
repair turns, not what the first attempt looked like.
"""
import collections
import concurrent.futures as cf
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "invariantgym"))
from invariantgym.grader import Target, grade  # noqa: E402

F1 = os.path.join(ROOT, "selfdistill", "fresh_eval")
R2 = os.path.join(ROOT, "selfdistill", "round2", "eval")
TARGET_DIRS = [os.path.join(ROOT, "selfdistill", "fresh", "a", "fresh"), os.path.join(ROOT, "selfdistill", "fresh", "b", "fresh"),
               os.path.join(ROOT, "selfdistill", "round2", "fresh", "fresh2")]
SOURCES = {"base": [(F1, "base"), (R2, "fresh2_base")], "ck12": [(F1, "ck12"), (R2, "fresh2_ck12")]}

# Compile failures are bucketed by the solc error code of the first error, test failures by the first
# failing test line. An earlier version matched keywords anywhere in the feedback, and the grader's own
# header ("fix the test (bounds, setup, expected values)") landed 91 episodes in a made-up "setUp failed"
# bucket, so the header is stripped and only forge/solc output is read.
COMPILE_CODES = {
    "9322": "call matches no overload (wrong argument types)",
    "4487": "call matches several overloads (bare literals passed to bound/assertEq)",
    "6160": "wrong number of arguments",
    "9456": "redefines a forge-std helper without override",
    "9582": "member not found on the contract or type",
    "7576": "undeclared identifier",
    "9640": "explicit type conversion not allowed",
    "9574": "implicit type conversion not allowed",
    "7407": "implicit type conversion not allowed",
    "2314": "syntax error", "3546": "syntax error", "6933": "syntax error",
}
HEADER = "These tests FAIL on the original"


def compile_kind(text):
    m = re.search(r"Error \((\d+)\)", text)
    return COMPILE_CODES.get(m.group(1), "other compile error") if m else "other compile error"


def pass_kind(text):
    m = re.search(r"\[FAIL[^\]]*\]\s*(\w+)\([^)]*\):?\s*([^\n]*)", text)
    if not m:
        return "other"
    name, reason = m.group(1), m.group(2).strip()
    low = reason.lower()
    if "did not revert" in low:
        return "expected a revert that did not happen"
    if "!= expected error" in low:
        return "expected the wrong revert reason"
    if "0x11" in low or "arithmetic" in low:
        return "overflow or underflow in the test's own arithmetic"
    if "assertion" in low or "!=" in low or " < " in low or " > " in low or "0x01" in low:
        return "assertion on a wrong expected value"
    if "outofgas" in low or "out of gas" in low:
        return "ran out of gas"
    if name.startswith("invariant"):
        return "invariant broken during the fuzz run"
    return "contract reverted where the test expected success"


def one(job):
    model, row, tpath = job
    target = Target.from_json(json.load(open(tpath)))
    res = grade(row["code"] or "", target, mutant_ids=[])
    stage = res.stage
    if stage == "graded":
        kind = "passes on regrade"
    elif stage == "guard":
        kind = "rejected by the static guard"
    elif stage == "compile":
        kind = compile_kind(res.feedback)
    elif stage == "pass":
        kind = pass_kind(res.feedback)
    else:
        kind = stage
    return {"model": model, "target_id": row["target_id"], "family": row["family"], "recorded_compiled": bool(row["compiled"]),
            "regrade_stage": stage, "kind": kind, "feedback": (res.feedback or "")[:700]}


def summarise(out):
    summary = {}
    for model in SOURCES:
        rows = [r for r in out if r["model"] == model]
        for r in rows:
            if r["regrade_stage"] == "compile":
                r["kind"] = compile_kind(r["feedback"])
            elif r["regrade_stage"] == "pass":
                r["kind"] = pass_kind(r["feedback"])
        agree = sum((r["regrade_stage"] != "compile") == r["recorded_compiled"] for r in rows)
        summary[model] = {
            "failed_episodes": len(rows), "regrade_agrees_with_recorded_compile_flag": agree,
            "never_compiles": dict(collections.Counter(r["kind"] for r in rows if r["regrade_stage"] == "compile").most_common()),
            "fails_on_original": dict(collections.Counter(r["kind"] for r in rows if r["regrade_stage"] == "pass").most_common()),
            "other_stage": dict(collections.Counter(r["kind"] for r in rows if r["regrade_stage"] not in ("compile", "pass")).most_common()),
        }
        print(model, json.dumps(summary[model], indent=1))
    json.dump({"summary": summary, "rows": out}, open(os.path.join(ROOT, "writeup", "failure_modes.json"), "w"), indent=1)
    print("wrote writeup/failure_modes.json")


def main():
    cached = os.path.join(ROOT, "writeup", "failure_modes.json")
    if "--regrade" not in sys.argv and os.path.exists(cached):
        # re-bucket the stored forge output; pass --regrade to run forge again
        return summarise(json.load(open(cached))["rows"])
    tfile = {}
    for d in TARGET_DIRS:
        for p in glob.glob(os.path.join(d, "*.json")):
            tfile.setdefault(os.path.basename(p)[:-5], p)
    jobs, missing = [], 0
    for model, srcs in SOURCES.items():
        for d, pre in srcs:
            for c in ("a", "b"):
                for line in open(os.path.join(d, f"{pre}_{c}", "extra.jsonl")):
                    r = json.loads(line)
                    if r["passed"]:
                        continue
                    if r["target_id"] not in tfile:
                        missing += 1
                        continue
                    jobs.append((model, r, tfile[r["target_id"]]))
    print(f"{len(jobs)} failed episodes to regrade, {missing} without a local target file", flush=True)
    out = []
    with cf.ProcessPoolExecutor(max_workers=int(os.environ.get("WORKERS", "4"))) as ex:
        for i, r in enumerate(ex.map(one, jobs)):
            out.append(r)
            if (i + 1) % 50 == 0:
                print(f"  {i + 1}/{len(jobs)}", flush=True)
    summarise(out)


if __name__ == "__main__":
    main()
