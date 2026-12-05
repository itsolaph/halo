"""Checks added after the pre-registered result: the training recipe retrained with three seeds, a larger
general-ability check, and a grader audit. Reads stored rows only, no network.

  python3 writeup/stability.py      # prints the tables, writes writeup/stability.json

Retrain rows: selfdistill/stageA/fresh{1,2}_rs{42,1,2}_{a,b}/extra.jsonl, scored with the same eval code
(d61955a), the same 380 fresh contracts and the same decoding seeds as the base and adapter rows, so every
contract pairs one to one. Intervals and p-values use the same bootstrap and permutation test as numbers.py.
General rows: selfdistill/stageA/general_{base,ck12}/.
Grader audit rows: selfdistill/grader_audit*.jsonl (made by selfdistill/grader_audit.py).
"""
import importlib.util
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("wnumbers", os.path.join(ROOT, "writeup", "numbers.py"))
N = importlib.util.module_from_spec(spec)
spec.loader.exec_module(N)

SD = os.path.join(ROOT, "selfdistill")
A = os.path.join(SD, "stageA")
SRC = {
    "base": [f"{SD}/fresh_eval/base_a", f"{SD}/fresh_eval/base_b",
             f"{SD}/round2/eval/fresh2_base_a", f"{SD}/round2/eval/fresh2_base_b"],
    "adapter": [f"{SD}/fresh_eval/ck12_a", f"{SD}/fresh_eval/ck12_b",
                f"{SD}/round2/eval/fresh2_ck12_a", f"{SD}/round2/eval/fresh2_ck12_b"],
}
for s in (42, 1, 2):
    SRC[f"retrain_s{s}"] = [f"{A}/fresh1_rs{s}_a", f"{A}/fresh1_rs{s}_b", f"{A}/fresh2_rs{s}_a", f"{A}/fresh2_rs{s}_b"]


def rows(dirs):
    # same keys as numbers.py (set and chunk prefix), so the bootstrap resamples in the same order and the
    # adapter row reproduces the reported interval exactly
    out = {}
    for d in dirs:
        s = "1/" if os.path.basename(d).startswith(("fresh1", "base_", "ck12_")) and "round2" not in d else "2/"
        for r in N.load(os.path.join(d, "extra.jsonl")):
            k = f"1/{d[-1]}/{r['target_id']}" if s == "1/" else f"2/{r['target_id']}"
            out.setdefault(k, []).append(r)
    return out


out = {"retrain": {}, "general": {}, "grader_audit": {}}
M = {m: rows(d) for m, d in SRC.items()}
keys = sorted(set.intersection(*[set(T) for T in M.values()]))
assert len(keys) == 380, len(keys)
print(f"{'model':12} kill   pass   vs base")
for m, T in M.items():
    x = {"kill": 100 * N.tmean(T, N.kill), "pass": 100 * N.tmean(T, lambda r: bool(r["passed"]))}
    if m != "base":
        x["vs_base"] = N.paired(T, M["base"], keys=keys)
        x["per_family_vs_base_pp"] = {
            f: 100 * (N.tmean({k: T[k] for k in keys if N.fam(k) == f}, N.kill)
                      - N.tmean({k: M["base"][k] for k in keys if N.fam(k) == f}, N.kill)) for f in N.FAMS}
    out["retrain"][m] = x
    p = x.get("vs_base")
    print(f"{m:12} {x['kill']:5.1f}  {x['pass']:5.1f}  " +
          (f"{p['diff_pp']:+5.1f} (CI {p['ci_lo_pp']:+5.1f} .. {p['ci_hi_pp']:+5.1f}) p={p['p']:.4f}" if p else ""))
re = [out["retrain"][f"retrain_s{s}"]["vs_base"]["diff_pp"] for s in (42, 1, 2)]
out["retrain"]["mean_of_retrains_pp"] = sum(re) / 3
print(f"mean of the three retrains: {sum(re) / 3:+.2f} pp")
for f in N.FAMS:
    print(f"  {f:13}", "  ".join(f"{m}={out['retrain'][m]['per_family_vs_base_pp'][f]:+5.1f}"
                                 for m in M if m != "base"))

print("\ngeneral check (greedy, thinking off)")
for task, key, val in (("ifeval", "key", "strict"), ("gsm8k", "i", "ok"), ("mmlu", "i", "ok"), ("bfcl", "id", "ok")):
    b = {r[key]: bool(r[val]) for r in N.load(f"{A}/general_base/{task}.jsonl")}
    a = {r[key]: bool(r[val]) for r in N.load(f"{A}/general_ck12/{task}.jsonl")}
    up = sum(a[k] and not b[k] for k in b)
    down = sum(b[k] and not a[k] for k in b)
    # exact two-sided sign test on the discordant items
    from math import comb
    n, k = up + down, min(up, down)
    p = min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n) if n else 1.0
    out["general"][task] = {"n": len(b), "base": 100 * N.mean(b.values()), "adapter": 100 * N.mean(a.values()),
                            "adapter_only": up, "base_only": down, "sign_p": p}
    g = out["general"][task]
    print(f"  {task:7} n={g['n']:3}  base {g['base']:5.1f}  adapter {g['adapter']:5.1f}  "
          f"right only for adapter {up:2}, only for base {down:2}, sign test p={p:.3f}")

au = N.load(os.path.join(SD, "grader_audit.jsonl"))
ho = N.load(os.path.join(SD, "grader_audit_hollow.jsonl"))
if au:
    same = [r for r in au if r["regrade_stage"] == "graded" and r["regrade_killed"] == r["eval_killed"]]
    out["grader_audit"] = {"suites": len(au), "regrade_identical": len(same),
                           "differ": [r["target_id"] for r in au if r not in same],
                           "null_mutant_copies": 3 * len(au), "null_mutant_kills": sum(r["null_killed"] for r in au),
                           "hollow_suites": len(ho), "hollow_kills": sum(r["killed"] for r in ho)}
    print("\ngrader audit:", json.dumps(out["grader_audit"]))
json.dump(out, open(os.path.join(ROOT, "writeup", "stability.json"), "w"), indent=1)
