#!/usr/bin/env bash
# Rebuild one target and rerun both reference models on it in parallel.
# usage: scripts/recal_one.sh <split> <target_id>
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH=
split=$1
tid=$2
[ "${SKIP_BUILD:-0}" = 1 ] || python3 -m invariantgym.build_targets --manifest corpus/manifest.json --corpus corpus --out targets --only "$tid" | tail -n 2
for m in anthropic/claude-sonnet-5.5 deepseek/deepseek-v4-pro-0813; do
  python3 -m invariantgym.eval_openai --targets "targets/$split" --only "$tid" --model "$m" --all-mutants \
    --ignore-killable --jobs 1 --temperature 0.3 --out "data/ref3_${tid}_$(basename "$m").jsonl" | grep kill= &
done
wait
