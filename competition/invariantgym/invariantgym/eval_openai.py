"""Evaluate any OpenAI-compatible model on InvariantGym targets with the same multi-turn protocol as training.

python -m invariantgym.eval_openai --targets targets/heldout --model google/gemma-4-26b-a4b-it \
    --base-url https://openrouter.ai/api/v1 --samples 2 --out results/base_gemma.jsonl

Writes one JSON line per (target, sample) and prints the aggregate table.
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import statistics
import time
import urllib.request
import zlib
from pathlib import Path

from . import protocol
from .grader import Target, extract_solidity, grade


def chat(base_url: str, key: str, model: str, messages: list[dict], max_tokens: int, temperature: float,
         extra: dict | None = None, retries: int = 6) -> str:
    body = {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature, **(extra or {})}
    err = None
    for i in range(retries):
        try:
            req = urllib.request.Request(base_url.rstrip("/") + "/chat/completions", json.dumps(body).encode(),
                                         {"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
            r = json.load(urllib.request.urlopen(req, timeout=600))
            return r["choices"][0]["message"].get("content") or ""
        except Exception as e:  # noqa: BLE001 - network flake, retried
            err = e
            time.sleep(min(180, 5 * 2 ** i))  # covers rate limits and a prepaid balance refilling
    raise RuntimeError(f"chat failed: {err}")


def run_episode(target: Target, killable, args, sample: int, key: str) -> dict:
    mutant_ids = protocol.sample_mutants(target, None if args.all_mutants else args.mutants,
                                         zlib.crc32(target.target_id.encode()), killable)
    msgs = [{"role": "system", "content": protocol.SYSTEM_PROMPT},
            {"role": "user", "content": protocol.user_prompt(target)}]
    stages, res, code = [], None, None
    t0 = time.time()
    for turn in range(args.max_turns):
        reply = chat(args.base_url, key, args.model, msgs, args.max_tokens, args.temperature)
        msgs.append({"role": "assistant", "content": reply})
        c = extract_solidity(reply)
        r = grade(c, target, mutant_ids) if c else None
        stages.append(r.stage if r else "no_code")
        if r is not None:
            res, code = r, c
        if r is not None and r.passed_original:
            break
        msgs.append({"role": "user", "content": protocol.repair_prompt(r)})
    objective, shaping = protocol.shaped_reward(res, len(stages))
    return {"target_id": target.target_id, "family": target.family, "sample": sample, "model": args.model,
            "stages": stages, "final_stage": res.stage if res else "no_code",
            "compiled": bool(res and res.compiled), "passed": bool(res and res.passed_original),
            "kill_rate": res.kill_rate if res and res.passed_original else 0.0,
            "killed": len(res.killed) if res else 0, "graded": len(mutant_ids),
            "killed_ids": list(res.killed) if res and res.passed_original else [],
            "first_turn_stage": stages[0] if stages else None,
            "reward": objective + sum(shaping.values()), "secs": round(time.time() - t0, 1),
            "code": code, "feedback": res.feedback[:1500] if res else None,
            **({"messages": msgs} if getattr(args, "save_messages", False) else {})}


def summarize(rows: list[dict]) -> dict:
    n = len(rows)
    if not n:
        return {}
    return {"episodes": n,
            "first_try_compile": sum(r["first_turn_stage"] in ("pass", "graded") for r in rows) / n,
            "first_try_pass": sum(r["first_turn_stage"] == "graded" for r in rows) / n,
            "compile": sum(r["compiled"] for r in rows) / n,
            "pass": sum(r["passed"] for r in rows) / n,
            "kill_rate_all": statistics.mean(r["kill_rate"] for r in rows),
            "kill_rate_if_pass": statistics.mean([r["kill_rate"] for r in rows if r["passed"]] or [0.0]),
            "mean_reward": statistics.mean(r["reward"] for r in rows)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--targets", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--base-url", default="https://openrouter.ai/api/v1")
    ap.add_argument("--key-env", default="OPENROUTER_API_KEY")
    ap.add_argument("--samples", type=int, default=1)
    ap.add_argument("--max-turns", type=int, default=3)
    ap.add_argument("--max-tokens", type=int, default=24000)
    ap.add_argument("--temperature", type=float, default=0.7)
    ap.add_argument("--mutants", type=int, default=24)
    ap.add_argument("--all-mutants", action="store_true")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--only", default="")
    ap.add_argument("--ignore-killable", action="store_true", help="grade every mutant (calibration runs)")
    ap.add_argument("--save-messages", action="store_true", help="keep the full chat (teacher distillation)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    key = os.environ.get(a.key_env) or ""
    if not key and Path(".env").exists():
        for line in open(".env"):
            if line.startswith(a.key_env + "="):
                key = line.split("=", 1)[1].strip().strip('"')
    files = sorted(p for t in a.targets.split(",") for p in Path(t).rglob("*.json"))
    if a.only:
        keep = set(a.only.split(","))
        files = [f for f in files if f.stem in keep]
    if a.limit:
        files = files[:a.limit]
    targets = []
    for f in files:
        d = json.loads(f.read_text())
        targets.append((Target.from_json(d), None if a.ignore_killable else d.get("killable")))
    jobs = [(t, k, s) for t, k in targets for s in range(a.samples)]
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    with cf.ThreadPoolExecutor(a.jobs) as ex, out.open("w") as fh:
        futs = [ex.submit(run_episode, t, k, a, s, key) for t, k, s in jobs]
        for fu in cf.as_completed(futs):
            try:
                r = fu.result()
            except Exception as e:  # noqa: BLE001
                print("episode error:", e)
                continue
            rows.append(r)
            fh.write(json.dumps(r) + "\n")
            fh.flush()
            print(f"{r['target_id']:40s} s{r['sample']} {'/'.join(r['stages']):30s} kill={r['kill_rate']:.2f} "
                  f"({r['killed']}/{r['graded']}) {r['secs']}s", flush=True)
    s = summarize(rows)
    print(json.dumps({"model": a.model, **s}, indent=1))
    (out.with_suffix(".summary.json")).write_text(json.dumps({"model": a.model, **s}, indent=1))


if __name__ == "__main__":
    main()
