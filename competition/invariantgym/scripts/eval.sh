#!/usr/bin/env bash
# One command that scores a model on InvariantGym, for the base model and the tuned adapter alike.
# Runs on the public Halo vLLM image on one GPU (H100/H200, 80 GB+): downloads the pinned Solidity toolchain,
# serves the model with vLLM, runs invariantgym.halo_eval, writes <out>/summary.json.
#
#   bash scripts/eval.sh --model base  --seed 0 --out results/base_s0
#   bash scripts/eval.sh --model tuned --seed 0 --out results/tuned_s0
#   bash scripts/eval.sh --model tuned --seed 0 --fresh 7000:7010 --out results/tuned_fresh   # new generator items
#
# Options: --model base|tuned|ck12 (default tuned), --seed N (0,1,2 reproduce the reported numbers), --out DIR,
# --splits LIST (unseen_families,curated,real_bugs), --fresh A:B (draw new targets from the 4 held-out
# generator families with seeds A..B-1 and score only those), --limit N (smoke test), --general (GSM8K/MMLU),
# --base-url URL (skip vLLM, use a running OpenAI-compatible server), --adapter REPO (Hub adapter for --model tuned,
# default below), --adapter-dir DIR (a local adapter instead, for example the output of scripts/train_e2.sh),
# --system-extra FILE (append FILE to the system prompt; with --model base and prompts/strong_baseline.md this is
# the prompted baseline).
#
# tuned is the submitted adapter: ck12 plus one epoch of SMPO, stacked into one rank-128 LoRA (scripts/train_e2.sh).
# ck12 is the rank-64 SFT adapter it builds on (scripts/train.sh). Either is served as the LoRA "tuned" with
# --max-lora-rank taken from the adapter's rank, and scored with thinking off (IGYM_THINKING=1 turns it on).
set -euo pipefail

HERE=$(cd "$(dirname "$0")/.." && pwd)
BASE=google/gemma-4-26B-A4B-it
ADAPTER=olaphlol/invariantgym-gemma4-26b-smpo
CK12=olaphlol/invariantgym-gemma4-26b-selfdistill
model=tuned; seed=0; out=""; splits="unseen_families,curated,real_bugs"; fresh=""; limit=0; general=""; url=""
adir=""; sx=""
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
    --adapter-dir) adir=$(cd "$2" && pwd); shift ;;
    --system-extra) sx=$2; shift ;;
    *) echo "unknown option $1" >&2; exit 2 ;;
  esac
  shift
done
case "$model" in
  base|tuned) ;;
  ck12) ADAPTER=$CK12 ;;
  *) echo "--model must be base, tuned or ck12" >&2; exit 2 ;;
esac
if [ -n "$sx" ]; then
  [ -f "$sx" ] || { echo "--system-extra: no such file: $sx" >&2; exit 2; }
  sx=$(cd "$(dirname "$sx")" && pwd)/$(basename "$sx")
fi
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
[ -z "$sx" ] || extra+=(--system-extra "$sx")

# 3. Serve the model unless a server was given
served=$BASE
if [ -z "$url" ]; then
  url=http://127.0.0.1:8000/v1
  lora=()
  if [ "$model" != base ]; then
    [ -n "$adir" ] || adir=$(python3 -c "from huggingface_hub import snapshot_download as s; print(s('$ADAPTER'))")
    # vLLM needs --max-lora-rank >= the adapter's rank (128 for the submitted adapter, 64 for ck12)
    rank=$(python3 -c "import json, sys; r = json.load(open(sys.argv[1] + '/adapter_config.json'))['r']; \
print(next(m for m in (8, 16, 32, 64, 128, 256, 512) if m >= r))" "$adir")
    lora=(--enable-lora --max-loras 1 --max-lora-rank "$rank" --lora-modules "tuned=$adir")
    served=tuned
  fi
  # Halo's Gemma 4 template as of Halo 12fac07e, the one every adapter here was trained against and scored with:
  # past model turns carry no thought channel and the generation prompt opens with the closed one, as in
  # configs/gemma4-nothink-sft.jinja. Halo 474e08e5 opens past model turns with the closed channel too, a render
  # the adapters never saw in training, so the copy is pinned here (byte-identical, git blob 0323ffdb).
  template=${IGYM_CHAT_TEMPLATE:-$HERE/configs/gemma4-reasoning-effort-12fac07e.jinja}
  think_val=false
  [ "${IGYM_THINKING:-0}" = "1" ] && think_val=true
  vllm serve "$BASE" --port 8000 --tensor-parallel-size 1 --gpu-memory-utilization 0.85 --dtype auto \
    --moe-backend triton --enable-prefix-caching "${lora[@]}" --chat-template "$template" \
    --default-chat-template-kwargs "{\"enable_thinking\": ${think_val}}" \
    --reasoning-parser gemma4 > "$out/vllm.log" 2>&1 &
  vpid=$!
  trap 'kill $vpid 2>/dev/null || true' EXIT
  for _ in $(seq 1 180); do curl -sf "${url%/v1}/health" >/dev/null 2>&1 && break; sleep 5; done
  curl -sf "${url%/v1}/health" >/dev/null || { tail -n 50 "$out/vllm.log"; exit 1; }
elif [ "$model" != base ]; then
  served=${IGYM_SERVED_NAME:-tuned}
fi

# 4. Score
cd "$HERE"
python3 -m invariantgym.halo_eval --model "$served" --label "$model" --base-url "$url" --seed "$seed" \
  --splits "$splits" --limit "$limit" --out "$out" "${extra[@]}" $general
