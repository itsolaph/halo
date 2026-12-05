# Round 2 of self-distillation: rules written before any round-2 result

Written 4 Dec 2026, 22:50 WIB, while the rollout job (6b12e0005f905d98005605eb) is still loading the model.
No round-2 rollout, checkpoint or score exists yet.

## Why
Round 1 (checkpoint-12, one epoch on 273 rows from 75 contracts) still ends 51% of fresh episodes without a
passing suite, and more epochs on the same rows scored lower. Round 2 tests one change: more and more varied
verified rows, produced by the round-1 model itself.

## Data
- The round-1 model plays the eval protocol (3 turns, temperature 0.6, thinking off) on training-split targets
  only: the 217 already in the repo, plus up to 200 new ones drawn in the job from the 10 training generator
  families with seeds 1000-1019. Three decoding seeds (10, 11, 12) per target.
- An episode is kept when its final file passes on the original contract and kills at least 0.8 of its
  24-mutant sample, as graded in the rollout job by the same grader and the same per-target sample the eval uses.
- These episodes are added to the round-1 episodes. The row builder and its limits are unchanged (3 first-shot
  rows and 1 repair row per target, 18,000 characters, 10% general rows, 5% of targets held for validation).
- No target of the four held-out families (escrow_fsm, tally_vote, interval_map, fixed_point) is played.
  The White Circle checklist score exists only for the round-1 GRPO logs, so new episodes are not filtered by it.

## Training
Same config as round 1, from the base model, except 2 epochs instead of 3. Two checkpoints: epoch 1 and epoch 2.

## Selection (not the reported number)
Both checkpoints are scored on the old eval set (111 targets), decoding seeds 0 and 1. The one with the higher
mean kill rate goes on; an exact tie goes to epoch 1.

## Confirmation
- fresh2: held-out families, generator seeds 9050-9099, every target the generator keeps counts. Scored for the
  selected round-2 checkpoint, checkpoint-12 and the base model, decoding seed 0, in one job.
- fresh1 (the 190 targets of seeds 9000-9049): scored for the selected round-2 checkpoint with the same decoding
  seeds as before (chunk a seed 0, chunk b seed 1) and paired with the checkpoint-12 rows of job
  6b12d2c9dccc34da944dea0c. fresh1 was never used to choose anything in round 2.
- One run. No rerun to improve a number. Every number is reported whichever way it goes.

## Decision
The round-2 checkpoint replaces checkpoint-12 as the submission only if its mean kill rate over fresh1 + fresh2,
paired by target, is at least 2.0 points above checkpoint-12. Otherwise checkpoint-12 stays, and round 2 is
reported as a negative result.

## Added 4 Dec 2026, 23:20 WIB, after fresh2 was generated and before any round-2 score
- fresh2 holds 190 targets (escrow_fsm 50, tally_vote 50, interval_map 50, fixed_point 40). The generator
  skipped 10 fixed_point seeds (9052, 9053, 9061, 9069, 9074, 9083, 9087, 9088, 9092, 9097) because its own
  reference suite failed on the correct contract.
- One fresh2 target, gen_fixed_point_9091_5a6264, has the same contract source as gen_fixed_point_0009_5a6264 of
  the old eval set (same generator parameters, a different mutant list). It is a held-out contract and was never
  trained on, but the old eval set is the selection set. It stays in the pre-registered count (190); the
  comparison is also reported without it (189), and the decision uses the pre-registered count.
- No other fresh2 target shares a source with any target in the repo or in fresh1.

## Added 4 Dec 2026, 23:40 WIB, after the rollouts and before training finished (no round-2 score exists)
- Rollout job 6b12e0005f905d98005605eb: 1,101 episodes (217 repo targets x 3 seeds, 150 new targets x 3 seeds;
  the generator kept 150 of 200 draws). 614 episodes ended with a passing suite and were imported.
- Built set: 834 train rows and 42 validation rows from 309 targets (round 1: 262 and 11 from 75). No row is
  from a held-out family.
- "Old eval set (111 targets)" in the selection rule is the unseen_families split; the selection job scores
  that split only.
- Training job 6b12ea9a5f905d980056259e. The eval job is launched by selfdistill/round2/chain.sh only when both
  epoch checkpoints exist, and scored by selfdistill/round2/score_round2.py, both written before training ended.
- If any target lacks a round-2 row (for example a job timeout), there is no swap on partial data.

## Added 5 Dec 2026, 00:24 WIB, during selection, before any confirmation score exists
- Change of procedure, not of rules. The eval job 6b12ed6edccc34da944e3fc9 ran selection (two decoding seeds one
  after the other) and then the confirmation, and at the measured pace it would have hit its 75-minute limit
  before the confirmation finished. It is stopped as soon as all four selection summaries exist; nothing it
  wrote for fresh1 or fresh2 is read.
- The confirmation runs in a second job (hf_eval_round2_confirm.py), output under evals/round2c_d61955a: the
  same targets, models and decoding seeds, with fresh2 split into two halves of 95 so all evals run side by side.
- Known at this point: selection decoding seed 0 on the old eval set, epoch 1 = 0.471, epoch 2 = 0.441
  (checkpoint-12 had 0.563 on that seed; it was itself selected on this set). This does not change the rule.
- The confirmation is still one run, reported whichever way it goes.

## Result, 5 Dec 2026, 01:05 WIB (one run, not repeated)
- Selection on the old eval set (unseen_families, decoding seeds 0+1): epoch 1 = 0.478, epoch 2 = 0.468. Epoch 1 selected.
- 380 new targets, kill rate: base 0.350, checkpoint-12 0.448, round 2 0.415.
- Round 2 minus checkpoint-12, paired per target: -3.34 pp (95% CI -9.17 .. +2.38, p 0.27, W/L 108/124);
  without the shared contract (379 targets): -3.35 pp.
- Decision by the rule above: checkpoint-12 stays. Round 2 is reported as a negative result.
- checkpoint-12 minus base on fresh2 alone: +11.71 pp (CI +3.51 .. +19.63, p 0.0047); on all 380: +9.86 pp
  (CI +4.10 .. +15.65, p 0.0008).
- Full table: selfdistill/round2/score_round2.txt. Confirmation job 6b12f877dccc34da944e6846.
