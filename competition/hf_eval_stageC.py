"""Stage C of the post-submission checks (5 Dec). Three HF Jobs on one H200 each. Plan: selfdistill/PREREG_stageC.md.

  --what task       C1 prompted base on the 380 fresh contracts (eval code d61955a + --system-extra, so rows pair
                    with the pre-registered base/ck12 rows) and C2 base / ck12 / prompted base on the real-contract
                    transfer set, decoding seeds 0, 1, 2 (InvariantGym HEAD).
  --what general    C3 full MMLU (thinking off) and the four-benchmark check with thinking on, base and ck12.
  --what cleanroom  C4 the submission's own commands from an archive of the submission branch, timed.

  HF_TOKEN=... python hf_eval_stageC.py --what task|general|cleanroom [--dry-run]
"""
import argparse
import os
import subprocess
from pathlib import Path

from huggingface_hub import HfApi, Volume, run_job

BUCKET = "olaphlol/halo-runs"
IMAGE = "public.ecr.aws/whitecircle/halo:vllm-0.32.0-1.3.0"
IMAGE_TRAIN = "public.ecr.aws/whitecircle/halo:hopper-1.3.0"   # the image the adapter was trained in
HERE = Path(__file__).resolve().parent
OLD_SX = "igym_d61955a_sx.tar.gz"   # d61955a + halo_eval --system-extra (branch prompted-baseline-d61955a, 5dbf591)

ap = argparse.ArgumentParser()
ap.add_argument("--what", required=True, choices=["task", "general", "cleanroom", "think2", "cleantrain", "stack"])
ap.add_argument("--dry-run", action="store_true")
ap.add_argument("--timeout", default="")
args = ap.parse_args()
api = HfApi(token=os.environ["HF_TOKEN"])


def git(*a, repo="invariantgym"):
    return subprocess.run(["git", "-C", str(HERE / repo), *a], capture_output=True, text=True, check=True).stdout.strip()


uploads = []
head = git("rev-parse", "--short", "HEAD")
if args.what in ("task", "general", "think2", "stack"):
    tar = HERE / f"igym_{head}.tar.gz"
    git("archive", "--format=tar.gz", "-o", str(tar), "HEAD")
    uploads.append((str(tar), f"assets/igym_{head}.tar.gz"))
if args.what in ("task", "stack"):
    uploads.append((str(HERE / OLD_SX), f"assets/{OLD_SX}"))
if args.what == "task":
    tt = HERE / "transfer_targets.tar.gz"
    subprocess.run(["tar", "-czf", str(tt), "-C", str(HERE / "invariantgym" / "targets"), "transfer"], check=True)
    uploads.append((str(tt), "assets/transfer_targets.tar.gz"))
if args.what in ("cleanroom", "cleantrain"):
    sub = git("rev-parse", "--short", "HEAD", repo="halo-private")
    tar = HERE / f"halo_work_{sub}.tar.gz"
    git("archive", "--format=tar.gz", "-o", str(tar), "HEAD", repo="halo-private")
    uploads.append((str(tar), f"assets/halo_work_{sub}.tar.gz"))
    head = sub
for src, dst in uploads:
    print("upload", dst, Path(src).stat().st_size, "bytes")
if uploads and not args.dry_run:
    api.batch_bucket_files(BUCKET, add=uploads)

RUN = f"stageC_{args.what}_{head}"
SERVE = r"""
vllm serve google/gemma-4-26B-A4B-it --port 8000 --tensor-parallel-size 1 --gpu-memory-utilization 0.85 --dtype auto \
  --moe-backend triton --enable-prefix-caching --enable-lora --max-loras 2 --max-lora-rank 64 \
  --lora-modules ck12=/tmp/ad/ck12 \
  --chat-template /outputs/jinja-templates/gemma4/gemma4-reasoning-effort.jinja --reasoning-parser gemma4 > /tmp/vllm.log 2>&1 &
VP=$!; trap "kill $VP 2>/dev/null || true" EXIT
"""
PREP = r"""set -ex
export HF_HOME=/tmp/hf HF_XET_HIGH_PERFORMANCE=1
mkdir -p /tmp/ad/ck12 && cp /outputs/checkpoints/sft-selfdistill/checkpoint-12/adapter_* /tmp/ad/ck12/
mkdir -p /tmp/new/competition/invariantgym && tar -xzf /outputs/assets/igym_@H@.tar.gz -C /tmp/new/competition/invariantgym
cd /tmp/new/competition/invariantgym
""" + SERVE + r"""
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
"""

if args.what == "task":
    timeout = args.timeout or "150m"
    WORK = r"""
# C1: old eval code + --system-extra, same blocks and decoding seeds as the pre-registered fresh run
mkdir -p /tmp/old/competition/invariantgym && tar -xzf /outputs/assets/@OLD@ -C /tmp/old/competition/invariantgym
(cd /tmp/old/competition/invariantgym && mkdir -p template/src \
  && echo 'pragma solidity 0.8.28; contract _Init {}' > template/src/_Init.sol \
  && forge build --root template --offline >/dev/null && rm -f template/src/_Init.sol)
mkdir -p /tmp/fresh /tmp/fresh2 /tmp/f2/a /tmp/f2/b /tmp/transfer
tar -xzf /outputs/assets/fresh_9000.tar.gz -C /tmp/fresh
tar -xzf /outputs/assets/fresh2_9050.tar.gz -C /tmp/fresh2
ls /tmp/fresh2/fresh2/*.json | sort | head -n 95 | xargs -I{} cp {} /tmp/f2/a/
ls /tmp/fresh2/fresh2/*.json | sort | tail -n +96 | xargs -I{} cp {} /tmp/f2/b/
tar -xzf /outputs/assets/transfer_targets.tar.gz -C /tmp
ls /tmp/fresh/a/fresh | wc -l; ls /tmp/fresh/b/fresh | wc -l; ls /tmp/f2/a | wc -l; ls /tmp/f2/b | wc -l; ls /tmp/transfer | wc -l
PIDS=""
cd /tmp/old/competition/invariantgym
for job in fresh1:a:0:/tmp/fresh/a/fresh fresh1:b:1:/tmp/fresh/b/fresh fresh2:a:0:/tmp/f2/a fresh2:b:0:/tmp/f2/b; do
  IFS=: read set c s dir <<< "$job"
  python3 -m invariantgym.halo_eval --model google/gemma-4-26B-A4B-it --label prompted --base-url $U --seed $s \
    --splits "" --targets $dir --system-extra prompts/strong_baseline.md --out $OUT/"$set"_prompted_$c \
    > $OUT/"$set"_prompted_$c.log 2>&1 &
  PIDS="$PIDS $!"; sleep 6
done
# C2: transfer set, three arms x three decoding seeds, new eval code
cd /tmp/new/competition/invariantgym
for s in 0 1 2; do
  for arm in base:google/gemma-4-26B-A4B-it: ck12:ck12: prompted:google/gemma-4-26B-A4B-it:prompts/strong_baseline.md; do
    IFS=: read l m sx <<< "$arm"
    python3 -m invariantgym.halo_eval --model $m --label $l --base-url $U --seed $s --splits "" \
      --targets /tmp/transfer ${sx:+--system-extra $sx} --out $OUT/transfer_"$l"_s$s > $OUT/transfer_"$l"_s$s.log 2>&1 &
    PIDS="$PIDS $!"; sleep 6
  done
done
wait $PIDS || true
""".replace("@OLD@", OLD_SX)
elif args.what == "general":
    timeout = args.timeout or "150m"
    WORK = r"""
pip install -q datasets 'lm_eval[ifeval]' langdetect immutabledict nltk
python3 -c "import nltk; nltk.download('punkt_tab', quiet=True)"
PIDS=""
for ml in google/gemma-4-26B-A4B-it:base ck12:ck12; do
  m=${ml%%:*}; l=${ml##*:}
  python3 -m invariantgym.general_check --model $m --label $l --base-url $U --workers 64 --only mmlu --mmlu 14042 \
    --out $OUT/mmlu_full_$l > $OUT/mmlu_full_$l.log 2>&1 &
  PIDS="$PIDS $!"; sleep 5
  IGYM_THINKING=1 python3 -m invariantgym.general_check --model $m --label $l --base-url $U --workers 64 \
    --max-tokens 16384 --out $OUT/think_$l > $OUT/think_$l.log 2>&1 &
  PIDS="$PIDS $!"; sleep 5
done
wait $PIDS || true
"""
elif args.what == "stack":
    # ck12 + the prompted-baseline system prompt, same 380 contracts, blocks, seeds and eval code as C1
    timeout = args.timeout or "90m"
    WORK = r"""
mkdir -p /tmp/old/competition/invariantgym && tar -xzf /outputs/assets/@OLD@ -C /tmp/old/competition/invariantgym
(cd /tmp/old/competition/invariantgym && mkdir -p template/src \
  && echo 'pragma solidity 0.8.28; contract _Init {}' > template/src/_Init.sol \
  && forge build --root template --offline >/dev/null && rm -f template/src/_Init.sol)
mkdir -p /tmp/fresh /tmp/fresh2 /tmp/f2/a /tmp/f2/b
tar -xzf /outputs/assets/fresh_9000.tar.gz -C /tmp/fresh
tar -xzf /outputs/assets/fresh2_9050.tar.gz -C /tmp/fresh2
ls /tmp/fresh2/fresh2/*.json | sort | head -n 95 | xargs -I{} cp {} /tmp/f2/a/
ls /tmp/fresh2/fresh2/*.json | sort | tail -n +96 | xargs -I{} cp {} /tmp/f2/b/
PIDS=""
cd /tmp/old/competition/invariantgym
for job in fresh1:a:0:/tmp/fresh/a/fresh fresh1:b:1:/tmp/fresh/b/fresh fresh2:a:0:/tmp/f2/a fresh2:b:0:/tmp/f2/b; do
  IFS=: read set c s dir <<< "$job"
  python3 -m invariantgym.halo_eval --model ck12 --label ck12prompted --base-url $U --seed $s \
    --splits "" --targets $dir --system-extra prompts/strong_baseline.md --out $OUT/"$set"_ck12prompted_$c \
    > $OUT/"$set"_ck12prompted_$c.log 2>&1 &
  PIDS="$PIDS $!"; sleep 6
done
wait $PIDS || true
""".replace("@OLD@", OLD_SX)
elif args.what == "think2":
    # thinking-on check again, with call diagnostics (finish reason, empty answers, request errors), fewer
    # concurrent requests and a 1 h request timeout: the first run lost answers to the 900 s timeout or to the
    # token budget and could not tell which. Both runs are reported (PREREG_stageC.md, addendum).
    timeout = args.timeout or "180m"
    WORK = r"""
pip install -q datasets 'lm_eval[ifeval]' langdetect immutabledict nltk
python3 -c "import nltk; nltk.download('punkt_tab', quiet=True)"
PIDS=""
for ml in google/gemma-4-26B-A4B-it:base ck12:ck12; do
  m=${ml%%:*}; l=${ml##*:}
  IGYM_THINKING=1 IGYM_TIMEOUT=3600 python3 -m invariantgym.general_check --model $m --label $l --base-url $U \
    --workers 24 --max-tokens 16384 --out $OUT/think2_$l > $OUT/think2_$l.log 2>&1 &
  PIDS="$PIDS $!"; sleep 5
done
wait $PIDS || true
"""
elif args.what == "cleantrain":
    timeout = args.timeout or "90m"
    script = r"""set -x
export HF_HOME=/tmp/hf HF_XET_HIGH_PERFORMANCE=1
OUT=/outputs/evals/@RUN@; mkdir -p $OUT
mkdir -p /tmp/halo && tar -xzf /outputs/assets/halo_work_@H@.tar.gz -C /tmp/halo
cd /tmp/halo
# which interpreters a plain shell and a login shell see in the public image
{ echo "plain: $(bash -c 'command -v python; command -v python3; echo $PATH')"; echo "login: $(bash -lc 'command -v python; command -v python3; echo $PATH')"; } | tee $OUT/python_check.txt
{ ls /workspace /workspace/halo | head -40; ls /workspace/scripts/training 2>&1; } > $OUT/image_layout.txt 2>&1
t0=$(date +%s)
FT=$(python3 -c 'import yaml;print(yaml.safe_load(open("competition/submission.yaml"))["finetune"]["command"])')
echo "finetune.command: $FT" | tee $OUT/finetune_command.txt
bash -c "$FT" > $OUT/finetune_command.log 2>&1
echo "finetune_command rc=$? secs=$(( $(date +%s) - t0 ))" | tee $OUT/timing.txt
find / -path /proc -prune -o -name adapter_model.safetensors -newer $OUT/python_check.txt -print 2>/dev/null | grep -v ^/outputs | head -20 | tee $OUT/adapters_written.txt
for f in $(cat $OUT/adapters_written.txt); do sha256sum $f; ls -la $(dirname $f); done | tee -a $OUT/adapters_written.txt
find / -path /proc -prune -o -name trainer_state.json -newer $OUT/python_check.txt -print 2>/dev/null | grep -v ^/outputs | while read f; do cp $f $OUT/$(basename $(dirname $f))_trainer_state.json; done
echo DONE
""".replace("@RUN@", RUN).replace("@H@", head)
else:
    timeout = args.timeout or "170m"
    script = r"""set -ex
export HF_HOME=/tmp/hf HF_XET_HIGH_PERFORMANCE=1
OUT=/outputs/evals/@RUN@; mkdir -p $OUT
mkdir -p /tmp/halo && tar -xzf /outputs/assets/halo_work_@H@.tar.gz -C /tmp/halo
cd /tmp/halo
ls competition/invariantgym | head; git --version || true
T() { local name=$1; shift; local t0=$(date +%s); set +e; bash -c "$*" > $OUT/$name.log 2>&1; local rc=$?; set -e
      echo "$name rc=$rc secs=$(( $(date +%s) - t0 ))" | tee -a $OUT/timing.txt; }
# the submission's commands, verbatim from competition/submission.yaml
T run_command "cd /tmp/halo && cd competition/invariantgym && bash scripts/eval.sh --model tuned --seed 0 --out results/tuned_s0"
cp -r competition/invariantgym/results/tuned_s0 $OUT/tuned_s0 || true
T eval_command_base "cd /tmp/halo && cd competition/invariantgym && bash scripts/eval.sh --model base --seed 0 --out results/base_s0"
cp -r competition/invariantgym/results/base_s0 $OUT/base_s0 || true
T finetune_command "cd /tmp/halo && hf download olaphlol/invariantgym-selfdistill-sft --repo-type dataset --local-dir /tmp/igym-sft && PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True python scripts/training/sft.py competition/invariantgym/configs/sft-gemma4-26b-a4b-selfdistill-lora.yaml --dataset=/tmp/igym-sft/hf --chat_template=competition/invariantgym/configs/gemma4-nothink-sft.jinja --report_to=none"
find / -path /proc -prune -o -name adapter_model.safetensors -newer $OUT/timing.txt -print 2>/dev/null | grep -v ^/outputs | head -20 | tee $OUT/adapters_written.txt
cat $OUT/timing.txt
echo DONE
""".replace("@RUN@", RUN).replace("@H@", head)

if args.what not in ("cleanroom", "cleantrain"):
    script = (PREP + WORK + "\ncp /tmp/vllm.log $OUT/vllm.log\necho DONE\n").replace("@H@", head).replace("@RUN@", RUN)
if args.dry_run:
    print(script)
    raise SystemExit(0)

job = run_job(image=IMAGE_TRAIN if args.what == "cleantrain" else IMAGE, command=["bash", "-c" if args.what == "cleantrain" else "-lc", script], flavor="h200", timeout=timeout,
              name=f"igym-{RUN}", env={"HF_HOME": "/tmp/hf"},
              secrets={"HF_TOKEN": os.environ["HF_TOKEN"]},
              volumes=[Volume(type="bucket", source=BUCKET, mount_path="/outputs")])
print("JOB", job.id, job.url, "RUN", RUN)
