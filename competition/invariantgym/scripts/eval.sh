#!/usr/bin/env bash
# One command that scores a model on InvariantGym, for the base model and the tuned adapter alike.
# Runs on the public Halo vLLM image on one GPU (H100/H200, 80 GB+): downloads the pinned Solidity toolchain,
# serves the model with vLLM, runs invariantgym.halo_eval, writes <out>/summary.json.
#
#   bash scripts/eval.sh --model base  --seed 0 --out results/base_s0
#   bash scripts/eval.sh --model tuned --seed 0 --out results/tuned_s0
#   bash scripts/eval.sh --model tuned --seed 0 --fresh 7000:7010 --out results/tuned_fresh   # new generator items
#
# Options: --model base|tuned (default tuned), --seed N (0,1,2 reproduce the reported numbers), --out DIR,
# --splits LIST (unseen_families,curated,real_bugs), --fresh A:B (draw new targets from the 4 held-out
# generator families with seeds A..B-1 and score only those), --limit N (smoke test), --general (GSM8K/MMLU),
# --base-url URL (skip vLLM, use a running OpenAI-compatible server), --adapter REPO (default below).
set -euo pipefail

HERE=$(cd "$(dirname "$0")/.." && pwd)
BASE=google/gemma-4-26B-A4B-it
ADAPTER=olaphlol/invariantgym-gemma4-26b-selfdistill
model=tuned; seed=0; out=""; splits="unseen_families,curated,real_bugs"; fresh=""; limit=0; general=""; url=""
while [ $# -gt 0 ]; do
  case "$1" in
    --model) model=$2; shift ;;
    --seed) seed=$2; shift ;;
    --out) out=$2; shift ;;
    --splits) splits=$2; shift ;;
    --fresh) fresh=$2; shift ;;
    --limit) limit=$2; shift ;;
    --general) general=--general ;;
    --base-url) url=$2; shift ;;
    --adapter) ADAPTER=$2; shift ;;
    *) echo "unknown option $1" >&2; exit 2 ;;
  esac
  shift
done
out=${out:-results/${model}_s${seed}}
mkdir -p "$out"
out=$(cd "$out" && pwd)

# 1. Toolchain (forge, solc 0.8.28, gambit): ~30 s of downloads, checksummed
eval "$(bash "$HERE/scripts/setup_toolchain.sh" | tail -n 1)"
mkdir -p "$HERE/template/src"
echo 'pragma solidity 0.8.28; contract _Init {}' > "$HERE/template/src/_Init.sol"
forge build --root "$HERE/template" --offline >/dev/null
rm -f "$HERE/template/src/_Init.sol"

# 2. Optional fresh items from the generator (held-out families only; never in training)
extra=()
if [ -n "$fresh" ]; then
  python3 -m invariantgym.generate --families escrow_fsm,tally_vote,interval_map,fixed_point --seeds "$fresh" \
    --split fresh --out "$out/targets" --jobs "$(nproc)"
  extra=(--targets "$out/targets/fresh"); splits=""
fi

# 3. Serve the model unless a server was given
served=$BASE
if [ -z "$url" ]; then
  url=http://127.0.0.1:8000/v1
  lora=()
  if [ "$model" = tuned ]; then
    adir=$(python3 -c "from huggingface_hub import snapshot_download as s; print(s('$ADAPTER'))")
    lora=(--enable-lora --max-loras 1 --max-lora-rank 64 --lora-modules "tuned=$adir")
    served=tuned
  fi
  # Halo's Gemma 4 template, the one used in training (this folder sits at competition/invariantgym in Halo)
  template=${IGYM_CHAT_TEMPLATE:-$HERE/../../jinja-templates/gemma4/gemma4-reasoning-effort.jinja}
  vllm serve "$BASE" --port 8000 --tensor-parallel-size 1 --gpu-memory-utilization 0.85 --dtype auto \
    --moe-backend triton --enable-prefix-caching "${lora[@]}" --chat-template "$template" \
    --reasoning-parser gemma4 > "$out/vllm.log" 2>&1 &
  vpid=$!
  trap 'kill $vpid 2>/dev/null || true' EXIT
  for _ in $(seq 1 180); do curl -sf "${url%/v1}/health" >/dev/null 2>&1 && break; sleep 5; done
  curl -sf "${url%/v1}/health" >/dev/null || { tail -n 50 "$out/vllm.log"; exit 1; }
elif [ "$model" = tuned ]; then
  served=${IGYM_SERVED_NAME:-tuned}
fi

# 4. Score
cd "$HERE"
python3 -m invariantgym.halo_eval --model "$served" --label "$model" --base-url "$url" --seed "$seed" \
  --splits "$splits" --limit "$limit" --out "$out" "${extra[@]}" $general
