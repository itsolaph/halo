#!/bin/bash
# usage: resume.sh MODEL LABEL SET BUDGET_USD WORKERS
# Starts or resumes one run with reasoning off under the shared grader cap (3 forge runs across all runs).
cd "$(dirname "$0")"
M=$1 L=$2 S=$3 B=$4 W=$5
OFF='{"reasoning": {"enabled": false}}'
exec ./launch.sh "$M" "$L" "$S" "$B" --workers "$W" --grade-jobs 3 --grade-slots-dir "$PWD/.grade_slots" --extra-body "$OFF"
