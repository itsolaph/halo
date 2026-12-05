"""No-think eval of GRPO run2 checkpoints 10/20/25 (bucket checkpoints/grpo-gemma4-26b-nothink), seeds 0-2,
same eval.sh (d61955a) and same 3-way concurrency as hf_eval_nothink.py. Results: bucket evals/nothink_run2_d61955a.
"""
import os
from huggingface_hub import Volume, run_job

BUCKET = "olaphlol/halo-runs"
IMAGE = "public.ecr.aws/whitecircle/halo:vllm-0.32.0-1.3.0"
C = "d61955a"
RUN = f"nothink_run2_{C}"

script = f"""set -ex
export HF_HOME=/tmp/hf HF_XET_HIGH_PERFORMANCE=1
mkdir -p /tmp/w/competition/invariantgym && tar -xzf /outputs/assets/igym_{C}.tar.gz -C /tmp/w/competition/invariantgym
cd /tmp/w/competition/invariantgym
mkdir -p /tmp/ad && for n in 10 20 25; do mkdir -p /tmp/ad/ck$n && cp /outputs/checkpoints/grpo-gemma4-26b-nothink/checkpoint-$n/adapter_* /tmp/ad/ck$n/; done
ls -la /tmp/ad/*
vllm serve google/gemma-4-26B-A4B-it --port 8000 --tensor-parallel-size 1 --gpu-memory-utilization 0.85 --dtype auto \\
  --moe-backend triton --enable-prefix-caching --enable-lora --max-loras 3 --max-lora-rank 64 \\
  --lora-modules ck10=/tmp/ad/ck10 ck20=/tmp/ad/ck20 ck25=/tmp/ad/ck25 \\
  --chat-template /outputs/jinja-templates/gemma4/gemma4-reasoning-effort.jinja --reasoning-parser gemma4 > /tmp/vllm.log 2>&1 &
VP=$!; trap "kill $VP 2>/dev/null || true" EXIT
for i in $(seq 1 120); do curl -sf http://127.0.0.1:8000/health >/dev/null 2>&1 && break; sleep 10; done
curl -sf http://127.0.0.1:8000/v1/models
OUT=/outputs/evals/{RUN}; mkdir -p $OUT
python3 -c "import datasets" || pip install -q datasets
bash scripts/setup_toolchain.sh
for s in 0 1 2; do
  G=""; [ $s = 0 ] && G=--general
  PIDS=""
  for n in 10 20 25; do
    IGYM_SERVED_NAME=ck$n bash scripts/eval.sh --model tuned --seed $s --base-url http://127.0.0.1:8000/v1 --out $OUT/ck"$n"_s$s $G > $OUT/ck"$n"_s$s.log 2>&1 &
    PIDS="$PIDS $!"; sleep 20
  done
  wait $PIDS || true
  cp /tmp/vllm.log $OUT/vllm.log
done
echo DONE
"""

job = run_job(image=IMAGE, command=["bash", "-lc", script], flavor="h200", timeout="2h",
              name=f"igym-{RUN}", env={"HF_HOME": "/tmp/hf"},
              secrets={"HF_TOKEN": os.environ["HF_TOKEN"]},
              volumes=[Volume(type="bucket", source=BUCKET, mount_path="/outputs")])
print("JOB", job.id, job.url)
