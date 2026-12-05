#!/bin/bash
# Round 2, after training: wait for selection, stop the selection job, run the confirmation job, score.
# Usage: bash selfdistill/round2/chain2.sh SELECTION_JOB_ID
cd "$(dirname "$0")/../.." || exit 1
set -a; . ./.env 2>/dev/null; set +a
D=selfdistill/round2
U="uv run --no-project --with huggingface_hub>=1.8.0 python3"
$U $D/wait_selection.py "$1" 2>&1 | grep -v "Processing\|Download\|^$\|\.\.\." > $D/chain_sel.log
cat $D/chain_sel.log
SEL=$(tail -n 1 $D/chain_sel.log)
case "$SEL" in r2e1|r2e2) ;; *) echo "NO SELECTION, confirmation not launched"; exit 1;; esac
date
$U hf_eval_round2_confirm.py --sel $SEL > $D/chain_confirm_launch.log 2>&1
JOB=$(grep "^JOB" $D/chain_confirm_launch.log | awk '{print $2}')
[ -n "$JOB" ] || { echo "CONFIRM LAUNCH FAILED"; tail -n 5 $D/chain_confirm_launch.log; exit 1; }
echo "confirmation job $JOB"
$U $D/wait_pull.py "$JOB" evals/round2c_d61955a $D/eval > $D/chain_confirm.log 2>&1
grep "^waited\|^job\|^downloaded" $D/chain_confirm.log
date
python3 $D/score_round2.py 2>&1 | tee $D/score_round2.txt
