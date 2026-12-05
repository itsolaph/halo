"""Stage A of the post-submission checks (5 Dec). Two HF Jobs on one H200 each.

  --what retrain   the ck12 recipe retrained with seeds 42 (same as the original run), 1 and 2; checkpoint-12 of each
                   is scored on the same 380 fresh contracts with the same decoding seeds as ck12
                   (fresh1 a: seed 0, fresh1 b: seed 1, fresh2 a/b: seed 0), so every row pairs with an existing
                   ck12 and base row. Eval code = the tarball ck12 was scored with (d61955a).
  --what general   the larger general check (invariantgym.general_check: IFEval 541, GSM8K 500, MMLU 500,
                   BFCL simple 400) for base and ck12.

  HF_TOKEN=... python hf_eval_stageA.py --what retrain|general [--dry-run]
"""
import argparse
import os
import subprocess
from pathlib import Path

from huggingface_hub import HfApi, Volume, run_job

BUCKET = "olaphlol/halo-runs"
IMAGE = "public.ecr.aws/whitecircle/halo:vllm-0.32.0-1.3.0"
HERE = Path(__file__).resolve().parent
OLD = "d61955a"   # eval code ck12's fresh rows came from

ap = argparse.ArgumentParser()
ap.add_argument("--what", required=True, choices=["retrain", "general"])
ap.add_argument("--dry-run", action="store_true")
ap.add_argument("--timeout", default="80m")
args = ap.parse_args()
api = HfApi(token=os.environ["HF_TOKEN"])

head = subprocess.run(["git", "-C", str(HERE / "invariantgym"), "rev-parse", "--short", "HEAD"],
                      capture_output=True, text=True, check=True).stdout.strip()
C = OLD if args.what == "retrain" else head
if args.what == "general":
    tar = HERE / f"igym_{C}.tar.gz"
    subprocess.run(["git", "-C", str(HERE / "invariantgym"), "archive", "--format=tar.gz", "-o", str(tar), "HEAD"],
                   check=True)
    if not args.dry_run:
        api.batch_bucket_files(BUCKET, add=[(str(tar), f"assets/igym_{C}.tar.gz")])
    print("code tarball", tar.name, tar.stat().st_size, "bytes")

RUN = f"stageA_{args.what}_{C}"
if args.what == "retrain":
    LORAS = "rs42=/tmp/ad/rs42 rs1=/tmp/ad/rs1 rs2=/tmp/ad/rs2"
    PREP = "\n".join(f"mkdir -p /tmp/ad/rs{s} && cp /outputs/checkpoints/sft-selfdistill-s{s}/checkpoint-12/adapter_* "
                     f"/tmp/ad/rs{s}/" for s in (42, 1, 2))
    WORK = r"""
mkdir -p /tmp/fresh /tmp/fresh2 /tmp/f2/a /tmp/f2/b
tar -xzf /outputs/assets/fresh_9000.tar.gz -C /tmp/fresh
tar -xzf /outputs/assets/fresh2_9050.tar.gz -C /tmp/fresh2
ls /tmp/fresh2/fresh2/*.json | sort | head -n 95 | xargs -I{} cp {} /tmp/f2/a/
ls /tmp/fresh2/fresh2/*.json | sort | tail -n +96 | xargs -I{} cp {} /tmp/f2/b/
ls /tmp/fresh/a/fresh | wc -l; ls /tmp/fresh/b/fresh | wc -l; ls /tmp/f2/a | wc -l; ls /tmp/f2/b | wc -l
PIDS=""
for m in rs42 rs1 rs2; do
  for job in fresh1:a:0:/tmp/fresh/a/fresh fresh1:b:1:/tmp/fresh/b/fresh fresh2:a:0:/tmp/f2/a fresh2:b:0:/tmp/f2/b; do
    IFS=: read set c s dir <<< "$job"
    python3 -m invariantgym.halo_eval --model $m --label $m --base-url $U --seed $s \
      --splits "" --targets $dir --out $OUT/"$set"_"$m"_$c > $OUT/"$set"_"$m"_$c.log 2>&1 &
    PIDS="$PIDS $!"; sleep 6
  done
done
wait $PIDS || true
"""
else:
    LORAS = "ck12=/tmp/ad/ck12"
    PREP = "mkdir -p /tmp/ad/ck12 && cp /outputs/checkpoints/sft-selfdistill/checkpoint-12/adapter_* /tmp/ad/ck12/"
    WORK = r"""
pip install -q datasets 'lm_eval[ifeval]' langdetect immutabledict nltk
python3 -c "import nltk; nltk.download('punkt_tab', quiet=True)"
PIDS=""
for ml in google/gemma-4-26B-A4B-it:base ck12:ck12; do
  m=${ml%%:*}; l=${ml##*:}
  python3 -m invariantgym.general_check --model $m --label $l --base-url $U --workers 48 \
    --out $OUT/general_$l > $OUT/general_$l.log 2>&1 &
  PIDS="$PIDS $!"; sleep 5
done
wait $PIDS || true
"""

script = r"""set -ex
export HF_HOME=/tmp/hf HF_XET_HIGH_PERFORMANCE=1
mkdir -p /tmp/w/competition/invariantgym && tar -xzf /outputs/assets/igym_@C@.tar.gz -C /tmp/w/competition/invariantgym
cd /tmp/w/competition/invariantgym
@PREP@
ls -la /tmp/ad/*
vllm serve google/gemma-4-26B-A4B-it --port 8000 --tensor-parallel-size 1 --gpu-memory-utilization 0.85 --dtype auto \
  --moe-backend triton --enable-prefix-caching --enable-lora --max-loras 3 --max-lora-rank 64 \
  --lora-modules @LORAS@ \
  --chat-template /outputs/jinja-templates/gemma4/gemma4-reasoning-effort.jinja --reasoning-parser gemma4 > /tmp/vllm.log 2>&1 &
VP=$!; trap "kill $VP 2>/dev/null || true" EXIT
eval "$(bash scripts/setup_toolchain.sh | tail -n 1)"
mkdir -p template/src
echo 'pragma solidity 0.8.28; contract _Init {}' > template/src/_Init.sol
forge build --root template --offline >/dev/null
rm -f template/src/_Init.sol
python3 -c "import datasets" || pip install -q datasets
for i in $(seq 1 120); do curl -sf http://127.0.0.1:8000/health >/dev/null 2>&1 && break; sleep 10; done
curl -sf http://127.0.0.1:8000/v1/models | head -c 600
OUT=/outputs/evals/@RUN@; mkdir -p $OUT
U=http://127.0.0.1:8000/v1
@WORK@
cp /tmp/vllm.log $OUT/vllm.log
echo DONE
""".replace("@C@", C).replace("@RUN@", RUN).replace("@PREP@", PREP).replace("@LORAS@", LORAS).replace("@WORK@", WORK)
if args.dry_run:
    print(script)
    raise SystemExit(0)

job = run_job(image=IMAGE, command=["bash", "-lc", script], flavor="h200", timeout=args.timeout,
              name=f"igym-{RUN}", env={"HF_HOME": "/tmp/hf"},
              secrets={"HF_TOKEN": os.environ["HF_TOKEN"]},
              volumes=[Volume(type="bucket", source=BUCKET, mount_path="/outputs")])
print("JOB", job.id, job.url, "RUN", RUN)
