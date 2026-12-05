"""Stage C numbers (plan: selfdistill/PREREG_stageC.md). Reads the job outputs under selfdistill/stageC/ and the
pre-registered base/ck12 rows; writes writeup/stageC.json.

  python3 writeup/stageC.py
"""
import json
import os
import sys

import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location("wnumbers", os.path.join(os.path.dirname(os.path.abspath(__file__)), "numbers.py"))
_w = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_w)
F1, R2, ROOT, funnel, load, mean, paired = _w.F1, _w.R2, _w.ROOT, _w.funnel, _w.load, _w.mean, _w.paired

SC = os.path.join(ROOT, "selfdistill", "stageC")
TASK = os.path.join(SC, "stageC_task_4cd47d2")
GEN = os.path.join(SC, "stageC_general_4cd47d2")


def chunks(d, pre, tag):
    out = {}
    for c in ("a", "b"):
        for r in load(os.path.join(d, f"{pre}_{c}", "extra.jsonl")):
            out.setdefault(f"{tag}{c}/{r['target_id']}" if tag == "1/" else f"{tag}{r['target_id']}", []).append(r)
    return out


def short(f):
    return {k: (round(100 * v, 1) if isinstance(v, float) and k not in ("mean_turns", "mean_secs") else v)
            for k, v in f.items() if k in ("targets", "episodes", "kill", "valid", "compile", "first_turn_valid",
                                           "kill_if_valid", "outcome")}


def rnd(p):
    return {k: (round(v, 1) if k.endswith("_pp") else round(v, 4) if k == "p" else v) for k, v in p.items()}


def main():
    N = {}
    # C1: prompted base on the 380 fresh contracts, paired with the pre-registered rows
    fresh = {"base": {**chunks(F1, "base", "1/"), **chunks(R2, "fresh2_base", "2/")},
             "ck12": {**chunks(F1, "ck12", "1/"), **chunks(R2, "fresh2_ck12", "2/")},
             "prompted": {**chunks(TASK, "fresh1_prompted", "1/"), **chunks(TASK, "fresh2_prompted", "2/")}}
    N["C1_funnel"] = {m: short(funnel(T)) for m, T in fresh.items()}
    N["C1_pairs"] = {"prompted_minus_base": rnd(paired(fresh["prompted"], fresh["base"])),
                     "ck12_minus_prompted": rnd(paired(fresh["ck12"], fresh["prompted"])),
                     "ck12_minus_base": rnd(paired(fresh["ck12"], fresh["base"])),
                     "valid_ck12_minus_prompted": rnd(paired(fresh["ck12"], fresh["prompted"],
                                                             f=lambda r: float(bool(r["passed"]))))}
    # C1b: ck12 with the same added prompt (addendum 2)
    STACK = os.path.join(SC, "stageC_stack_e064805")
    if os.path.isdir(STACK):
        fresh["ck12prompted"] = {**chunks(STACK, "fresh1_ck12prompted", "1/"),
                                 **chunks(STACK, "fresh2_ck12prompted", "2/")}
        N["C1b_funnel"] = short(funnel(fresh["ck12prompted"]))
        N["C1b_pairs"] = {"ck12prompted_minus_prompted": rnd(paired(fresh["ck12prompted"], fresh["prompted"])),
                          "ck12prompted_minus_ck12": rnd(paired(fresh["ck12prompted"], fresh["ck12"])),
                          "ck12prompted_minus_base": rnd(paired(fresh["ck12prompted"], fresh["base"]))}
    # C2: transfer set, three decoding seeds
    tr = {}
    for arm in ("base", "ck12", "prompted"):
        T = {}
        for s in (0, 1, 2):
            for r in load(os.path.join(TASK, f"transfer_{arm}_s{s}", "extra.jsonl")):
                T.setdefault(r["target_id"], []).append(r)
        tr[arm] = T
    N["C2_funnel"] = {m: short(funnel(T)) for m, T in tr.items()}
    N["C2_pairs"] = {"ck12_minus_base": rnd(paired(tr["ck12"], tr["base"])),
                     "ck12_minus_prompted": rnd(paired(tr["ck12"], tr["prompted"])),
                     "prompted_minus_base": rnd(paired(tr["prompted"], tr["base"])),
                     "valid_ck12_minus_base": rnd(paired(tr["ck12"], tr["base"], f=lambda r: float(bool(r["passed"])))),
                     "compile_ck12_minus_base": rnd(paired(tr["ck12"], tr["base"],
                                                           f=lambda r: float(bool(r["compiled"]))))}
    # C3: general ability
    g = {}
    for run in ("mmlu_full", "think"):
        for m in ("base", "ck12"):
            g[f"{run}_{m}"] = json.load(open(os.path.join(GEN, f"{run}_{m}", "summary.json")))
    N["C3_summaries"] = g

    def flips(run, bench):
        def rows(m):
            out = {}
            for r in load(os.path.join(GEN, f"{run}_{m}", f"{bench}.jsonl")):
                k = r.get("id", r.get("i", r.get("key")))
                out[k] = bool(r["strict"] if "strict" in r else r["ok"])   # IFEval: prompt-level strict
            return out
        a, b = rows("base"), rows("ck12")
        ks = set(a) & set(b)
        lost = sum(a[k] and not b[k] for k in ks)
        won = sum(b[k] and not a[k] for k in ks)
        from math import comb
        n, k = lost + won, min(lost, won)
        p = min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n) if n else 1.0
        return {"n": len(ks), "base": round(100 * mean(a[k] for k in ks), 2), "ck12": round(100 * mean(b[k] for k in ks), 2),
                "base_right_ck12_wrong": lost, "ck12_right_base_wrong": won, "sign_p": round(p, 4)}
    try:
        N["C3_flips"] = {"mmlu_full": flips("mmlu_full", "mmlu")}
        for bench in ("ifeval", "gsm8k", "mmlu", "bfcl"):
            N["C3_flips"][f"think_{bench}"] = flips("think", bench)
    except (KeyError, FileNotFoundError) as e:
        N["C3_flips_error"] = repr(e)
    json.dump(N, open(os.path.join(ROOT, "writeup", "stageC.json"), "w"), indent=1)
    print(json.dumps(N, indent=1))


if __name__ == "__main__":
    main()
