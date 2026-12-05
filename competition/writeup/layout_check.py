"""Does a suite behave the same in the grader's pass stage and in its kill stage?

The grader runs the pass stage with the test importing ``src/<Target>.sol`` and the kill stage with a copy of
the test importing ``mut/m<i>/<Target>.sol``. forge 1.8.5 has ``dynamic_test_linking = true`` by default, which
rewrites ``new Target(...)`` into ``vm.deployCode(...)`` for contracts under ``src/`` only. A cheatcode revert
ends the test function, so ``vm.expectRevert(..); new Target(bad args); <more statements>`` stops after the
first deploy in the pass stage and runs to the end in the kill stage. A test whose later statements are wrong
passes on the original and then fails on every mutant copy, whatever the mutation is.

This script regrades the stored final answer of every episode that compiled, in both layouts, with the
UNMUTATED contract in the mutant slot (a "null mutant"):

  A = test imports src/<Target>.sol              (what the pass stage sees)
  B = test imports mut/m0/<Target>.sol, unmutated (what the kill stage would see with no mutation)

For episodes where A and B disagree it also reruns the sampled mutants with per-test accounting.

template/foundry.toml now sets ``dynamic_test_linking = false``. By default this script removes that line from
its workspaces, so it measures the grader as it was when the reported evals were scored. GRADER=fixed keeps the
line and writes a separate file; A and B should then agree everywhere.

  python3 writeup/layout_check.py                # CPU only, no network; writes writeup/layout_check.json
  GRADER=fixed python3 writeup/layout_check.py   # same check on the fixed grader -> writeup/layout_check_fixed.json
  python3 writeup/layout_check.py --limit 8      # smoke test
"""
import concurrent.futures as cf
import glob
import json
import os
import shutil
import subprocess
import sys
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "invariantgym"))
from invariantgym import protocol  # noqa: E402
from invariantgym.grader import TEST_PATH, Target, _forge, _new_workspace, _parse_results, _rewrite_import, static_guard  # noqa: E402

F1 = os.path.join(ROOT, "selfdistill", "fresh_eval")
R2 = os.path.join(ROOT, "selfdistill", "round2", "eval")
TDIRS = {"fresh1": [os.path.join(ROOT, "selfdistill", "fresh", c, "fresh") for c in "ab"],
         "fresh2": [os.path.join(ROOT, "selfdistill", "round2", "fresh", "fresh2")]}
SOURCES = [("base", "fresh1", F1, "base"), ("ck12", "fresh1", F1, "ck12"), ("r2", "fresh1", R2, "fresh1_r2"),
           ("base", "fresh2", R2, "fresh2_base"), ("ck12", "fresh2", R2, "fresh2_ck12"), ("r2", "fresh2", R2, "fresh2_r2")]
MUTANTS = 24
GRADER = os.environ.get("GRADER", "as-scored")
assert GRADER in ("as-scored", "fixed"), GRADER


def workspace():
    wd = _new_workspace(None)
    if GRADER == "as-scored":   # forge's default (true), as in the template the evals were scored with
        cfg = wd / "foundry.toml"
        cfg.write_text("".join(ln for ln in cfg.read_text().splitlines(True) if not ln.startswith("dynamic_test_linking")))
    return wd


def run(test_src, target, sources, with_src_layout):
    """One workspace: optional Gym.t.sol on src/, plus one test copy per entry of ``sources``.
    Returns (results_A or None, [results per source or None if that copy does not compile])."""
    wd = workspace()
    try:
        (wd / "src" / target.file_name).write_text(target.source)
        if with_src_layout:
            (wd / TEST_PATH).write_text(test_src)
        for i, s in enumerate(sources):
            d = wd / "mut" / f"m{i}"
            d.mkdir(parents=True)
            (d / target.file_name).write_text(s)
            (wd / "test" / f"M{i}.t.sol").write_text(_rewrite_import(test_src, target, f"../mut/m{i}/{target.file_name}"))
        p = _forge(["build", "--offline"], wd, 240)
        if p.returncode != 0:
            return "build_failed", None
        p = _forge(["test", "--offline", "--json", "--fuzz-seed", "0x1"], wd, 120)
        res = _parse_results(p.stdout)
        a, b = None, [None] * len(sources)
        for key, tests in res.items():
            st = {n: (s == "Success") for n, (s, _, _) in tests.items()}
            if "test/Gym.t.sol" in key:
                a = {**(a or {}), **st}
            else:
                i = int(key.split("test/M")[1].split(".")[0])
                b[i] = {**(b[i] or {}), **st}
        return a, b
    finally:
        shutil.rmtree(wd, ignore_errors=True)


def one(job):
    model, fset, row, tpath = job
    d = json.load(open(tpath))
    t = Target.from_json(d)
    code = row["code"] or ""
    out = {"model": model, "set": fset, "target_id": row["target_id"], "family": row["family"], "rec_passed": bool(row["passed"]),
           "rec_kill": row["kill_rate"], "uses_new_target": ("new " + t.file_name[:-4] + "(") in code}
    try:
        if static_guard(code, t):
            return {**out, "status": "guard"}
        a, b = run(code, t, [t.source], True)
        if a == "build_failed":
            return {**out, "status": "build_failed"}
        if not a or not b[0]:
            return {**out, "status": "no_tests"}
        a_pass, b_pass = all(a.values()), all(b[0].values())
        out.update(status="ok", a_pass=a_pass, b_pass=b_pass, a_fail=sorted(n for n, ok in a.items() if not ok),
                   b_fail=sorted(n for n, ok in b[0].items() if not ok), n_tests=len(a))
        if a_pass == b_pass:
            return out
        # layouts disagree: rerun the sampled mutants next to a null copy, count per test
        mids = protocol.sample_mutants(t, MUTANTS, zlib.crc32(t.target_id.encode()), d.get("killable"))
        ms = {m["id"]: m["source"] for m in t.mutants}
        srcs = [t.source] + [ms[i] for i in mids]
        _, res = run(code, t, srcs, False)
        if res is None:   # some mutant copy does not compile with this test; do them one by one
            res = [None] * len(srcs)
            for i, s in enumerate(srcs):
                _, r = run(code, t, [s], False)
                res[i] = r[0] if r else None
        null = res[0] or {}
        ok_on_null = {n for n, ok in null.items() if ok}
        any_fail = sum(1 for r in res[1:] if r and not all(r.values()))
        real = sum(1 for r in res[1:] if r and any((not ok) and n in ok_on_null for n, ok in r.items()))
        out.update(n_mutants=len(mids), killed_any_test=any_fail, killed_by_tests_that_pass_on_null=real)
        return out
    except subprocess.TimeoutExpired:
        return {**out, "status": "timeout"}
    except Exception as e:  # keep the batch alive, report the row
        return {**out, "status": "error", "error": repr(e)[:300]}


def main():
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else None
    jobs = []
    for model, fset, d, pre in SOURCES:
        tfile = {os.path.basename(p)[:-5]: p for td in TDIRS[fset] for p in glob.glob(os.path.join(td, "*.json"))}
        for c in "ab":
            for line in open(os.path.join(d, f"{pre}_{c}", "extra.jsonl")):
                r = json.loads(line)
                if r["compiled"]:
                    jobs.append((model, fset, r, tfile[r["target_id"]]))
    if limit:
        jobs = [j for j in jobs if j[2]["target_id"] == "gen_escrow_fsm_9030_e493c1"] + jobs[:limit]
    print(f"{len(jobs)} compiled episodes", flush=True)
    out = []
    with cf.ProcessPoolExecutor(max_workers=int(os.environ.get("WORKERS", "4"))) as ex:
        for i, r in enumerate(ex.map(one, jobs)):
            out.append(r)
            if (i + 1) % 50 == 0:
                print(f"  {i + 1}/{len(jobs)}", flush=True)
    name = "layout_check" + ("_fixed" if GRADER == "fixed" else "") + ("_smoke" if limit else "") + ".json"
    print("grader:", GRADER)
    json.dump(out, open(os.path.join(ROOT, "writeup", name), "w"), indent=1)
    for model in ("base", "ck12", "r2"):
        rows = [r for r in out if r["model"] == model]
        ok = [r for r in rows if r["status"] == "ok"]
        print(model, "rows", len(rows), "status", {s: sum(r["status"] == s for r in rows) for s in sorted({r["status"] for r in rows})},
              "| A pass", sum(r["a_pass"] for r in ok), "| A pass, B fail", sum(r["a_pass"] and not r["b_pass"] for r in ok),
              "| A fail, B pass", sum((not r["a_pass"]) and r["b_pass"] for r in ok),
              "| A agrees with recorded pass", sum(r["a_pass"] == r["rec_passed"] for r in ok), "of", len(ok))
    print("wrote writeup/" + name)


if __name__ == "__main__":
    main()
