#!/bin/bash
# usage: launch.sh MODEL LABEL SET BUDGET_USD [run_frontier args...]    SET = gate2a | stageF
# One frontier model through the unchanged InvariantGym episode loop (../../invariantgym), graded on this machine.
# Targets are the full target files (with their mutants), checked against the hash lists before a run:
#   GATE2A_TARGETS  the 194 Gate 2A contracts (generator seeds 9200:9250), ../stageE_targets_gate2_sha256.txt
#   STAGEF_TARGETS  the 84 Stage F targets, ../stageF_targets_sha256.txt
# Grading env as in the Stage E/F runs: forge 1.8.5 in ~/.invariantgym (../../invariantgym/scripts/setup_toolchain.sh)
# and solc 0.8.28 from svm.
# API key: IGYM_API_KEY or NOUS_API_KEY from the environment, else the NOUS_API_KEY line of $IGYM_ENV_FILE (default ./.env).
# Output goes to <set>/<label>/ next to this script. A rerun resumes from rows.jsonl; for a committed run,
# copy extra.jsonl to rows.jsonl first.
set -euo pipefail
cd "$(dirname "$0")"
export PATH="$HOME/.invariantgym/bin:$PATH" INVARIANTGYM_FORGE="$HOME/.invariantgym/bin/forge" SVM_DIR="$HOME/.local/share/svm"
IGYM_API_KEY="${IGYM_API_KEY:-${NOUS_API_KEY:-}}"
if [ -z "$IGYM_API_KEY" ]; then
  IGYM_API_KEY="$(grep '^NOUS_API_KEY=' "${IGYM_ENV_FILE:-.env}" | head -1 | cut -d= -f2- | tr -d '"' | tr -d "'")"
fi
[ -n "$IGYM_API_KEY" ] || { echo "no API key (set NOUS_API_KEY or IGYM_ENV_FILE)"; exit 2; }
export IGYM_API_KEY
M=$1 L=$2 S=$3 B=$4; shift 4
case $S in
  gate2a) T=${GATE2A_TARGETS:?set GATE2A_TARGETS to the 194 Gate 2A target files}; O=gate2a ;;
  stageF) T=${STAGEF_TARGETS:?set STAGEF_TARGETS to the 84 Stage F target files}; O=stageF ;;
  *) echo "bad set $S"; exit 2 ;;
esac
mkdir -p "$O/$L"
exec nice -n 10 python3 -u run_frontier.py --model "$M" --label "$L" --targets "$T" --budget "$B" --out "$O/$L" "$@"
