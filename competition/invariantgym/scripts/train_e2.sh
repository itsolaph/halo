#!/usr/bin/env bash
# Retrains the submitted adapter (e2_ep1) from the published data. Run from the Halo repo root on one GPU with 96 GB+
# (the submitted run: one H200 in Halo's public.ecr.aws/whitecircle/halo:hopper-1.3.0 image, about 4 minutes of SMPO;
# three retrains with the same library versions also ran on a 96 GB RTX PRO 6000).
#
# Two stages, the second of which this script runs:
#   1. ck12, a rank-64 SFT LoRA (scripts/train.sh; published as olaphlol/invariantgym-gemma4-26b-selfdistill).
#   2. Merge ck12 into google/gemma-4-26B-A4B-it on the CPU, train a rank-64 SMPO LoRA on the merged model for one epoch
#      (Halo's scripts/training/preference/smpo.py, configs/smpo-gemma4-26b-a4b-e2-lora.yaml) on the published
#      preference pairs (olaphlol/invariantgym-smpo-pref), then stack ck12 and the new LoRA into one rank-128 LoRA.
#      The two have the same scale (alpha/r = 2), so the stack is exact: serving it on the base model equals serving
#      the SMPO LoRA on the merged model. Serve it with vLLM --max-lora-rank 128 and thinking off (see eval.sh).
#
# Needs about 60 GB of host RAM and 110 GB of disk for the merge (the base model plus the merged copy, both bf16).
# Env: WORK (default /tmp/igym-e2) for downloads, the merged model and outputs; CK12_DIR to stack on a ck12 you
# retrained with scripts/train.sh (its checkpoint-12) instead of the published one. Extra arguments go to smpo.py.
# The result is $WORK/e2_ep1 (adapter_config.json + adapter_model.safetensors). GPU kernels are not deterministic, so
# a retrain does not reproduce the published file bit for bit; three retrains are scored in PREREG_stageE.md (Gate 2B).
set -euo pipefail
IG=competition/invariantgym
WORK=${WORK:-/tmp/igym-e2}
mkdir -p "$WORK"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True HF_XET_HIGH_PERFORMANCE=1

# The image also has a Halo installed at /workspace/halo. A script run by path puts its own folder first on sys.path,
# so `import halo` would pick the image's copy and mismatch this fork's smpo.py. Pin the fork's library.
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
echo "halo library: $(cd scripts/training/preference && python3 -c 'import halo, os; print(os.path.dirname(halo.__file__))')"
python3 -c 'import torch, transformers, trl, peft; print("torch", torch.__version__, "transformers", transformers.__version__, "trl", trl.__version__, "peft", peft.__version__)'
python3 "$IG/scripts/stack_lora.py" --self-test

# 1. Inputs: the ck12 adapter (weights and config only) and the preference pairs (the hf/ DatasetDict)
if [ -z "${CK12_DIR:-}" ]; then
  CK12_DIR=$WORK/ck12
  hf download olaphlol/invariantgym-gemma4-26b-selfdistill adapter_config.json adapter_model.safetensors \
    --local-dir "$CK12_DIR"
fi
hf download olaphlol/invariantgym-smpo-pref --repo-type dataset --include "hf/*" --local-dir "$WORK/pref"

# 2. Merge ck12 into the base on the CPU (bf16)
if [ ! -f "$WORK/merged_ck12/config.json" ]; then
  python3 "$IG/scripts/merge_ck12.py" --adapter "$CK12_DIR" --out "$WORK/merged_ck12"
fi

# 3. SMPO, one epoch. Halo's parser cannot take `dataset` from the command line (it may be a list), so the paths go
#    into a copy of the config.
python3 - "$IG/configs/smpo-gemma4-26b-a4b-e2-lora.yaml" "$WORK" "$PWD/$IG/configs/gemma4-nothink-sft.jinja" <<'EOF'
import sys, yaml
src, work, template = sys.argv[1], sys.argv[2], sys.argv[3]
cfg = yaml.safe_load(open(src))
cfg["model_name_or_path"] = f"{work}/merged_ck12"
cfg["dataset"] = f"{work}/pref/hf"
cfg["chat_template"] = template
cfg["output_dir"] = f"{work}/e2_smpo"
yaml.safe_dump(cfg, open(f"{work}/smpo_e2.yaml", "w"))
EOF
python3 scripts/training/preference/smpo.py "$WORK/smpo_e2.yaml" "$@"

# 4. Stack ck12 + the epoch-1 SMPO LoRA into one rank-128 LoRA
CKPT=$(ls -d "$WORK"/e2_smpo/checkpoint-* | sort -V | tail -n 1)
python3 "$IG/scripts/stack_lora.py" "$CK12_DIR" "$CKPT" "$WORK/e2_ep1"
sha256sum "$WORK/e2_ep1/adapter_model.safetensors"
rm -rf "$WORK/merged_ck12"
echo "done: $WORK/e2_ep1 (score it: cd $IG && bash scripts/eval.sh --model tuned --adapter-dir $WORK/e2_ep1)"
