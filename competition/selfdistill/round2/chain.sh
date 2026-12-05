#!/bin/bash
# Round 2: wait for the training job, check both epoch checkpoints exist, launch the eval job, wait, score.
# Usage: bash selfdistill/round2/chain.sh TRAIN_JOB_ID
cd "$(dirname "$0")/../.." || exit 1
set -a; . ./.env 2>/dev/null; set +a
D=selfdistill/round2
U="uv run --no-project --with huggingface_hub>=1.8.0 python3"
$U $D/wait_pull.py "$1" logs/sft-selfdistill-r2 $D/trainlog > $D/chain_train.log 2>&1
grep "^waited\|^job" $D/chain_train.log
grep -q "stage COMPLETED" $D/chain_train.log || { echo "TRAIN NOT COMPLETED, eval not launched"; exit 1; }
grep -o "Num examples = [0-9]*" $D/trainlog/train.log | head -n 1
grep -o "'eval_loss': '[0-9.]*'" $D/trainlog/train.log | tr '\n' ' '; echo
grep -o "'train_runtime': '[0-9.]*'" $D/trainlog/train.log | tail -n 1
CK=$($U $D/count_ck.py 2>/dev/null | tail -n 1)
echo "checkpoints: $CK"
[ "${CK%% *}" -ge 2 ] 2>/dev/null || { echo "FEWER THAN 2 CHECKPOINTS, eval not launched"; exit 1; }
date
$U hf_eval_round2.py > $D/chain_eval_launch.log 2>&1
JOB=$(grep "^JOB" $D/chain_eval_launch.log | awk '{print $2}')
[ -n "$JOB" ] || { echo "EVAL LAUNCH FAILED"; tail -n 5 $D/chain_eval_launch.log; exit 1; }
echo "eval job $JOB"
$U $D/wait_pull.py "$JOB" evals/round2_d61955a $D/eval > $D/chain_eval.log 2>&1
grep "^waited\|^job\|^downloaded" $D/chain_eval.log
date
python3 $D/score_round2.py 2>&1 | tee $D/score_round2.txt
