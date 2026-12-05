"""General-capability check, larger than the --general drift probe in halo_eval.

Four categories, the ones the judges name (instruction following, knowledge, math, tool use):
  ifeval  all 541 IFEval prompts, scored with lm-eval's IFEval checker (prompt-level strict and loose)
  gsm8k   N GSM8K test items (fixed sample, seed 7), exact final number
  mmlu    N MMLU test items (fixed sample, seed 7), letter match
  bfcl    BFCL v3 "simple" (400 single-call items). The model gets the function schema and must answer
          with one JSON call {"name": ..., "arguments": {...}}; a call counts if the name matches and every
          argument is one of BFCL's accepted values (required ones present, no unknown ones). This is a
          JSON-prompt version of BFCL's AST check, not the official harness.

Greedy decoding, thinking off (same Client as the task eval); IGYM_THINKING=1 with --max-tokens 16384 turns it on. Needs: datasets, lm_eval[ifeval], langdetect,
immutabledict, nltk, huggingface_hub.

  python -m invariantgym.general_check --model tuned --base-url http://127.0.0.1:8000/v1 --out OUT
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import random
import re
import time
from pathlib import Path

from .halo_eval import Client


def _num(s):
    try:
        return float(str(s).replace(",", "").rstrip("."))
    except ValueError:
        return None


def run_gsm8k(client, n, workers):
    from datasets import load_dataset
    ds = load_dataset("openai/gsm8k", "main", split="test")
    idx = random.Random(7).sample(range(len(ds)), min(n, len(ds)))

    def one(i):
        x = ds[i]
        a = client.chat([{"role": "user", "content": x["question"] + "\nGive the final answer as a number on the last "
                          "line, formatted as 'Answer: <number>'."}], 4096, 0.0, 42)
        nums = re.findall(r"-?\d[\d,]*\.?\d*", a.split("Answer:")[-1] if "Answer:" in a else a)
        gold = _num(x["answer"].split("####")[-1].strip())
        return {"i": i, "ok": bool(nums) and _num(nums[-1]) == gold}

    with cf.ThreadPoolExecutor(workers) as ex:
        return list(ex.map(one, idx))


def run_mmlu(client, n, workers):
    from datasets import load_dataset
    ds = load_dataset("cais/mmlu", "all", split="test")
    idx = random.Random(7).sample(range(len(ds)), min(n, len(ds)))

    def one(i):
        x = ds[i]
        opts = "\n".join(f"{l}. {c}" for l, c in zip("ABCD", x["choices"]))
        a = client.chat([{"role": "user", "content": f"{x['question']}\n{opts}\nReply with only the letter of the "
                          "correct option."}], 2048, 0.0, 42)
        m = re.search(r"\b([ABCD])\b", a.strip())
        return {"i": i, "subject": x["subject"], "ok": bool(m) and "ABCD".index(m.group(1)) == x["answer"]}

    with cf.ThreadPoolExecutor(workers) as ex:
        return list(ex.map(one, idx))


def run_ifeval(client, n, workers):
    from datasets import load_dataset
    from lm_eval.tasks.ifeval.utils import process_results
    ds = load_dataset("google/IFEval", split="train")
    docs = [ds[i] for i in range(len(ds))][: n or None]

    def one(d):
        a = client.chat([{"role": "user", "content": d["prompt"]}], 4096, 0.0, 42)
        doc = dict(d, kwargs=[{k: v for k, v in kw.items() if v is not None} for kw in d["kwargs"]])
        r = process_results(doc, [a])
        return {"key": d["key"], "strict": r["prompt_level_strict_acc"], "loose": r["prompt_level_loose_acc"],
                "inst_strict": r["inst_level_strict_acc"]}

    with cf.ThreadPoolExecutor(workers) as ex:
        return list(ex.map(one, docs))


def _match(v, allowed):
    for a in allowed:
        if isinstance(a, str) and isinstance(v, str):
            if a.strip().lower() == v.strip().lower():
                return True
        elif isinstance(a, bool) or isinstance(v, bool):
            if a is v or a == v:
                return True
        elif isinstance(a, (int, float)) and isinstance(v, (int, float)):
            if float(a) == float(v):
                return True
        elif isinstance(a, list) and isinstance(v, list):
            if len(a) == len(v) and all(_match(x, [y]) for x, y in zip(v, a)):
                return True
        elif isinstance(a, dict) and isinstance(v, dict):
            if set(a) == set(v) and all(_match(v[k], a[k] if isinstance(a[k], list) else [a[k]]) for k in a):
                return True
        elif a == v:
            return True
    return False


def bfcl_correct(call, func, truth) -> bool:
    if not isinstance(call, dict):
        return False
    name, args = call.get("name"), call.get("arguments")
    if not isinstance(args, dict) or name not in truth:
        return False
    allowed = truth[name]
    required = set(func.get("parameters", {}).get("required", []))
    for k, v in args.items():
        if k not in allowed or not _match(v, allowed[k]):
            return False
    for k, vals in allowed.items():
        if k not in args and (k in required or "" not in vals):
            return False
    return True


def _first_json(text):
    text = re.sub(r"```(?:json)?", "", text)
    i = text.find("{")
    while i != -1:
        depth = 0
        for j in range(i, len(text)):
            depth += {"{": 1, "}": -1}.get(text[j], 0)
            if depth == 0:
                try:
                    return json.loads(text[i:j + 1])
                except json.JSONDecodeError:
                    break
        i = text.find("{", i + 1)
    return None


def run_bfcl(client, n, workers):
    from huggingface_hub import hf_hub_download
    repo = "gorilla-llm/Berkeley-Function-Calling-Leaderboard"
    q = [json.loads(x) for x in open(hf_hub_download(repo, "BFCL_v3_simple.json", repo_type="dataset"))]
    gt = {d["id"]: d["ground_truth"][0] for d in
          (json.loads(x) for x in open(hf_hub_download(repo, "possible_answer/BFCL_v3_simple.json",
                                                       repo_type="dataset")))}
    q = q[: n or None]

    def one(d):
        func = d["function"][0]
        user = d["question"][0][-1]["content"]
        prompt = (f"You can call this function:\n{json.dumps(func)}\n\nUser request: {user}\n\n"
                  'Reply with only one JSON object of the form {"name": "<function name>", "arguments": {...}}.')
        a = client.chat([{"role": "user", "content": prompt}], 1024, 0.0, 42)
        call = _first_json(a)
        return {"id": d["id"], "ok": bfcl_correct(call, func, gt[d["id"]]), "parsed": call is not None}

    with cf.ThreadPoolExecutor(workers) as ex:
        return list(ex.map(one, q))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", required=True)
    ap.add_argument("--label", default="")
    ap.add_argument("--base-url", default="http://127.0.0.1:8000/v1")
    ap.add_argument("--key", default="")
    ap.add_argument("--gsm8k", type=int, default=500)
    ap.add_argument("--mmlu", type=int, default=500)
    ap.add_argument("--ifeval", type=int, default=0, help="0 = all 541")
    ap.add_argument("--bfcl", type=int, default=0, help="0 = all 400")
    ap.add_argument("--only", default="ifeval,gsm8k,mmlu,bfcl")
    ap.add_argument("--workers", type=int, default=32)
    ap.add_argument("--max-tokens", type=int, default=0, help="override every per-item token budget (thinking on)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    client = Client(a.base_url, a.model, a.key)
    if a.max_tokens:
        chat = client.chat
        client.chat = lambda m, _n, temp, seed: chat(m, a.max_tokens, temp, seed)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    summary = {"model": a.model, "label": a.label or a.model, "decoding": "greedy, thinking " + ("on" if os.environ.get("IGYM_THINKING") == "1" else "off"),
               "max_tokens_override": a.max_tokens}
    t0 = time.time()
    for name in a.only.split(","):
        client.stats.clear()
        rows = {"gsm8k": lambda: run_gsm8k(client, a.gsm8k, a.workers),
                "mmlu": lambda: run_mmlu(client, a.mmlu, a.workers),
                "ifeval": lambda: run_ifeval(client, a.ifeval, a.workers),
                "bfcl": lambda: run_bfcl(client, a.bfcl, a.workers)}[name]()
        (out / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        if name == "ifeval":
            summary[name] = {"n": len(rows), "prompt_strict": sum(r["strict"] for r in rows) / len(rows),
                             "prompt_loose": sum(r["loose"] for r in rows) / len(rows)}
        else:
            summary[name] = {"n": len(rows), "acc": sum(r["ok"] for r in rows) / len(rows)}
        summary[name]["calls"] = dict(client.stats)
        print(name, json.dumps(summary[name]), flush=True)
    summary["secs"] = round(time.time() - t0)
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
