"""Greedy (temperature 0) single-sample paired check. Derived from: Run fast 3-seed vLLM evaluation (Base vs SFT vs GRPO + Step 4 Retention) on a single HF Jobs H200.

Evaluates all models in one vLLM 0.32.0 server via --enable-lora, with offline Foundry + solc 0.8.28.
Saves raw JSONL, per-split summaries, retention JSON, and compare_runs markdown to the HF bucket.

Usage:
  uv run --no-project --with "huggingface_hub>=1.8.0" python3 scripts/hf_eval_vllm.py \
    --grpo-ckpt /outputs/checkpoints/grpo-gemma4-26b-full/checkpoint-30 \
    --run-name final_3seed_ckpt30
"""

from __future__ import annotations

import argparse
import os
from huggingface_hub import Volume, run_job

BUCKET = "olaphlol/halo-runs"
VLLM_IMAGE = "public.ecr.aws/whitecircle/halo:vllm-0.32.0-1.3.0"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-model", default="google/gemma-4-26B-A4B-it")
    ap.add_argument("--grpo10-ckpt", default="/outputs/checkpoints/grpo-gemma4-26b-full/checkpoint-10")
    ap.add_argument("--grpo20-ckpt", default="/outputs/checkpoints/grpo-gemma4-26b-full/checkpoint-20")
    ap.add_argument("--sft-hf-repo", default="olaphlol/invariantgym-gemma4-26b-sft")
    ap.add_argument("--sft-subfolder", default="checkpoint-57")
    ap.add_argument("--run-name", default="eval_3seed")
    ap.add_argument("--models", default="base,sft,grpo10,grpo20")
    ap.add_argument("--samples", type=int, default=3)
    ap.add_argument("--timeout", default="90m")
    args = ap.parse_args()

    hf_token = os.environ["HF_TOKEN"]
    out_dir = f"/outputs/evals/{args.run_name}"

    eval_script = f"""set -ex
export HF_HOME=/tmp/hf
export HF_XET_HIGH_PERFORMANCE=1

echo "=== 1. Unpack InvariantGym bundle + eval extras ==="
mkdir -p /tmp/invariantgym
tar -xzf /outputs/assets/grpo_bundle.tar.gz -C /tmp/invariantgym
tar -xzf /outputs/assets/eval_extras.tar.gz -C /tmp/invariantgym
mkdir -p /tmp/fresh && tar -xzf /outputs/assets/fresh_gen.tar.gz -C /tmp/fresh && ls /tmp/fresh/heldout | wc -l
ls -la /tmp/invariantgym/scripts/eval_retention.py /tmp/invariantgym/targets/real_bugs /tmp/invariantgym/targets/gen/heldout | head -n 20

python3 -c "
from huggingface_hub import snapshot_download
snapshot_download('{args.sft_hf_repo}', allow_patterns=['{args.sft_subfolder}/*'], local_dir='/tmp/sft_adapter')
"

echo "=== 2. Install Foundry & pre-cache solc 0.8.28 ==="
curl -L https://foundry.paradigm.xyz | bash
export PATH="$HOME/.foundry/bin:$PATH"
"$HOME/.foundry/bin/foundryup"
mkdir -p /tmp/invariantgym/template/src
echo 'pragma solidity 0.8.28; contract _Init {{}}' > /tmp/invariantgym/template/src/_Init.sol
FOUNDRY_OFFLINE=false forge build --root /tmp/invariantgym/template --use 0.8.28
rm -f /tmp/invariantgym/template/src/_Init.sol

echo "=== 3. Start vLLM 0.32.0 with Base + SFT + GRPO LoRA adapters ==="
vllm serve {args.base_model} \\
  --port 8000 \\
  --tensor-parallel-size 1 \\
  --gpu-memory-utilization 0.85 \\
  --dtype auto \\
  --moe-backend triton \\
  --enable-prefix-caching \\
  --enable-lora \\
  --max-loras 4 \\
  --max-lora-rank 64 \\
  --lora-modules sft=/tmp/sft_adapter/{args.sft_subfolder} grpo10={args.grpo10_ckpt} grpo20={args.grpo20_ckpt} \\
  --chat-template /outputs/jinja-templates/gemma4/gemma4-reasoning-effort.jinja \\
  --reasoning-parser gemma4 \\
  > /tmp/vllm_eval.log 2>&1 &
VLLM_PID=$!
trap "kill $VLLM_PID 2>/dev/null || true" EXIT

for i in $(seq 1 90); do
  if curl -sf http://127.0.0.1:8000/health >/dev/null 2>&1; then
    echo "vLLM healthy after $((i*10))s"
    break
  fi
  sleep 10
done
curl -sf http://127.0.0.1:8000/v1/models

echo "=== 4. Run 3-seed eval (Base, SFT, GRPO) + Retention ==="
mkdir -p {out_dir}
cd /tmp/invariantgym
python3 - << 'PY'
import concurrent.futures, json, os, statistics, sys, time, urllib.request, zlib
from pathlib import Path

sys.path.insert(0, "/tmp/invariantgym")
sys.path.insert(0, "/tmp/invariantgym/scripts")
from eval_retention import PROBES, score_answers
from invariantgym import protocol
from invariantgym.eval_openai import summarize
from invariantgym.grader import Target, extract_solidity, grade

BASE_URL = "http://127.0.0.1:8000/v1/chat/completions"
OUT_ROOT = Path("{out_dir}")
SAMPLES = {args.samples}
ALL_MODELS = {{
    "base": "{args.base_model}",
    "sft": "sft",
    "grpo10": "grpo10",
    "grpo20": "grpo20",
}}
SELECTED = [m.strip() for m in "{args.models}".split(",") if m.strip()]
MODELS = [(m, ALL_MODELS[m]) for m in SELECTED]

def chat(model: str, messages: list[dict], max_tokens: int, temperature: float, seed: int) -> str:
    body = json.dumps({{
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "seed": seed,
    }}).encode("utf-8")
    req = urllib.request.Request(BASE_URL, data=body, headers={{"Content-Type": "application/json"}})
    with urllib.request.urlopen(req, timeout=600) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    msg = data["choices"][0]["message"]
    return msg.get("content") or ""

def eval_episode(model_id: str, label: str, target_path: Path, sample_idx: int) -> dict:
    d = json.loads(target_path.read_text(encoding="utf-8"))
    target = Target.from_json(d)
    killable = d.get("killable")
    mutant_ids = protocol.sample_mutants(target, 24, zlib.crc32(target.target_id.encode()), killable)
    msgs = [
        {{"role": "system", "content": protocol.SYSTEM_PROMPT}},
        {{"role": "user", "content": protocol.user_prompt(target)}},
    ]
    stages, res, code = [], None, None
    t0 = time.time()
    for turn in range(3):
        reply = chat(model_id, msgs, max_tokens=16384, temperature=0.0, seed=1000 + turn)
        msgs.append({{"role": "assistant", "content": reply}})
        c = extract_solidity(reply)
        r = grade(c, target, mutant_ids) if c else None
        stages.append(r.stage if r else "no_code")
        if r is not None:
            res, code = r, c
        if r is not None and r.passed_original:
            break
        msgs.append({{"role": "user", "content": protocol.repair_prompt(r)}})
    objective, shaping = protocol.shaped_reward(res, len(stages))
    return {{
        "target_id": target.target_id,
        "family": target.family,
        "sample": sample_idx,
        "model": label,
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
        "feedback": res.feedback[:1000] if res else None,
    }}

def run_split(label: str, model_id: str, split_name: str, files: list[Path], samples: int) -> dict:
    jobs = [(f, s) for f in files for s in range(samples)]
    rows = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
        futs = [ex.submit(eval_episode, model_id, label, f, s) for f, s in jobs]
        for fut in concurrent.futures.as_completed(futs):
            row = fut.result()
            rows.append(row)
            print(f"[{{label}}/{{split_name}}] {{row['target_id']:32s}} s{{row['sample']}} {{'/'.join(row['stages']):22s}} kill={{row['kill_rate']:.2f}} ({{row['secs']}}s)", flush=True)
    rows.sort(key=lambda r: (r["target_id"], r["sample"]))
    out_jsonl = OUT_ROOT / label / f"{{split_name}}.jsonl"
    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    with out_jsonl.open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\\n")
    summary = {{"model": label, **summarize(rows)}}
    out_jsonl.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary

def run_retention(label: str, model_id: str) -> dict:
    answers = {{}}
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        futs = {{p["id"]: ex.submit(chat, model_id, [{{"role": "user", "content": p["prompt"]}}], 1024, 0.0, 42) for p in PROBES}}
        for pid, fut in futs.items():
            answers[pid] = fut.result()
    summary = {{"model": label, **score_answers(answers)}}
    out_json = OUT_ROOT / label / "retention.json"
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"[{{label}}/retention] {{summary.get('pass_rate')}} ({{summary.get('passed')}}/{{summary.get('total')}})", flush=True)
    return summary

held_files = sorted(Path("/tmp/invariantgym/targets/heldout").glob("*.json"))
real_files = sorted(Path("/tmp/invariantgym/targets/real_bugs").glob("*.json"))
by_fam = {{}}
for p in sorted(Path("/tmp/invariantgym/targets/gen/heldout").glob("*.json")):
    fam = p.stem[4:].rsplit("_", 2)[0]
    by_fam.setdefault(fam, []).append(p)
gen_files = [p for fam in sorted(by_fam) for p in by_fam[fam][:4]]  # 4 per family = 16 procedural heldout

overall = {{}}
for label, model_id in MODELS:
    overall[label] = {{
        "heldout": run_split(label, model_id, "heldout", held_files, 1),
        "gen_heldout": run_split(label, model_id, "gen_heldout", gen_files, 1),
        "real_bugs": run_split(label, model_id, "real_bugs", real_files, 1),
        "gen_fresh": run_split(label, model_id, "gen_fresh", [q for fam in ("escrow_fsm","fixed_point","interval_map","tally_vote") for q in sorted(Path("/tmp/fresh/heldout").glob(f"gen_{{fam}}_*.json"))[:8]], 1),
    }}

(OUT_ROOT / "overall.json").write_text(json.dumps(overall, indent=2), encoding="utf-8")
print("=== FINAL 3-SEED COMPARISON ===")
print(json.dumps(overall, indent=2))
PY
"""

    job = run_job(
        image=VLLM_IMAGE,
        command=["bash", "-lc", eval_script],
        flavor="h200",
        timeout=args.timeout,
        name=f"igym-eval-{args.run_name}",
        env={"HF_HOME": "/tmp/hf", "HF_XET_HIGH_PERFORMANCE": "1"},
        secrets={"HF_TOKEN": hf_token},
        volumes=[Volume(type="bucket", source=BUCKET, mount_path="/outputs")],
    )
    print(f"EVAL_JOB_ID: {job.id}")
    print(f"EVAL_JOB_URL: {job.url}")
    print(f"OUT_DIR: hf://buckets/{BUCKET}/evals/{args.run_name}")


if __name__ == "__main__":
    main()
