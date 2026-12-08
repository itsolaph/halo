"""Score one model on InvariantGym: the command the judges rerun (base vs tuned, same settings, 3 seeds).

Talks to any OpenAI-compatible server (scripts/eval.sh starts vLLM for you). For each target it runs the same
multi-turn protocol as training: write a Foundry invariant suite, get compiler/test feedback, up to 2 repairs.
The grade is objective: the suite must compile and pass on the original contract, then counts the fraction of
24 sampled Gambit mutants it kills (only mutants the generator's reference suite kills). No LLM judge, no API.

    python -m invariantgym.halo_eval --model grpo --label tuned --seed 0 --out results/tuned_s0
    python -m invariantgym.halo_eval --model google/gemma-4-26B-A4B-it --label base --seed 0 --out results/base_s0

Splits (all unseen in training):
    unseen_families  targets/gen/heldout + targets/eval/fresh: 111 targets from the 4 generator families that are
                     never used for training (escrow_fsm, tally_vote, interval_map, fixed_point)
    curated          targets/heldout: 7 hand-written data-structure contracts
    real_bugs        targets/real_bugs: 2 contracts modelled on real-world bug classes
Fresh items of the same kind: --targets DIR after `python -m invariantgym.generate --families
escrow_fsm,tally_vote,interval_map,fixed_point --seeds 7000:7020 --split fresh --out /tmp/fresh`.

Writes <out>/<split>.jsonl (one row per episode) and <out>/summary.json. The headline number is
`kill_rate` on unseen_families: mean fraction of mutants killed per episode, 0 when the suite does not pass.
"""

from __future__ import annotations

import argparse
import collections
import concurrent.futures as cf
import threading
import json
import os
import random
import re
import statistics
import time
import urllib.request
import zlib
from pathlib import Path

from . import protocol
from .grader import Target, extract_solidity, grade

ROOT = Path(__file__).resolve().parent.parent
SPLITS = {
    "unseen_families": ["targets/gen/heldout", "targets/eval/fresh"],
    "curated": ["targets/heldout"],
    "real_bugs": ["targets/real_bugs"],
}
TEMPERATURE, MAX_TOKENS, MAX_TURNS, MUTANTS = 0.6, 16384, 3, 24


class Client:
    def __init__(self, base_url: str, model: str, key: str = ""):
        self.url, self.model, self.key = base_url.rstrip("/") + "/chat/completions", model, key
        # diagnostics: finish reasons, empty answers and request errors (read by general_check)
        self.stats, self._lock = collections.Counter(), threading.Lock()
        self.timeout = int(os.environ.get("IGYM_TIMEOUT", "900"))

    def _count(self, *keys):
        with self._lock:
            self.stats.update(keys)

    def chat(self, messages: list[dict], max_tokens: int, temperature: float, seed: int) -> str:
        # Thinking off for every model: with it on, Gemma 4 spends the 16k budget reasoning and a quarter of
        # first turns end with no code at all (see README, "thinking mode"). IGYM_THINKING=1 turns it back on.
        think = os.environ.get("IGYM_THINKING", "0") == "1"
        body = json.dumps({"model": self.model, "messages": messages, "max_tokens": max_tokens,
                           "temperature": temperature, "seed": seed,
                           "chat_template_kwargs": {"enable_thinking": think}}).encode()
        headers = {"Content-Type": "application/json", **({"Authorization": f"Bearer {self.key}"} if self.key else {})}
        for attempt in range(4):
            try:
                req = urllib.request.Request(self.url, data=body, headers=headers)
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    ch = json.loads(r.read())["choices"][0]
                content = ch["message"].get("content") or ""
                self._count(f"finish_{ch.get('finish_reason')}", *(["empty_content"] if not content.strip() else []))
                return content
            except Exception:  # noqa: BLE001 - server hiccup: retried, then scored as no answer
                self._count("request_error")
                if attempt == 3:
                    self._count("gave_up")
                    return ""
                time.sleep(5 * (attempt + 1))
        return ""


SYSTEM_EXTRA = ""   # --system-extra FILE: appended to the system prompt (the prompted-baseline arm)


def episode(client: Client, path: Path, seed: int) -> dict:
    d = json.loads(path.read_text())
    t = Target.from_json(d)
    mids = protocol.sample_mutants(t, MUTANTS, zlib.crc32(t.target_id.encode()), d.get("killable"))
    msgs = [{"role": "system", "content": protocol.SYSTEM_PROMPT + SYSTEM_EXTRA}, {"role": "user", "content": protocol.user_prompt(t)}]
    stages, res, code, t0 = [], None, None, time.time()
    for turn in range(MAX_TURNS):
        # seed 0/1/2 -> the same decoding seeds as the numbers reported in the writeup
        reply = client.chat(msgs, MAX_TOKENS, TEMPERATURE, 1000 + seed * 17 + turn)
        msgs.append({"role": "assistant", "content": reply})
        c = extract_solidity(reply)
        r = grade(c, t, mids) if c else None
        stages.append(r.stage if r else "no_code")
        if r is not None:
            res, code = r, c
        if r is not None and r.passed_original:
            break
        msgs.append({"role": "user", "content": protocol.repair_prompt(r)})
    passed = bool(res and res.passed_original)
    return {"target_id": t.target_id, "family": t.family, "seed": seed, "stages": stages,
            "compiled": bool(res and res.compiled), "passed": passed,
            "kill_rate": res.kill_rate if passed else 0.0, "killed": len(res.killed) if passed else 0,
            "graded": len(mids), "first_turn_stage": stages[0], "turns": len(stages),
            "secs": round(time.time() - t0, 1), "code": code}


def summarize(rows: list[dict]) -> dict:
    n = len(rows)
    if not n:
        return {"episodes": 0}
    mean = lambda k: sum(r[k] for r in rows) / n  # noqa: E731
    return {"episodes": n,
            "kill_rate": mean("kill_rate"),
            "valid_suite": mean("passed"),
            "compile": mean("compiled"),
            "first_turn_valid": sum(r["first_turn_stage"] == "graded" for r in rows) / n,
            "kill_rate_if_valid": statistics.mean([r["kill_rate"] for r in rows if r["passed"]] or [0.0]),
            "mean_turns": mean("turns")}


def general(client: Client, workers: int) -> dict:
    """Quick drift check (not the judges' set): 100 GSM8K + 100 MMLU test items, fixed sample, greedy."""
    from datasets import load_dataset  # only needed for --general

    rng = random.Random(7)
    gsm = load_dataset("openai/gsm8k", "main", split="test")
    gsm = [gsm[i] for i in rng.sample(range(len(gsm)), 100)]
    mmlu = load_dataset("cais/mmlu", "all", split="test")
    mmlu = [mmlu[i] for i in rng.sample(range(len(mmlu)), 100)]

    def q_gsm(x):
        a = client.chat([{"role": "user", "content": x["question"] + "\nGive the final answer as a number on the last "
                          "line, formatted as 'Answer: <number>'."}], 4096, 0.0, 42)
        nums = re.findall(r"-?\d[\d,]*\.?\d*", a.split("Answer:")[-1] if "Answer:" in a else a)
        gold = x["answer"].split("####")[-1].strip().replace(",", "")
        try:
            return bool(nums) and float(nums[-1].replace(",", "").rstrip(".")) == float(gold)
        except ValueError:
            return False

    def q_mmlu(x):
        opts = "\n".join(f"{l}. {c}" for l, c in zip("ABCD", x["choices"]))
        a = client.chat([{"role": "user", "content": f"{x['question']}\n{opts}\nReply with only the letter of the "
                          "correct option."}], 2048, 0.0, 42)
        m = re.search(r"\b([ABCD])\b", a.strip())
        return bool(m) and "ABCD".index(m.group(1)) == x["answer"]

    with cf.ThreadPoolExecutor(workers) as ex:
        g, m = list(ex.map(q_gsm, gsm)), list(ex.map(q_mmlu, mmlu))
    return {"gsm8k": sum(g) / len(g), "mmlu": sum(m) / len(m), "n": 100}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", required=True, help="model name on the server (base id or LoRA module name)")
    ap.add_argument("--label", default="", help="name in the output, e.g. base or tuned")
    ap.add_argument("--base-url", default="http://127.0.0.1:8000/v1")
    ap.add_argument("--key", default=os.environ.get("IGYM_API_KEY", ""))
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--splits", default="unseen_families,curated,real_bugs")
    ap.add_argument("--targets", default="", help="extra directory of targets, scored as split 'extra'")
    ap.add_argument("--limit", type=int, default=0, help="first N targets per split (smoke test)")
    ap.add_argument("--workers", type=int, default=32)
    ap.add_argument("--general", action="store_true", help="also run the GSM8K/MMLU drift check")
    ap.add_argument("--system-extra", default="", help="file appended to the system prompt (prompted baseline)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    global SYSTEM_EXTRA
    if a.system_extra:
        SYSTEM_EXTRA = "\n\n" + Path(a.system_extra).read_text().strip()

    client = Client(a.base_url, a.model, a.key)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    splits = {s: [ROOT / p for p in SPLITS[s]] for s in a.splits.split(",") if s}
    if a.targets:
        splits["extra"] = [Path(a.targets)]
    summary = {"model": a.model, "label": a.label or a.model, "seed": a.seed, "system_extra": a.system_extra,
               "settings": {"temperature": TEMPERATURE, "max_tokens": MAX_TOKENS, "max_turns": MAX_TURNS,
                            "mutants": MUTANTS}, "splits": {}}
    t0 = time.time()
    for name, dirs in splits.items():
        files = sorted(f for d in dirs for f in Path(d).glob("*.json"))
        if a.limit:
            files = files[:a.limit]
        rows = []
        with cf.ThreadPoolExecutor(a.workers) as ex:
            futs = [ex.submit(episode, client, f, a.seed) for f in files]
            for fu in cf.as_completed(futs):
                r = fu.result()
                rows.append(r)
                print(f"[{name}] {r['target_id']:38s} {'/'.join(r['stages']):24s} kill={r['kill_rate']:.2f}",
                      flush=True)
        rows.sort(key=lambda r: r["target_id"])
        (out / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        summary["splits"][name] = summarize(rows)
    if a.general:
        summary["general"] = general(client, a.workers)
    summary["secs"] = round(time.time() - t0)
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
