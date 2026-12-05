"""Confirmation eval on fresh generator items: base vs GRPO adapter vs self-distill checkpoint-12, one H200.

The targets are drawn from the 4 held-out generator families with seeds no run has used before
(selfdistill/fresh/{a,b}/fresh, generated locally with `python -m invariantgym.generate`), uploaded as one
tarball. The job serves the base model with both adapters and scores each model with `invariantgym.halo_eval
--targets`, the same call scripts/eval.sh makes for `--fresh`, on the same code (d61955a), template and settings
as the earlier no-think evals. Chunk a is decoded with seed 0, chunk b with seed 1.

  HF_TOKEN=... python hf_eval_fresh.py
"""
import argparse
import os
import subprocess
from pathlib import Path

from huggingface_hub import HfApi, Volume, run_job

BUCKET = "olaphlol/halo-runs"
IMAGE = "public.ecr.aws/whitecircle/halo:vllm-0.32.0-1.3.0"
C = "d61955a"
RUN = f"fresh9000_{C}"
HERE = Path(__file__).resolve().parent
FRESH = HERE / "selfdistill" / "fresh"

ap = argparse.ArgumentParser()
ap.add_argument("--dry-run", action="store_true")
ap.add_argument("--timeout", default="60m")
args = ap.parse_args()

tar = FRESH / "fresh_9000.tar.gz"
subprocess.run(["tar", "-czf", str(tar), "-C", str(FRESH), "a/fresh", "b/fresh"], check=True)
api = HfApi(token=os.environ["HF_TOKEN"])
api.batch_bucket_files(BUCKET, add=[(str(tar), "assets/fresh_9000.tar.gz")])
print("uploaded", tar.stat().st_size, "bytes")

script = f"""set -ex
export HF_HOME=/tmp/hf HF_XET_HIGH_PERFORMANCE=1
mkdir -p /tmp/w/competition/invariantgym && tar -xzf /outputs/assets/igym_{C}.tar.gz -C /tmp/w/competition/invariantgym
cd /tmp/w/competition/invariantgym
mkdir -p /tmp/fresh && tar -xzf /outputs/assets/fresh_9000.tar.gz -C /tmp/fresh
ls /tmp/fresh/a/fresh | wc -l; ls /tmp/fresh/b/fresh | wc -l
GDIR=$(python3 -c "from huggingface_hub import snapshot_download as s; print(s('olaphlol/invariantgym-gemma4-26b-grpo'))")
mkdir -p /tmp/ad/ck12 && cp /outputs/checkpoints/sft-selfdistill/checkpoint-12/adapter_* /tmp/ad/ck12/
vllm serve google/gemma-4-26B-A4B-it --port 8000 --tensor-parallel-size 1 --gpu-memory-utilization 0.85 --dtype auto \\
  --moe-backend triton --enable-prefix-caching --enable-lora --max-loras 2 --max-lora-rank 64 \\
  --lora-modules tuned=$GDIR ck12=/tmp/ad/ck12 \\
  --chat-template /outputs/jinja-templates/gemma4/gemma4-reasoning-effort.jinja --reasoning-parser gemma4 > /tmp/vllm.log 2>&1 &
VP=$!; trap "kill $VP 2>/dev/null || true" EXIT
for i in $(seq 1 120); do curl -sf http://127.0.0.1:8000/health >/dev/null 2>&1 && break; sleep 10; done
curl -sf http://127.0.0.1:8000/v1/models | head -c 300
OUT=/outputs/evals/{RUN}; mkdir -p $OUT
eval "$(bash scripts/setup_toolchain.sh | tail -n 1)"
mkdir -p template/src
echo 'pragma solidity 0.8.28; contract _Init {{}}' > template/src/_Init.sol
forge build --root template --offline >/dev/null
rm -f template/src/_Init.sol
for cs in a:0 b:1; do
  c=${{cs%%:*}}; s=${{cs##*:}}
  PIDS=""
  for ml in google/gemma-4-26B-A4B-it:base tuned:tuned ck12:ck12; do
    m=${{ml%%:*}}; l=${{ml##*:}}
    python3 -m invariantgym.halo_eval --model $m --label $l --base-url http://127.0.0.1:8000/v1 --seed $s \\
      --splits "" --targets /tmp/fresh/$c/fresh --out $OUT/"$l"_$c > $OUT/"$l"_$c.log 2>&1 &
    PIDS="$PIDS $!"; sleep 20
  done
  wait $PIDS || true
  cp /tmp/vllm.log $OUT/vllm.log
done
echo DONE
"""
if args.dry_run:
    print(script)
    raise SystemExit(0)

job = run_job(image=IMAGE, command=["bash", "-lc", script], flavor="h200", timeout=args.timeout,
              name=f"igym-{RUN}", env={"HF_HOME": "/tmp/hf"},
              secrets={"HF_TOKEN": os.environ["HF_TOKEN"]},
              volumes=[Volume(type="bucket", source=BUCKET, mount_path="/outputs")])
print("JOB", job.id, job.url)
