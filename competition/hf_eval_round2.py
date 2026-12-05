"""Round 2 of self-distillation, step 3: pick the round-2 checkpoint, then confirm it on fresh items. One H200.

Follows selfdistill/round2/PREREG_round2.md:
  selection     epoch-1 and epoch-2 checkpoints on the old eval set (111 targets), decoding seeds 0 and 1
  confirmation  fresh2 (held-out families, seeds 9050-9099) for base, checkpoint-12 and the selected checkpoint;
                fresh1 (seeds 9000-9049) for the selected checkpoint, with the decoding seeds of the first run

  HF_TOKEN=... python hf_eval_round2.py [--dry-run]
"""
import argparse
import os
import subprocess
from pathlib import Path

from huggingface_hub import HfApi, Volume, run_job

BUCKET = "olaphlol/halo-runs"
IMAGE = "public.ecr.aws/whitecircle/halo:vllm-0.32.0-1.3.0"
C = "d61955a"
RUN = f"round2_{C}"
HERE = Path(__file__).resolve().parent
FRESH2 = HERE / "selfdistill" / "round2" / "fresh"

ap = argparse.ArgumentParser()
ap.add_argument("--dry-run", action="store_true")
ap.add_argument("--timeout", default="75m")
args = ap.parse_args()

tar = FRESH2 / "fresh2_9050.tar.gz"
subprocess.run(["tar", "-czf", str(tar), "-C", str(FRESH2), "fresh2"], check=True)
api = HfApi(token=os.environ["HF_TOKEN"])
if not args.dry_run:
    api.batch_bucket_files(BUCKET, add=[(str(tar), "assets/fresh2_9050.tar.gz")])
print("fresh2 tarball", tar.stat().st_size, "bytes")

script = r"""set -ex
export HF_HOME=/tmp/hf HF_XET_HIGH_PERFORMANCE=1
mkdir -p /tmp/w/competition/invariantgym && tar -xzf /outputs/assets/igym_@C@.tar.gz -C /tmp/w/competition/invariantgym
cd /tmp/w/competition/invariantgym
mkdir -p /tmp/fresh /tmp/fresh2
tar -xzf /outputs/assets/fresh_9000.tar.gz -C /tmp/fresh
tar -xzf /outputs/assets/fresh2_9050.tar.gz -C /tmp/fresh2
ls /tmp/fresh/a/fresh | wc -l; ls /tmp/fresh/b/fresh | wc -l; ls /tmp/fresh2/fresh2 | wc -l
CK=/outputs/checkpoints/sft-selfdistill-r2
STEPS=$(ls -d $CK/checkpoint-* | sed 's/.*checkpoint-//' | sort -n | head -n 2 | tr '\n' ' ')
set -- $STEPS; E1=$1; E2=$2
echo "epoch checkpoints: $E1 $E2"
mkdir -p /tmp/ad/ck12 /tmp/ad/r2e1 /tmp/ad/r2e2
cp /outputs/checkpoints/sft-selfdistill/checkpoint-12/adapter_* /tmp/ad/ck12/
cp $CK/checkpoint-$E1/adapter_* /tmp/ad/r2e1/
cp $CK/checkpoint-$E2/adapter_* /tmp/ad/r2e2/
vllm serve google/gemma-4-26B-A4B-it --port 8000 --tensor-parallel-size 1 --gpu-memory-utilization 0.85 --dtype auto \
  --moe-backend triton --enable-prefix-caching --enable-lora --max-loras 3 --max-lora-rank 64 \
  --lora-modules ck12=/tmp/ad/ck12 r2e1=/tmp/ad/r2e1 r2e2=/tmp/ad/r2e2 \
  --chat-template /outputs/jinja-templates/gemma4/gemma4-reasoning-effort.jinja --reasoning-parser gemma4 > /tmp/vllm.log 2>&1 &
VP=$!; trap "kill $VP 2>/dev/null || true" EXIT
eval "$(bash scripts/setup_toolchain.sh | tail -n 1)"
mkdir -p template/src
echo 'pragma solidity 0.8.28; contract _Init {}' > template/src/_Init.sol
forge build --root template --offline >/dev/null
rm -f template/src/_Init.sol
python3 -c "import datasets" || pip install -q datasets
for i in $(seq 1 120); do curl -sf http://127.0.0.1:8000/health >/dev/null 2>&1 && break; sleep 10; done
curl -sf http://127.0.0.1:8000/v1/models | head -c 400
OUT=/outputs/evals/@RUN@; mkdir -p $OUT
echo "$E1 $E2" > $OUT/epoch_checkpoints.txt
U=http://127.0.0.1:8000/v1

# 1. selection on the old eval set
for s in 0 1; do
  PIDS=""
  for m in r2e1 r2e2; do
    python3 -m invariantgym.halo_eval --model $m --label $m --base-url $U --seed $s --splits unseen_families --out $OUT/sel_"$m"_s$s > $OUT/sel_"$m"_s$s.log 2>&1 &
    PIDS="$PIDS $!"; sleep 20
  done
  wait $PIDS || true
done
SEL=$(python3 -c "
import json
def k(m):
    n = t = 0
    for s in (0, 1):
        v = json.load(open('$OUT/sel_%s_s%d/summary.json' % (m, s)))['splits']['unseen_families']
        n += v['episodes']; t += v['kill_rate'] * v['episodes']
    return t / n
a, b = k('r2e1'), k('r2e2')
sel = 'r2e2' if b > a else 'r2e1'
json.dump({'r2e1': a, 'r2e2': b, 'selected': sel}, open('$OUT/selection.json', 'w'))
print(sel)
") || { SEL=r2e1; echo "selection failed, falling back to epoch 1" | tee $OUT/selection_failed.txt; }
echo "selected $SEL"; cat $OUT/selection.json || true

# 2. confirmation on fresh2: base, checkpoint-12, selected
PIDS=""
for ml in google/gemma-4-26B-A4B-it:base ck12:ck12 $SEL:r2; do
  m=${ml%%:*}; l=${ml##*:}
  G=""; [ $l = r2 ] && G=--general
  python3 -m invariantgym.halo_eval --model $m --label $l --base-url $U --seed 0 \
    --splits "" --targets /tmp/fresh2/fresh2 --out $OUT/fresh2_$l $G > $OUT/fresh2_$l.log 2>&1 &
  PIDS="$PIDS $!"; sleep 20
done
wait $PIDS || true
cp /tmp/vllm.log $OUT/vllm.log

# 3. confirmation on fresh1: selected only (checkpoint-12 rows come from the first fresh run)
PIDS=""
for cs in a:0 b:1; do
  c=${cs%%:*}; s=${cs##*:}
  python3 -m invariantgym.halo_eval --model $SEL --label r2 --base-url $U --seed $s \
    --splits "" --targets /tmp/fresh/$c/fresh --out $OUT/fresh1_r2_$c > $OUT/fresh1_r2_$c.log 2>&1 &
  PIDS="$PIDS $!"; sleep 20
done
wait $PIDS || true
cp /tmp/vllm.log $OUT/vllm.log
echo DONE
""".replace("@C@", C).replace("@RUN@", RUN)
if args.dry_run:
    print(script)
    raise SystemExit(0)

job = run_job(image=IMAGE, command=["bash", "-lc", script], flavor="h200", timeout=args.timeout,
              name=f"igym-{RUN}", env={"HF_HOME": "/tmp/hf"},
              secrets={"HF_TOKEN": os.environ["HF_TOKEN"]},
              volumes=[Volume(type="bucket", source=BUCKET, mount_path="/outputs")])
print("JOB", job.id, job.url)
