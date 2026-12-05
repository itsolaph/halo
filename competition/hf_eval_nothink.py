"""No-think eval on one HF Jobs H200: base vs SFT (ckpt-57) vs GRPO step10, seeds 0,1,2, all splits,
GSM8K/MMLU on seed 0. Runs the public eval.sh (commit d61955a, thinking off by default) against one vLLM server
that serves the base id plus two LoRA modules. Results go to the bucket under evals/nothink_d61955a.
"""
import os
from huggingface_hub import Volume, run_job

BUCKET = "olaphlol/halo-runs"
IMAGE = "public.ecr.aws/whitecircle/halo:vllm-0.32.0-1.3.0"
C = "d61955a"
RUN = f"nothink_{C}"

script = f"""set -ex
export HF_HOME=/tmp/hf HF_XET_HIGH_PERFORMANCE=1
mkdir -p /tmp/w/competition/invariantgym && tar -xzf /outputs/assets/igym_{C}.tar.gz -C /tmp/w/competition/invariantgym
cd /tmp/w/competition/invariantgym
GDIR=$(python3 -c "from huggingface_hub import snapshot_download as s; print(s('olaphlol/invariantgym-gemma4-26b-grpo'))")
SDIR=$(python3 -c "from huggingface_hub import snapshot_download as s; print(s('olaphlol/invariantgym-gemma4-26b-sft', allow_patterns=['checkpoint-57/*']))")/checkpoint-57
vllm serve google/gemma-4-26B-A4B-it --port 8000 --tensor-parallel-size 1 --gpu-memory-utilization 0.85 --dtype auto \\
  --moe-backend triton --enable-prefix-caching --enable-lora --max-loras 2 --max-lora-rank 64 \\
  --lora-modules tuned=$GDIR sft=$SDIR \\
  --chat-template /outputs/jinja-templates/gemma4/gemma4-reasoning-effort.jinja --reasoning-parser gemma4 > /tmp/vllm.log 2>&1 &
VP=$!; trap "kill $VP 2>/dev/null || true" EXIT
for i in $(seq 1 120); do curl -sf http://127.0.0.1:8000/health >/dev/null 2>&1 && break; sleep 10; done
curl -sf http://127.0.0.1:8000/v1/models
OUT=/outputs/evals/{RUN}; mkdir -p $OUT
python3 -c "import datasets" || pip install -q datasets
bash scripts/setup_toolchain.sh
for s in 0 1 2; do
  G=""; [ $s = 0 ] && G=--general
  bash scripts/eval.sh --model base  --seed $s --base-url http://127.0.0.1:8000/v1 --out $OUT/base_s$s  $G > $OUT/base_s$s.log 2>&1 &
  P1=$!; sleep 20
  IGYM_SERVED_NAME=sft bash scripts/eval.sh --model tuned --seed $s --base-url http://127.0.0.1:8000/v1 --out $OUT/sft_s$s $G > $OUT/sft_s$s.log 2>&1 &
  P2=$!; sleep 20
  bash scripts/eval.sh --model tuned --seed $s --base-url http://127.0.0.1:8000/v1 --out $OUT/tuned_s$s $G > $OUT/tuned_s$s.log 2>&1 &
  P3=$!
  wait $P1 $P2 $P3 || true
  cp /tmp/vllm.log $OUT/vllm.log
done
echo DONE
"""

job = run_job(image=IMAGE, command=["bash", "-lc", script], flavor="h200", timeout="4h",
              name=f"igym-{RUN}", env={"HF_HOME": "/tmp/hf"},
              secrets={"HF_TOKEN": os.environ["HF_TOKEN"]},
              volumes=[Volume(type="bucket", source=BUCKET, mount_path="/outputs")])
print("JOB", job.id, job.url)
