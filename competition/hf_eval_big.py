"""Larger, paired eval for the writeup (judges' fresh-item rerun + general check proxy).

One HF Jobs H200 per model label (base / sft / grpo10), all on the SAME inputs:
  * gen_fresh: fresh generator items from the 4 held-out families, seeds never used before
    (assets/fresh_gen.tar.gz), SAMPLES samples each, fixed decoding seeds per sample.
  * real_bugs: the 2 real-bug-class targets x REAL_SAMPLES samples.
  * general: 20-probe canary + 100 GSM8K test + 100 MMLU test (fixed sample, seed 7), temp 0.

Usage:
  uv run --no-project --with "huggingface_hub>=1.8.0" python3 hf_eval_big.py --model grpo10 --run-name big_v1
"""

from __future__ import annotations

import argparse
import os

from huggingface_hub import Volume, run_job

BUCKET = "olaphlol/halo-runs"
VLLM_IMAGE = "public.ecr.aws/whitecircle/halo:vllm-0.32.0-1.3.0"
LORAS = {
    "sft": "/tmp/sft_adapter/checkpoint-57",
    "grpo10": "/outputs/checkpoints/grpo-gemma4-26b-full/checkpoint-10",
    "grpo20": "/outputs/checkpoints/grpo-gemma4-26b-full/checkpoint-20",
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True, choices=["base", *LORAS])
    ap.add_argument("--run-name", default="big_v1")
    ap.add_argument("--samples", type=int, default=2)
    ap.add_argument("--real-samples", type=int, default=8)
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--timeout", default="150m")
    a = ap.parse_args()

    base = "google/gemma-4-26B-A4B-it"
    lora_flags = ""
    model_id = base
    if a.model != "base":
        lora_flags = f"--enable-lora --max-loras 1 --max-lora-rank 64 --lora-modules {a.model}={LORAS[a.model]}"
        model_id = a.model
    out_dir = f"/outputs/evals/{a.run_name}/{a.model}"

    script = f"""set -ex
export HF_HOME=/tmp/hf HF_XET_HIGH_PERFORMANCE=1
mkdir -p /tmp/invariantgym /tmp/fresh
tar -xzf /outputs/assets/grpo_bundle.tar.gz -C /tmp/invariantgym
tar -xzf /outputs/assets/eval_extras.tar.gz -C /tmp/invariantgym
tar -xzf /outputs/assets/fresh_gen.tar.gz -C /tmp/fresh
ls /tmp/fresh/heldout | wc -l
pip install -q datasets || uv pip install --system -q datasets
python3 -c "
from huggingface_hub import snapshot_download
snapshot_download('olaphlol/invariantgym-gemma4-26b-sft', allow_patterns=['checkpoint-57/*'], local_dir='/tmp/sft_adapter')
"
curl -L https://foundry.paradigm.xyz | bash
export PATH="$HOME/.foundry/bin:$PATH"
"$HOME/.foundry/bin/foundryup"
mkdir -p /tmp/invariantgym/template/src
echo 'pragma solidity 0.8.28; contract _Init {{}}' > /tmp/invariantgym/template/src/_Init.sol
FOUNDRY_OFFLINE=false forge build --root /tmp/invariantgym/template --use 0.8.28
rm -f /tmp/invariantgym/template/src/_Init.sol

vllm serve {base} --port 8000 --tensor-parallel-size 1 --gpu-memory-utilization 0.85 --dtype auto \\
  --moe-backend triton --enable-prefix-caching {lora_flags} \\
  --chat-template /outputs/jinja-templates/gemma4/gemma4-reasoning-effort.jinja --reasoning-parser gemma4 \\
  > /tmp/vllm_eval.log 2>&1 &
VLLM_PID=$!
trap "kill $VLLM_PID 2>/dev/null || true" EXIT
for i in $(seq 1 120); do curl -sf http://127.0.0.1:8000/health >/dev/null 2>&1 && break; sleep 10; done
curl -sf http://127.0.0.1:8000/v1/models

mkdir -p {out_dir}
cd /tmp/invariantgym
python3 - << 'PY'
import concurrent.futures as cf, json, random, re, sys, time, urllib.request, zlib
from pathlib import Path
sys.path.insert(0, "/tmp/invariantgym"); sys.path.insert(0, "/tmp/invariantgym/scripts")
from eval_retention import PROBES, score_answers
from invariantgym import protocol
from invariantgym.eval_openai import summarize
from invariantgym.grader import Target, extract_solidity, grade

URL = "http://127.0.0.1:8000/v1/chat/completions"
OUT = Path("{out_dir}")
MODEL, LABEL, W = "{model_id}", "{a.model}", {a.workers}

def chat(messages, max_tokens, temperature, seed):
    body = json.dumps(dict(model=MODEL, messages=messages, max_tokens=max_tokens,
                           temperature=temperature, seed=seed)).encode()
    for attempt in range(3):
        try:
            req = urllib.request.Request(URL, data=body, headers={{"Content-Type": "application/json"}})
            with urllib.request.urlopen(req, timeout=900) as r:
                return json.loads(r.read())["choices"][0]["message"].get("content") or ""
        except Exception as e:
            if attempt == 2:
                return ""
            time.sleep(5)

def episode(path, s):
    d = json.loads(Path(path).read_text())
    t = Target.from_json(d)
    mids = protocol.sample_mutants(t, 24, zlib.crc32(t.target_id.encode()), d.get("killable"))
    msgs = [{{"role": "system", "content": protocol.SYSTEM_PROMPT}}, {{"role": "user", "content": protocol.user_prompt(t)}}]
    stages, res, t0 = [], None, time.time()
    for turn in range(3):
        reply = chat(msgs, 16384, 0.6, 1000 + s * 17 + turn)
        msgs.append({{"role": "assistant", "content": reply}})
        c = extract_solidity(reply)
        r = grade(c, t, mids) if c else None
        stages.append(r.stage if r else "no_code")
        if r is not None:
            res = r
        if r is not None and r.passed_original:
            break
        msgs.append({{"role": "user", "content": protocol.repair_prompt(r)}})
    obj, shp = protocol.shaped_reward(res, len(stages))
    return dict(target_id=t.target_id, family=t.family, sample=s, model=LABEL, stages=stages,
                final_stage=res.stage if res else "no_code", compiled=bool(res and res.compiled),
                passed=bool(res and res.passed_original),
                kill_rate=res.kill_rate if res and res.passed_original else 0.0,
                killed=len(res.killed) if res else 0, graded=len(mids),
                first_turn_stage=stages[0], reward=obj + sum(shp.values()), secs=round(time.time() - t0, 1))

def split(name, files, samples):
    rows = []
    with cf.ThreadPoolExecutor(W) as ex:
        futs = [ex.submit(episode, f, s) for f in files for s in range(samples)]
        for fu in cf.as_completed(futs):
            try:
                r = fu.result()
            except Exception as e:
                print("episode error", e, flush=True); continue
            rows.append(r)
            print(f"[{{name}}] {{r['target_id']}} s{{r['sample']}} {{'/'.join(r['stages'])}} kill={{r['kill_rate']:.2f}}", flush=True)
    rows.sort(key=lambda r: (r["target_id"], r["sample"]))
    (OUT / f"{{name}}.jsonl").write_text("".join(json.dumps(r) + "\\n" for r in rows))
    summ = dict(model=LABEL, n=len(rows), expected=len(files) * samples, **summarize(rows))
    (OUT / f"{{name}}.summary.json").write_text(json.dumps(summ, indent=2))
    return summ

def general():
    from datasets import load_dataset
    rng = random.Random(7)
    gsm = load_dataset("openai/gsm8k", "main", split="test")
    gsm = [gsm[i] for i in rng.sample(range(len(gsm)), 100)]
    mmlu = load_dataset("cais/mmlu", "all", split="test")
    mmlu = [mmlu[i] for i in rng.sample(range(len(mmlu)), 100)]
    def q_gsm(x):
        a = chat([{{"role": "user", "content": x["question"] + "\\nGive the final answer as a number on the last line, formatted as 'Answer: <number>'."}}], 4096, 0.0, 42)
        nums = re.findall(r"-?\\d[\\d,]*\\.?\\d*", a.split("Answer:")[-1] if "Answer:" in a else a)
        gold = x["answer"].split("####")[-1].strip().replace(",", "")
        got = nums[-1].replace(",", "").rstrip(".") if nums else None
        try:
            return got is not None and float(got) == float(gold)
        except ValueError:
            return False
    def q_mmlu(x):
        opts = "\\n".join(f"{{l}}. {{c}}" for l, c in zip("ABCD", x["choices"]))
        a = chat([{{"role": "user", "content": f"{{x['question']}}\\n{{opts}}\\nReply with only the letter of the correct option."}}], 2048, 0.0, 42)
        m = re.search(r"\\b([ABCD])\\b", a.strip())
        return bool(m) and "ABCD".index(m.group(1)) == x["answer"]
    with cf.ThreadPoolExecutor(W) as ex:
        g = list(ex.map(q_gsm, gsm)); m = list(ex.map(q_mmlu, mmlu))
        futs = {{p["id"]: ex.submit(chat, [{{"role": "user", "content": p["prompt"]}}], 1024, 0.0, 42) for p in PROBES}}
        canary = score_answers({{k: f.result() for k, f in futs.items()}})
    out = dict(model=LABEL, gsm8k=sum(g) / len(g), gsm8k_n=len(g), mmlu=sum(m) / len(m), mmlu_n=len(m),
               canary=canary.get("overall"), canary_n=canary.get("n"),
               gsm8k_hits=g, mmlu_hits=m, canary_details=canary.get("details"))
    (OUT / "general.json").write_text(json.dumps(out, indent=2))
    print("[general]", {{k: v for k, v in out.items() if not k.endswith(("hits", "details"))}}, flush=True)
    return out

g = general()
fresh = sorted(Path("/tmp/fresh/heldout").glob("*.json"))
real = sorted(Path("/tmp/invariantgym/targets/real_bugs").glob("*.json"))
res = dict(general={{k: v for k, v in g.items() if not k.endswith(("hits", "details"))}},
           gen_fresh=split("gen_fresh", fresh, {a.samples}),
           real_bugs=split("real_bugs", real, {a.real_samples}))
(OUT / "overall.json").write_text(json.dumps(res, indent=2))
print("=== DONE ===")
print(json.dumps(res, indent=2))
PY
"""
    job = run_job(image=VLLM_IMAGE, command=["bash", "-lc", script], flavor="h200", timeout=a.timeout,
                  name=f"igym-eval-{a.run_name}-{a.model}",
                  env={"HF_HOME": "/tmp/hf", "HF_XET_HIGH_PERFORMANCE": "1"},
                  secrets={"HF_TOKEN": os.environ["HF_TOKEN"]},
                  volumes=[Volume(type="bucket", source=BUCKET, mount_path="/outputs")])
    print(f"EVAL_JOB_ID: {job.id}\nEVAL_JOB_URL: {job.url}\nOUT_DIR: hf://buckets/{BUCKET}/evals/{a.run_name}/{a.model}")


if __name__ == "__main__":
    main()
