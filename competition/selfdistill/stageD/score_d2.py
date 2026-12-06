"""Stage D2 analysis, matching PREREG_stageD.md: thinking-on general check at 32,768 max tokens (IFEval + GSM8K).
Computes accuracy per benchmark and model, share of items that hit the token budget, accuracy on finished items,
discordant item counts and exact two-sided sign test, plus the pre-registered 3-point threshold verdict.

Default reads ./stageD_d2 (workspace) or ./d2 (repo); pass --dir to test on Stage C think2.
"""
import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def load_jsonl(path):
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def sign_test(lost, won):
    n = lost + won
    if n == 0:
        return 1.0
    k = min(lost, won)
    return min(1.0, 2.0 * sum(math.comb(n, i) for i in range(k + 1)) / (2 ** n))


def row_map(rows, bench):
    out = {}
    for r in rows:
        k = r["key"] if bench == "ifeval" else r.get("i", r.get("id"))
        ok = bool(r["strict"] if bench == "ifeval" else r["ok"])
        out[k] = ok
    return out


def analyze(base_dir, ck12_dir, benchmarks=("ifeval", "gsm8k")):
    s_base = json.load(open(os.path.join(base_dir, "summary.json")))
    s_ck12 = json.load(open(os.path.join(ck12_dir, "summary.json")))
    out = {
        "max_tokens": s_base.get("max_tokens_override"),
        "decoding": s_base.get("decoding"),
        "benchmarks": {},
    }
    gaps = []
    for bench in benchmarks:
        rb = load_jsonl(os.path.join(base_dir, f"{bench}.jsonl"))
        rc = load_jsonl(os.path.join(ck12_dir, f"{bench}.jsonl"))
        mb = row_map(rb, bench)
        mc = row_map(rc, bench)
        ks = sorted(set(mb) & set(mc))
        n = len(ks)
        acc_b = 100.0 * sum(mb[k] for k in ks) / n
        acc_c = 100.0 * sum(mc[k] for k in ks) / n
        diff_pp = acc_c - acc_b
        gaps.append(abs(diff_pp))
        lost = sum(mb[k] and not mc[k] for k in ks)
        won = sum(mc[k] and not mb[k] for k in ks)
        p = sign_test(lost, won)

        cb = s_base.get(bench, {}).get("calls", {})
        cc = s_ck12.get(bench, {}).get("calls", {})
        len_b = cb.get("finish_length", 0)
        len_c = cc.get("finish_length", 0)
        stop_b = cb.get("finish_stop", n - len_b)
        stop_c = cc.get("finish_stop", n - len_c)
        err_b = sum(v for k, v in cb.items() if k.startswith("err"))
        err_c = sum(v for k, v in cc.items() if k.startswith("err"))

        # Accuracy among items each model finished (finished = finish_stop)
        fin_acc_b = (100.0 * sum(mb[k] for k in ks) / stop_b) if stop_b > 0 else None
        fin_acc_c = (100.0 * sum(mc[k] for k in ks) / stop_c) if stop_c > 0 else None

        out["benchmarks"][bench] = {
            "n": n,
            "base_acc": round(acc_b, 2),
            "ck12_acc": round(acc_c, 2),
            "ck12_minus_base_pp": round(diff_pp, 2),
            "base_hit_budget": len_b,
            "base_hit_budget_pct": round(100.0 * len_b / n, 2),
            "ck12_hit_budget": len_c,
            "ck12_hit_budget_pct": round(100.0 * len_c / n, 2),
            "base_finished_acc": round(fin_acc_b, 2) if fin_acc_b is not None else None,
            "ck12_finished_acc": round(fin_acc_c, 2) if fin_acc_c is not None else None,
            "base_errors": err_b,
            "ck12_errors": err_c,
            "base_right_ck12_wrong": lost,
            "ck12_right_base_wrong": won,
            "sign_p": round(p, 4),
        }
    within_3 = all(abs(out["benchmarks"][b]["ck12_minus_base_pp"]) <= 3.0 for b in benchmarks)
    out["verdict"] = (
        "within_3pp_budget_artefact"
        if within_3
        else "gap_above_3pp_real_accuracy_cost"
    )
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="", help="Folder containing think32k_base & think32k_ck12 (or think2_*)")
    ap.add_argument("--prefix", default="think32k", help="Subdir prefix (think32k or think2)")
    ap.add_argument("--out", default="", help="Optional output JSON path")
    args = ap.parse_args()

    d = args.dir
    if not d:
        for cand in (os.path.join(HERE, "stageD_d2"), os.path.join(HERE, "d2")):
            if os.path.isdir(cand):
                d = cand
                break
    if not d or not os.path.isdir(d):
        print("INCOMPLETE: Stage D2 output directory not found yet.", file=sys.stderr)
        sys.exit(2)

    base_dir = os.path.join(d, f"{args.prefix}_base")
    ck12_dir = os.path.join(d, f"{args.prefix}_ck12")
    for p in (os.path.join(base_dir, "summary.json"), os.path.join(ck12_dir, "summary.json")):
        if not os.path.isfile(p):
            print(f"INCOMPLETE: missing {p}", file=sys.stderr)
            sys.exit(2)

    res = analyze(base_dir, ck12_dir)
    print(json.dumps(res, indent=1))
    if args.out:
        with open(args.out, "w") as f:
            json.dump(res, f, indent=1)
    elif not args.dir:
        with open(os.path.join(HERE, "d2_result.json"), "w") as f:
            json.dump(res, f, indent=1)


if __name__ == "__main__":
    main()
