"""Serving cost of the three ways to get the fresh-contract number, from the stored eval rows. Reads only.

For base, base + prompt and the adapter on the same 380 fresh contracts: share of episodes whose first file already
passes, mean turns per episode (each turn is one model call), and the extra system-prompt tokens the prompted
baseline sends on every call (counted with the Gemma 4 tokenizer shipped in the adapter repo).

  python3 competition/writeup/usage_cost.py            # prompt token count needs `tokenizers`; skipped if missing
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stageC as sc  # noqa: E402

ROOT = sc.ROOT


def rows(d):
    return [r for t in d.values() for r in (t if isinstance(t, list) else [t])]


def main():
    fresh = {"base": {**sc.chunks(sc._w.F1, "base", "1/"), **sc.chunks(sc._w.R2, "fresh2_base", "2/")},
             "base + prompt": {**sc.chunks(sc.TASK, "fresh1_prompted", "1/"), **sc.chunks(sc.TASK, "fresh2_prompted", "2/")},
             "adapter": {**sc.chunks(sc._w.F1, "ck12", "1/"), **sc.chunks(sc._w.R2, "fresh2_ck12", "2/")}}
    out = {}
    for m, d in fresh.items():
        rs = rows(d)
        n = len(rs)
        # "graded" means the turn-1 file passed on the original; "pass" is the stage where a compiled file fails there
        first_pass = sum(1 for r in rs if r.get("first_turn_stage") == "graded" or
                         (r.get("stages") and r["stages"][0] == "graded")) / n
        turns = sum(r["turns"] for r in rs) / n
        kill = sum(r["kill_rate"] for r in rs) / n
        out[m] = {"episodes": n, "first_file_passes": round(100 * first_pass, 1), "mean_turns": round(turns, 2),
                  "kill_rate": round(100 * kill, 1)}
    try:
        from tokenizers import Tokenizer
        tok = Tokenizer.from_file(os.path.join(ROOT, "adapter_ck12", "tokenizer.json"))
        p = os.path.join(ROOT, "invariantgym", "prompts", "strong_baseline.md")
        out["prompt_tokens_per_call"] = len(tok.encode(open(p).read()).ids)
    except Exception as e:  # tokenizer not installed or adapter not downloaded
        out["prompt_tokens_per_call"] = f"skipped: {type(e).__name__}"
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
