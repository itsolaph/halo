"""Round 2 of self-distillation, step 1: the round-1 model (checkpoint-12) plays training-split targets on one H200.

Pass 1 uses the 217 training targets already in the repo. While the model loads, the job draws 200 more targets
from the 10 training generator families (seeds 1000..1019, never used before); pass 2 plays those. Each pass
runs three decoding seeds side by side. Rollouts land in the bucket under selfdistill_r2/.

  HF_TOKEN=... python hf_round2_rollout.py            # upload the rollout module + launch
  HF_TOKEN=... python hf_round2_rollout.py --dry-run
"""
import argparse
import os
from pathlib import Path

from huggingface_hub import HfApi, Volume, run_job

BUCKET = "olaphlol/halo-runs"
IMAGE = "public.ecr.aws/whitecircle/halo:vllm-0.32.0-1.3.0"
C = "d61955a"
HERE = Path(__file__).resolve().parent
TRAIN_FAMILIES = ("bitset_flags,checkpoint_history,min_heap,multiset_counter,quota_ledger,rate_limiter,ring_queue,"
                  "sorted_set,versioned_kv,vesting_schedule")

ap = argparse.ArgumentParser()
ap.add_argument("--dry-run", action="store_true")
ap.add_argument("--timeout", default="70m")
ap.add_argument("--limit", type=int, default=0)
args = ap.parse_args()
lim = f"--limit {args.limit}" if args.limit else ""

api = HfApi(token=os.environ["HF_TOKEN"])
api.batch_bucket_files(BUCKET, add=[(str(HERE / "invariantgym/invariantgym/selfdistill_rollout.py"),
                                     "assets/selfdistill_r2/selfdistill_rollout.py")])

script = f"""set -ex
export HF_HOME=/tmp/hf HF_XET_HIGH_PERFORMANCE=1
mkdir -p /tmp/w/competition/invariantgym && tar -xzf /outputs/assets/igym_{C}.tar.gz -C /tmp/w/competition/invariantgym
cd /tmp/w/competition/invariantgym
cp /outputs/assets/selfdistill_r2/selfdistill_rollout.py invariantgym/
nproc; free -g | sed -n 2p
mkdir -p /tmp/ad/ck12 && cp /outputs/checkpoints/sft-selfdistill/checkpoint-12/adapter_* /tmp/ad/ck12/
vllm serve google/gemma-4-26B-A4B-it --port 8000 --tensor-parallel-size 1 --gpu-memory-utilization 0.85 --dtype auto \\
  --moe-backend triton --enable-prefix-caching --enable-lora --max-loras 1 --max-lora-rank 64 \\
  --lora-modules ck12=/tmp/ad/ck12 \\
  --chat-template /outputs/jinja-templates/gemma4/gemma4-reasoning-effort.jinja --reasoning-parser gemma4 > /tmp/vllm.log 2>&1 &
VP=$!; trap "kill $VP 2>/dev/null || true" EXIT
eval "$(bash scripts/setup_toolchain.sh | tail -n 1)"
mkdir -p template/src
echo 'pragma solidity 0.8.28; contract _Init {{}}' > template/src/_Init.sol
forge build --root template --offline >/dev/null
rm -f template/src/_Init.sol
OUT=/outputs/selfdistill_r2; mkdir -p $OUT /tmp/r
python3 -m invariantgym.generate --families {TRAIN_FAMILIES} --seeds 1000:1020 --split train2 --out /tmp/new \\
  --jobs $(( $(nproc) / 2 )) > /tmp/gen.log 2>&1 &
GP=$!
for i in $(seq 1 120); do curl -sf http://127.0.0.1:8000/health >/dev/null 2>&1 && break; sleep 10; done
curl -sf http://127.0.0.1:8000/v1/models | head -c 300
PIDS=""
for s in 10 11 12; do
  python3 -m invariantgym.selfdistill_rollout --model ck12 --seed $s --targets targets/gen/train targets/train {lim} \\
    --out /tmp/r/old_s$s.jsonl > /tmp/r/old_s$s.log 2>&1 &
  PIDS="$PIDS $!"; sleep 5
done
wait $PIDS || true
tail -n 1 /tmp/r/old_s*.log
cp /tmp/r/old_s* $OUT/
# give the generator up to 10 more minutes, then play whatever it has drawn
for i in $(seq 1 60); do kill -0 $GP 2>/dev/null || break; sleep 10; done
kill $GP 2>/dev/null || true
tail -n 2 /tmp/gen.log; ls /tmp/new/train2 | wc -l
cp /tmp/gen.log $OUT/gen.log
tar -czf $OUT/train2_targets.tar.gz -C /tmp/new train2
PIDS=""
for s in 10 11 12; do
  python3 -m invariantgym.selfdistill_rollout --model ck12 --seed $s --targets /tmp/new/train2 {lim} \\
    --out /tmp/r/new_s$s.jsonl > /tmp/r/new_s$s.log 2>&1 &
  PIDS="$PIDS $!"; sleep 5
done
wait $PIDS || true
tail -n 1 /tmp/r/new_s*.log
cp /tmp/r/new_s* $OUT/
cp /tmp/vllm.log $OUT/vllm.log
echo DONE
"""
if args.dry_run:
    print(script)
    raise SystemExit(0)

job = run_job(image=IMAGE, command=["bash", "-lc", script], flavor="h200", timeout=args.timeout,
              name="igym-selfdistill-r2-rollout", env={"HF_HOME": "/tmp/hf"},
              secrets={"HF_TOKEN": os.environ["HF_TOKEN"]},
              volumes=[Volume(type="bucket", source=BUCKET, mount_path="/outputs")])
print("JOB", job.id, job.url)
