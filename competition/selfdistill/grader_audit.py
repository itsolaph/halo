"""Grader audit on stored fresh-eval suites (Stage A, 5 Dec). Local, no model calls.

For a fixed random sample of PASSING suites (ck12 and base) from the 380-contract fresh eval:
  1. regrade      same mutants as the eval -> same stage and same killed count? (grader determinism)
  2. null mutants three "mutants" that are byte copies of the original contract -> must give 0 kills
                  (a kill there would mean kills come from the harness, not from the injected bug)
  3. kill reasons for every kill in the regrade, the forge status/reason of the failing test, to show kills are
                  test failures (assertion / revert / invariant) and not build errors or timeouts
Plus two hand-written hollow suites (always-true test, test that only deploys) per sampled contract family.

  nice -n 19 python3 selfdistill/grader_audit.py [--n 30] [--jobs 4]
"""
import argparse
import collections
import concurrent.futures as cf
import json
import random
import re
import shutil
import subprocess
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / "invariantgym"
sys.path.insert(0, str(ROOT))
from invariantgym import grader, protocol  # noqa: E402
from invariantgym.grader import Target, grade  # noqa: E402

TDIRS = [HERE / "fresh/a/fresh", HERE / "fresh/b/fresh", HERE / "round2/fresh/fresh2"]
ROWS = {"ck12": [HERE / "fresh_eval/ck12_a/extra.jsonl", HERE / "fresh_eval/ck12_b/extra.jsonl",
                 HERE / "round2/eval/fresh2_ck12_a/extra.jsonl", HERE / "round2/eval/fresh2_ck12_b/extra.jsonl"],
        "base": [HERE / "fresh_eval/base_a/extra.jsonl", HERE / "fresh_eval/base_b/extra.jsonl",
                 HERE / "round2/eval/fresh2_base_a/extra.jsonl", HERE / "round2/eval/fresh2_base_b/extra.jsonl"]}


def target(tid):
    for d in TDIRS:
        p = d / f"{tid}.json"
        if p.exists():
            return json.loads(p.read_text())
    raise FileNotFoundError(tid)


def kill_reasons(code, t, mids):
    """Regrade keeping the workdir, then read every failing test's status and reason per mutant copy."""
    wd = HERE / "audit_wd" / f"{t.target_id}_{zlib.crc32(code.encode())}"
    shutil.rmtree(wd, ignore_errors=True)
    wd.mkdir(parents=True)
    r = grade(code, t, mids, workdir=wd, keep=True)
    reasons = collections.Counter()
    if r.stage == "graded" and r.killed and not r.secs.get("fallback"):
        real = next(p for p in wd.iterdir() if p.is_dir()) if not (wd / "foundry.toml").exists() else wd
        p = subprocess.run([grader.FORGE, "test", "--offline", "--json", "--fuzz-seed", "0x1"], cwd=real,
                           capture_output=True, text=True, timeout=300)
        res = grader._parse_results(p.stdout)
        for key, tests in res.items():
            if re.search(r"test/M\d+\.t\.sol", key):
                for status, reason, _ in tests.values():
                    if status != "Success":
                        rs = (reason or "").lower()
                        kind = ("invariant/assert" if ("assert" in rs or "invariant" in rs or "!=" in rs or "==" in rs)
                                else "revert" if "revert" in rs or "panic" in rs or "error" in rs
                                else "outofgas" if "gas" in rs else "other:" + rs[:40])
                        reasons[kind] += 1
    shutil.rmtree(wd, ignore_errors=True)
    return r, reasons


def one(item):
    model, row = item
    d = target(row["target_id"])
    t = Target.from_json(d)
    mids = protocol.sample_mutants(t, 24, zlib.crc32(t.target_id.encode()), d.get("killable"))
    r, reasons = kill_reasons(row["code"], t, mids)
    regrade_kills = len(r.killed) if r.passed_original else 0
    # null mutants: copies of the original source under mutant ids
    tn = Target.from_json(dict(d, mutants=[{"id": f"null{i}", "source": d["source"]} for i in range(3)]))
    rn = grade(row["code"], tn, None)
    return {"model": model, "target_id": row["target_id"], "eval_killed": int(row["killed"]),
            "regrade_stage": r.stage, "regrade_killed": regrade_kills, "null_stage": rn.stage,
            "null_killed": len(rn.killed), "reasons": dict(reasons), "fallback": bool(r.secs.get("fallback"))}


HOLLOW = {
    "always_true": 'import {Test} from "forge-std/Test.sol";\nimport "@IMP@";\ncontract H is Test {\n'
                   '  function test_nothing() public { uint256 x = 1; assertEq(x, 1); }\n}\n',
    "deploy_only": 'import {Test} from "forge-std/Test.sol";\nimport "@IMP@";\ncontract H is Test {\n'
                   '  @C@ c;\n  function setUp() public { c = new @C@(@ARGS@); }\n'
                   '  function test_deploys() public view { assertTrue(address(c) != address(0)); }\n}\n',
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30, help="passing suites per model")
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args()
    rng = random.Random(20261205)
    items = []
    for model, files in ROWS.items():
        rows = [r for f in files for r in map(json.loads, open(f)) if r["passed"] and r.get("code")]
        items += [(model, r) for r in rng.sample(rows, min(a.n, len(rows)))]
    out = []
    with cf.ThreadPoolExecutor(a.jobs) as ex:
        for res in ex.map(one, items):
            out.append(res)
            print(json.dumps(res), flush=True)
    (HERE / "grader_audit.jsonl").write_text("".join(json.dumps(r) + "\n" for r in out))

    # hollow suites on one contract per family (only contracts with a no-arg constructor)
    hollow = []
    seen = set()
    for d_ in TDIRS:
        for p in sorted(d_.glob("*.json")):
            d = json.loads(p.read_text())
            if d["family"] in seen:
                continue
            t = Target.from_json(d)
            names = re.findall(r"\bcontract\s+(\w+)", d["source"])
            if not names or re.search(r"constructor\s*\([^)]+\)", d["source"]):
                continue
            seen.add(d["family"])
            mids = protocol.sample_mutants(t, 24, zlib.crc32(t.target_id.encode()), d.get("killable"))
            for name, src in HOLLOW.items():
                s = src.replace("@IMP@", t.import_path).replace("@C@", names[-1]).replace("@ARGS@", "")
                r = grade("// SPDX-License-Identifier: MIT\npragma solidity ^0.8.20;\n" + s, t, mids)
                hollow.append({"family": d["family"], "suite": name, "stage": r.stage,
                               "killed": len(r.killed), "graded": len(mids), "feedback": (r.feedback or "")[:120]})
                print(json.dumps(hollow[-1]), flush=True)
    (HERE / "grader_audit_hollow.jsonl").write_text("".join(json.dumps(r) + "\n" for r in hollow))

    print("\nSUMMARY")
    for model in ROWS:
        rs = [r for r in out if r["model"] == model]
        same = sum(r["regrade_stage"] == "graded" and r["regrade_killed"] == r["eval_killed"] for r in rs)
        null = sum(r["null_killed"] for r in rs)
        reasons = collections.Counter()
        for r in rs:
            reasons.update(r["reasons"])
        print(f"{model}: n={len(rs)} regrade identical {same}/{len(rs)}; null-mutant kills {null} "
              f"(over {3 * len(rs)} null copies); fallback {sum(r['fallback'] for r in rs)}; kill reasons {dict(reasons)}")
    for h in hollow:
        print(f"hollow {h['family']:18s} {h['suite']:12s} stage={h['stage']} killed {h['killed']}/{h['graded']}")


if __name__ == "__main__":
    main()
