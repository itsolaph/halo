#!/bin/bash
# usage: resume.sh MODEL LABEL SET BUDGET_USD WORKERS [run_frontier args...]
# Starts or resumes one run with reasoning off under the shared grader cap (3 forge runs across all runs).
# Extra args go to run_frontier.py, e.g. --fallback-base-url https://openrouter.ai/api/v1 (key: OPENROUTER_API_KEY).
cd "$(dirname "$0")"
M=$1 L=$2 S=$3 B=$4 W=$5; shift 5
OFF='{"reasoning": {"enabled": false}}'
exec ./launch.sh "$M" "$L" "$S" "$B" --workers "$W" --grade-jobs 3 --grade-slots-dir "$PWD/.grade_slots" --extra-body "$OFF" "$@"
