"""Stage F (real-contract transfer, selfdistill/PREREG_stageF.md) on HF Jobs: one H200 job per decoding seed.

Moved here from Colab after the Colab runner got no GPU for 7+ hours (prereg, Deviation 1). Each job is the Colab
bundle (stageF/colab/stage/: setup.sh + serve.sh + run_stageF.sh) replayed on the public Halo vLLM image:
same target tarball, eval code, adapter parts (sha256-checked), chat template and serve flags; the job for seed s
runs the four arms (base, prompted, ck12, e2_ep1) of that seed side by side against one server, like one pass of
run_stageF.sh's seed loop. Rows go to bucket evals/<RUN>/stageF_transfer/ in run_stageF.sh's layout
(transfer_<arm>_s<seed>/{extra.jsonl,summary.json} + logs), which score_stageF.py reads unchanged.

  HF_TOKEN=... python hf_eval_stageF.py --upload --seeds         # only upload the bundle + prereg to the bucket
  HF_TOKEN=... python hf_eval_stageF.py --dry-run --seeds 0      # print the job script for seed 0
  HF_TOKEN=... python hf_eval_stageF.py --seeds 0 1 2            # launch one job per seed
"""
import argparse
import hashlib
import os
from pathlib import Path

from huggingface_hub import HfApi, Volume, run_job

BUCKET = "olaphlol/halo-runs"
IMAGE = "public.ecr.aws/whitecircle/halo:vllm-0.32.0-1.3.0"
HERE = Path(__file__).resolve().parent
STAGE = HERE / "stageF" / "colab" / "stage"
PREREG = HERE / "stageF" / "PREREG_stageF.md"
SHAS = HERE / "stageF" / "targets_stageF_sha256.txt"
RUN = "stageF_transfer_h200"
BUNDLE = ["halo_bits.tgz", "igym.tgz", "targets_stageF.tgz", "ck12.part00", "ck12.part01", "ck12_adapter_config.json",
          "e2_ep1.part00", "e2_ep1.part01", "e2_ep1.part02", "e2_ep1.part03", "e2_adapter_config.json"]

ap = argparse.ArgumentParser()
ap.add_argument("--seeds", nargs="*", type=int, default=[0, 1, 2])
ap.add_argument("--upload", action="store_true", help="upload the bundle + prereg to assets/stageF/ first")
ap.add_argument("--timeout", default="100m")
ap.add_argument("--dry-run", action="store_true")
args = ap.parse_args()
api = HfApi(token=os.environ["HF_TOKEN"])

if args.upload:
    adds = [(str(STAGE / n), f"assets/stageF/{n}") for n in BUNDLE]
    adds += [(str(PREREG), "assets/stageF/PREREG_stageF.md"), (str(SHAS), "assets/stageF/targets_stageF_sha256.txt")]
    for src, dst in adds:
        print("upload", dst, Path(src).stat().st_size, hashlib.sha256(Path(src).read_bytes()).hexdigest()[:16], flush=True)
    api.batch_bucket_files(BUCKET, add=adds)
    have = {f.path: getattr(f, "size", None) for f in api.list_bucket_tree(BUCKET, prefix="assets/stageF/", recursive=True)}
    bad = [dst for src, dst in adds if have.get(dst) != Path(src).stat().st_size]
    print("uploaded", len(adds) - len(bad), "of", len(adds), "size mismatch:", bad, flush=True)
    if bad:
        raise SystemExit(1)

SCRIPT = r"""set -ex
export HF_HOME=/tmp/hf HF_XET_HIGH_PERFORMANCE=1
S=/outputs/assets/stageF
OUT=/outputs/evals/@RUN@/stageF_transfer
s=@SEED@
mkdir -p $OUT
W=/tmp/w; mkdir -p $W/halo $W/invariantgym $W/targets_stageF $W/ad/ck12 $W/ad/e2_ep1
cd $W
# setup.sh, Colab paths -> job paths
tar -xzf $S/halo_bits.tgz -C halo
tar -xzf $S/igym.tgz -C invariantgym
tar -xzf $S/targets_stageF.tgz -C targets_stageF
echo "9d9f9c7f0c73181056dda2d4b868bbc5d80a9a8a1503ec11e851f56a9c78a15c  $S/targets_stageF_sha256.txt" | sha256sum -c
(cd targets_stageF && sha256sum -c --quiet $S/targets_stageF_sha256.txt)
test "$(ls targets_stageF/*.json | wc -l)" = 84
cat $S/ck12.part* > ad/ck12/adapter_model.safetensors
cp $S/ck12_adapter_config.json ad/ck12/adapter_config.json
echo "1edbd0dd840fb1f25ea21d7ec3d22046d77e4a50b7121980c43c3f3ca523a29f  ad/ck12/adapter_model.safetensors" | sha256sum -c
cat $S/e2_ep1.part* > ad/e2_ep1/adapter_model.safetensors
cp $S/e2_adapter_config.json ad/e2_ep1/adapter_config.json
echo "fdda496495de343117e6feaaa13dbd8dffb4e5abcbb79f63bea7bcbbff49b3bd  ad/e2_ep1/adapter_model.safetensors" | sha256sum -c
# serve.sh (same flags and env; the image already carries Halo's vLLM patches). Thinking stays off (IGYM_THINKING unset).
unset IGYM_THINKING
export VLLM_USE_FLASHINFER_SAMPLER=0 VLLM_ENFORCE_STRICT_TOOL_CALLING=0
{ date -u +%FT%TZ; sha256sum $S/* ad/*/adapter_model.safetensors; nproc; free -g | head -2; df -h /tmp | tail -1;
  nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv; python3 -c "import vllm; print('vllm', vllm.__version__)";
  env | grep -E '^(VLLM_|PYTHONPATH|IGYM_)' | sort; } > $OUT/env_s$s.txt 2>&1 || true
cat $OUT/env_s$s.txt
vllm serve google/gemma-4-26B-A4B-it --port 8000 --tensor-parallel-size 1 \
  --gpu-memory-utilization 0.85 --dtype auto --max-model-len 32768 \
  --moe-backend triton --enable-prefix-caching --enable-lora --max-loras 2 --max-lora-rank 128 \
  --lora-modules ck12=$W/ad/ck12 e2_ep1=$W/ad/e2_ep1 \
  --chat-template $W/halo/jinja-templates/gemma4/gemma4-reasoning-effort.jinja --reasoning-parser gemma4 > /tmp/vllm.log 2>&1 &
VP=$!; trap "kill $VP 2>/dev/null || true" EXIT
cd $W/invariantgym
eval "$(bash scripts/setup_toolchain.sh | tail -n 1)"
mkdir -p template/src
echo 'pragma solidity 0.8.28; contract _Init {}' > template/src/_Init.sol
forge build --root template --offline >/dev/null
rm -f template/src/_Init.sol
# run_stageF.sh, one pass of its seed loop
for i in $(seq 1 180); do curl -sf http://127.0.0.1:8000/health >/dev/null 2>&1 && break; sleep 10; done
curl -sf http://127.0.0.1:8000/health >/dev/null || { tail -n 80 /tmp/vllm.log; exit 1; }
grep -i -e lora -e 'max_model_len' -e 'Maximum concurrency' /tmp/vllm.log | tail -n 8 || true
curl -sf http://127.0.0.1:8000/v1/models | head -c 600; echo
U=http://127.0.0.1:8000/v1
date -u +%FT%TZ > $OUT/started_s$s.txt
export PYTHONUNBUFFERED=1
PIDS=""
for arm in base:google/gemma-4-26B-A4B-it: prompted:google/gemma-4-26B-A4B-it:prompts/strong_baseline.md ck12:ck12: e2_ep1:e2_ep1:; do
  IFS=: read l m sx <<< "$arm"
  # same halo_eval call as run_stageF.sh; the log also goes to the job's stdout (prefixed with the arm) for monitoring
  ( set -o pipefail; python3 -m invariantgym.halo_eval --model "$m" --label "$l" --base-url "$U" --seed "$s" --splits "" --workers 8 \
      --targets $W/targets_stageF ${sx:+--system-extra "$sx"} --out "$OUT/transfer_${l}_s${s}" 2>&1 \
      | tee "$OUT/transfer_${l}_s${s}.log" | sed -u "s/^/[$l s$s] /" ) &
  PIDS="$PIDS $!"
  sleep 5
done
set +e
for p in $PIDS; do wait $p; echo "arm pid $p rc=$?"; done
set -e
date -u +%FT%TZ > $OUT/finished_s$s.txt
cp /tmp/vllm.log $OUT/vllm_s$s.log
for l in base prompted ck12 e2_ep1; do echo "$l $(wc -l < $OUT/transfer_${l}_s${s}/extra.jsonl 2>/dev/null)"; done
echo DONE
"""

for s in args.seeds:
    script = SCRIPT.replace("@RUN@", RUN).replace("@SEED@", str(s))
    if args.dry_run:
        print(script)
        continue
    job = run_job(image=IMAGE, command=["bash", "-lc", script], flavor="h200", timeout=args.timeout,
                  name=f"igym-{RUN}_s{s}", env={"HF_HOME": "/tmp/hf"},
                  secrets={"HF_TOKEN": os.environ["HF_TOKEN"]},
                  volumes=[Volume(type="bucket", source=BUCKET, mount_path="/outputs")])
    print("JOB", s, job.id, job.url, "RUN", RUN, flush=True)
