#!/usr/bin/env bash
# Retrains the submitted adapter from the published dataset. Run from the Halo repo root, one GPU.
# The config trains 3 epochs and saves one checkpoint per epoch; the submitted adapter is checkpoint-12 (epoch 1).
# Halo's parser cannot take `dataset` from the command line (it may be a list), so it goes into a copy of the config.
set -euo pipefail
IG=competition/invariantgym
DATA=${DATA:-/tmp/igym-sft}
hf download olaphlol/invariantgym-selfdistill-sft --repo-type dataset --local-dir "$DATA"
python3 - "$IG/configs/sft-gemma4-26b-a4b-selfdistill-lora.yaml" "$DATA" <<'EOF'
import sys, yaml
src, data = sys.argv[1], sys.argv[2]
cfg = yaml.safe_load(open(src))
cfg["dataset"] = f"{data}/hf"
yaml.safe_dump(cfg, open(f"{data}/sft.yaml", "w"))
EOF
# The image also has a Halo installed at /workspace/halo. A script run by path puts its own folder first on sys.path,
# so `import halo` would pick the image's copy and mismatch this fork's sft.py. Pin the fork's library.
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
SFT=scripts/training/sft.py
echo "halo library: $(cd scripts/training && python3 -c 'import halo, os; print(os.path.dirname(halo.__file__))')"
PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True python3 "$SFT" "$DATA/sft.yaml" \
  --chat_template="$PWD/$IG/configs/gemma4-nothink-sft.jinja" --report_to=none "$@"
