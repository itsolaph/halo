"""Round 2 of self-distillation, confirmation job: fresh2 and fresh1 for the checkpoint the selection job picked.

The first eval job (hf_eval_round2.py) ran selection and confirmation one after the other and would have hit its
time limit, so it was stopped once selection was done and the confirmation runs here, all eight evals side by
side. Targets, decoding seeds and models are the ones in selfdistill/round2/PREREG_round2.md.

  HF_TOKEN=... python hf_eval_round2_confirm.py --sel r2e1 [--dry-run]
"""
import argparse
import os
import subprocess
from pathlib import Path

from huggingface_hub import HfApi, Volume, run_job

BUCKET = "olaphlol/halo-runs"
IMAGE = "public.ecr.aws/whitecircle/halo:vllm-0.32.0-1.3.0"
C = "d61955a"
RUN = f"round2c_{C}"
HERE = Path(__file__).resolve().parent
FRESH2 = HERE / "selfdistill" / "round2" / "fresh"

ap = argparse.ArgumentParser()
ap.add_argument("--dry-run", action="store_true")
ap.add_argument("--timeout", default="55m")
ap.add_argument("--sel", required=True, choices=["r2e1", "r2e2"], help="checkpoint picked by the selection job")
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

SEL=@SEL@
echo "selected $SEL (chosen by the selection job from the old eval set)"
mkdir -p /tmp/f2/a /tmp/f2/b
ls /tmp/fresh2/fresh2/*.json | sort | head -n 95 | xargs -I{} cp {} /tmp/f2/a/
ls /tmp/fresh2/fresh2/*.json | sort | tail -n +96 | xargs -I{} cp {} /tmp/f2/b/
ls /tmp/f2/a | wc -l; ls /tmp/f2/b | wc -l

# confirmation, everything side by side: fresh2 (two halves, decoding seed 0) for base, checkpoint-12, selected;
# fresh1 for the selected checkpoint with the decoding seeds of the first fresh run (a: 0, b: 1)
PIDS=""
for c in a b; do
  for ml in google/gemma-4-26B-A4B-it:base ck12:ck12 $SEL:r2; do
    m=${ml%%:*}; l=${ml##*:}
    G=""; [ $l$c = r2a ] && G=--general
    python3 -m invariantgym.halo_eval --model $m --label $l --base-url $U --seed 0 \
      --splits "" --targets /tmp/f2/$c --out $OUT/fresh2_"$l"_$c $G > $OUT/fresh2_"$l"_$c.log 2>&1 &
    PIDS="$PIDS $!"; sleep 8
  done
done
for cs in a:0 b:1; do
  c=${cs%%:*}; s=${cs##*:}
  python3 -m invariantgym.halo_eval --model $SEL --label r2 --base-url $U --seed $s \
    --splits "" --targets /tmp/fresh/$c/fresh --out $OUT/fresh1_r2_$c > $OUT/fresh1_r2_$c.log 2>&1 &
  PIDS="$PIDS $!"; sleep 8
done
wait $PIDS || true
cp /tmp/vllm.log $OUT/vllm.log
echo DONE
""".replace("@C@", C).replace("@RUN@", RUN).replace("@SEL@", args.sel)
if args.dry_run:
    print(script)
    raise SystemExit(0)

job = run_job(image=IMAGE, command=["bash", "-lc", script], flavor="h200", timeout=args.timeout,
              name=f"igym-{RUN}", env={"HF_HOME": "/tmp/hf"},
              secrets={"HF_TOKEN": os.environ["HF_TOKEN"]},
              volumes=[Volume(type="bucket", source=BUCKET, mount_path="/outputs")])
print("JOB", job.id, job.url)
