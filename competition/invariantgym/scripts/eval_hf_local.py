"""Evaluate a local HuggingFace base model (+ optional PEFT LoRA adapter) on InvariantGym splits + Step 4 retention.

Designed to run inside `public.ecr.aws/whitecircle/halo:hopper-1.3.0` on 1x H200 with Foundry (`forge`) on PATH.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
import zlib
from pathlib import Path

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

PKG_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PKG_ROOT))
sys.path.insert(0, str(PKG_ROOT / "scripts"))

from eval_retention import PROBES, score_answers
from invariantgym import protocol
from invariantgym.eval_openai import summarize
from invariantgym.grader import Target, extract_solidity, grade


class LocalGenerator:
    def __init__(self, base_model: str, adapter_dir: str | None, max_new_tokens: int, temperature: float):
        token = os.environ.get("HF_TOKEN")
        self.tok = AutoTokenizer.from_pretrained(adapter_dir or base_model, token=token, trust_remote_code=True)
        if self.tok.pad_token_id is None:
            self.tok.pad_token = self.tok.eos_token
        print(f"Loading base model {base_model} ...", flush=True)
        model = AutoModelForCausalLM.from_pretrained(
            base_model,
            torch_dtype=torch.bfloat16,
            device_map="auto",
            attn_implementation="sdpa",
            token=token,
            trust_remote_code=True,
        )
        if adapter_dir:
            print(f"Loading LoRA adapter {adapter_dir} ...", flush=True)
            model = PeftModel.from_pretrained(model, adapter_dir, token=token)
            model = model.merge_and_unload()
        model.eval()
        self.model = model
        self.max_new_tokens = max_new_tokens
        self.temperature = temperature

    @torch.inference_mode()
    def generate(self, messages: list[dict], max_new_tokens: int | None = None, temperature: float | None = None) -> str:
        prompt = self.tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = self.tok(prompt, return_tensors="pt").to(self.model.device)
        temp = self.temperature if temperature is None else temperature
        kwargs = {
            "max_new_tokens": max_new_tokens or self.max_new_tokens,
            "pad_token_id": self.tok.pad_token_id,
            "eos_token_id": self.tok.eos_token_id,
        }
        if temp > 0:
            kwargs.update({"do_sample": True, "temperature": temp, "top_p": 0.95})
        else:
            kwargs["do_sample"] = False
        out = self.model.generate(**inputs, **kwargs)
        new_tokens = out[0][inputs["input_ids"].shape[1] :]
        return self.tok.decode(new_tokens, skip_special_tokens=True)


def run_split(gen: LocalGenerator, target_files: list[Path], out_jsonl: Path, model_label: str,
              samples: int, max_turns: int, mutants: int) -> dict:
    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    with out_jsonl.open("w", encoding="utf-8") as fh:
        for f in target_files:
            d = json.loads(f.read_text(encoding="utf-8"))
            target = Target.from_json(d)
            killable = d.get("killable")
            mutant_ids = protocol.sample_mutants(target, mutants, zlib.crc32(target.target_id.encode()), killable)
            for s in range(samples):
                msgs = [
                    {"role": "system", "content": protocol.SYSTEM_PROMPT},
                    {"role": "user", "content": protocol.user_prompt(target)},
                ]
                stages, res, code = [], None, None
                t0 = time.time()
                for _ in range(max_turns):
                    reply = gen.generate(msgs)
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
                row = {
                    "target_id": target.target_id,
                    "family": target.family,
                    "sample": s,
                    "model": model_label,
                    "stages": stages,
                    "final_stage": res.stage if res else "no_code",
                    "compiled": bool(res and res.compiled),
                    "passed": bool(res and res.passed_original),
                    "kill_rate": res.kill_rate if res and res.passed_original else 0.0,
                    "killed": len(res.killed) if res else 0,
                    "graded": len(mutant_ids),
                    "killed_ids": list(res.killed) if res and res.passed_original else [],
                    "first_turn_stage": stages[0] if stages else None,
                    "reward": objective + sum(shaping.values()),
                    "secs": round(time.time() - t0, 1),
                    "code": code,
                    "feedback": res.feedback[:1500] if res else None,
                }
                rows.append(row)
                fh.write(json.dumps(row) + "\n")
                fh.flush()
                print(
                    f"{row['target_id']:38s} s{s} {'/'.join(stages):26s} "
                    f"kill={row['kill_rate']:.2f} ({row['killed']}/{row['graded']}) {row['secs']}s",
                    flush=True,
                )
    summary = {"model": model_label, **summarize(rows)}
    out_jsonl.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def run_retention(gen: LocalGenerator, out_json: Path, model_label: str) -> dict:
    answers = {}
    for p in PROBES:
        answers[p["id"]] = gen.generate([{"role": "user", "content": p["prompt"]}], max_new_tokens=512, temperature=0.0)
    summary = {"model": model_label, **score_answers(answers)}
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("RETENTION:", json.dumps({k: v for k, v in summary.items() if k != "details"}), flush=True)
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-model", required=True)
    ap.add_argument("--adapter-dir", default="")
    ap.add_argument("--label", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--max-new-tokens", type=int, default=4096)
    ap.add_argument("--temperature", type=float, default=0.4)
    ap.add_argument("--max-turns", type=int, default=3)
    ap.add_argument("--mutants", type=int, default=24)
    ap.add_argument("--gen-per-family", type=int, default=3)
    a = ap.parse_args()

    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    gen = LocalGenerator(a.base_model, a.adapter_dir or None, a.max_new_tokens, a.temperature)

    ret = run_retention(gen, out_dir / "retention.json", a.label)

    real_files = sorted((PKG_ROOT / "targets/real_bugs").glob("*.json"))
    s_real = run_split(gen, real_files, out_dir / "real_bugs.jsonl", a.label, samples=2, max_turns=a.max_turns, mutants=a.mutants)

    held_files = sorted((PKG_ROOT / "targets/heldout").glob("*.json"))
    s_held = run_split(gen, held_files, out_dir / "heldout.jsonl", a.label, samples=2, max_turns=a.max_turns, mutants=a.mutants)

    # Pick deterministic subset of targets/gen/heldout (N per family across all 4 held-out families)
    by_fam: dict[str, list[Path]] = {}
    for p in sorted((PKG_ROOT / "targets/gen/heldout").glob("*.json")):
        fam = p.stem[4:].rsplit("_", 2)[0]
        by_fam.setdefault(fam, []).append(p)
    gen_files = [p for fam in sorted(by_fam) for p in by_fam[fam][: a.gen_per_family]]
    s_gen = run_split(gen, gen_files, out_dir / "gen_heldout.jsonl", a.label, samples=1, max_turns=a.max_turns, mutants=a.mutants)

    overall = {
        "label": a.label,
        "retention": {k: v for k, v in ret.items() if k != "details"},
        "real_bugs": s_real,
        "heldout": s_held,
        "gen_heldout": s_gen,
    }
    (out_dir / "overall.json").write_text(json.dumps(overall, indent=2), encoding="utf-8")
    print("=== OVERALL SUMMARY ===", flush=True)
    print(json.dumps(overall, indent=2), flush=True)


if __name__ == "__main__":
    main()
