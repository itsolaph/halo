# Stage D checks, written before the runs (6 Dec 2026)

None of this changes the headline. The submitted adapter stays checkpoint-12 (ck12, sha256 of
`adapter_model.safetensors` 1edbd0dd...a29f) and the pre-registered fresh number stays 34.9 -> 44.8. Two
questions are left after Stage C, and every result goes in the writeup whichever way it falls. One run each, no
reruns to improve a number. If a run breaks for infrastructure reasons (server crash, lost session) it is rerun
in full and the broken run is listed with its cause.

Platform, stated up front: these runs use a Google Colab GPU (RTX PRO 6000, or H100/A100 if that is what is
free) with `vllm==0.32.0` installed by pip and Halo's Gemma 4 chat template and reasoning parser, not the Halo
Docker image. The judge path is still the Halo image; Stage C showed the submission's own eval command there
lands on our numbers. vLLM is not bit-for-bit deterministic across GPUs, so these numbers are a second sample,
not a replay.

## D1. The same comparison on new contracts, with the grader judges will run

- Targets: new contracts from the four held-out generator families (escrow_fsm, tally_vote, interval_map,
  fixed_point), generator seeds 9100-9149, never used before. Generated with
  `python -m invariantgym.generate --families escrow_fsm,tally_vote,interval_map,fixed_point --seeds 9100:9150
  --split fresh`. Every target the generator keeps counts. The target set is hashed and committed before any
  model sees it.
- Eval code: InvariantGym HEAD at launch (with the dynamic-test-linking grader fix), `invariantgym.halo_eval`,
  the same module `scripts/eval.sh` calls.
- Arms: base `google/gemma-4-26B-A4B-it`; ck12 (the submitted adapter); prompted base (base plus
  `prompts/strong_baseline.md`, the Stage C prompt, unchanged).
- Decoding: seeds 0, 1, 2 for every arm, thinking off, temperature 0.6, 3 turns, 24 mutants per episode, same
  as every other eval.
- Numbers: kill rate per arm and seed; ck12 minus base and ck12 minus prompted base, paired per target (mean
  over the three seeds), bootstrap over targets (10,000 resamples), 95% CI, two-sided sign-flip permutation p.
- Reading: ck12 minus base is the replication of the headline effect on the fixed grader. ck12 minus prompted
  base is a second, larger test of Stage C's open question (there +2.9, CI -3.2 to +8.9). If its CI is above
  zero we say the fine-tune beats the prompt on this set; if it includes zero we say again that a prompt
  matches it. Neither result is pooled with the pre-registered 380 into a new headline.

## D2. Is the thinking-on drop a budget artefact?

- Stage C (think2) with a 16,384-token budget: ck12 ran out of budget more often than base and scored up to 13
  points lower on IFEval and GSM8K.
- Rerun of the same check with twice the budget: `IGYM_THINKING=1 IGYM_TIMEOUT=3600 python -m
  invariantgym.general_check --max-tokens 32768 --only ifeval,gsm8k` (all 541 IFEval prompts, the same 500
  GSM8K items), base and ck12, server `--max-model-len 40960`.
- Numbers: accuracy per benchmark and model; share of items that hit the budget; accuracy on items both models
  finished; sign test on discordant items.
- Reading: if at 32k the ck12 minus base gap on both benchmarks is within 3 points, the 16k drop was the budget,
  and the writeup says so with the numbers. If a gap above 3 points remains, the writeup says thinking on
  costs the adapter real accuracy, not only tokens. Either way the recommendation to serve thinking off stays.

## Not done

- No new training, no new checkpoint, no change to the adapter or to `submission.yaml` numbers.
- No pooling of D1 with earlier fresh sets into the headline.

## Target set, fixed before any model ran

191 contracts kept by the generator. `stageD/targets_sha256.txt` lists each file; its own sha256 is `044af42caff395bb89263fe48a5dae14ade48275a50c58ee531a728c01951ca1`.

## D1 result (added after the run, 6 Dec)

Colab RTX PRO 6000, 2026-12-05 23:24 to 2026-12-06 02:25 UTC, one run, no restarts. 191 targets x 3 arms x 3 seeds,
all 1,719 episodes completed. Rows in `stageD/d1/`, numbers from `stageD/score_d1.py` (`stageD/d1_result.json`).

| arm | seed 0 | seed 1 | seed 2 | mean |
|---|---|---|---|---|
| base | 38.3 | 34.9 | 37.8 | 37.0 |
| ck12 | 45.0 | 46.1 | 45.9 | 45.7 |
| base + prompt | 34.4 | 45.5 | 45.9 | 42.0 |

- ck12 minus base: +8.7 pp, 95% CI +3.7 to +13.6, p 0.0005. The headline effect replicates on new contracts with the
  fixed grader, at about the same size (pre-registered: +9.9).
- ck12 minus prompted base: +3.7 pp, 95% CI -1.9 to +9.2, p 0.19. The interval includes zero, so as pre-registered:
  a prompt still matches the fine-tune on this set. The point estimate is close to Stage C's (+2.9).
- The prompted arm swings 11 points between seeds (34.4 to 45.9); ck12 stays within 1.1. Seed 0 of the prompted arm
  lost most of its escrow_fsm contracts (7 of 50 scored above zero, against 17 and 20 on the other seeds). Reported
  as it fell, not rerun.
- By family, the prompt wins clearly on fixed_point (67.2 vs 50.7) and loses on escrow_fsm (24.2 vs 39.4).

## D2 result (added after the run, 6 Dec)

Colab RTX PRO 6000, 2026-12-06 00:52 to 08:15 UTC, one run, no restarts, no request errors. Rows in `stageD/d2/`,
numbers from `stageD/score_d2.py` (`stageD/d2_result.json`). Thinking on, greedy, 32,768-token budget.

| | IFEval strict, base | ck12 | GSM8K, base | ck12 |
|---|---|---|---|---|
| accuracy | 73.2 | 63.0 | 79.2 | 65.0 |
| hit the budget | 22.9% | 34.2% | 19.2% | 34.2% |
| accuracy on items that finished | 95.0 | 95.8 | 98.0 | 98.8 |
| right only for this model | 79 | 24 | 83 | 12 |

- The gap is above the pre-registered 3 points on both benchmarks (-10.2 and -14.2, sign test p < 0.001), so the
  budget-artefact explanation is rejected. Doubling the budget from 16,384 barely moved anything: ck12's budget hits
  went from 194 to 185 (IFEval) and 175 to 171 (GSM8K), base's from 121 to 124 and 105 to 96.
- What the numbers do show: when ck12 finishes its reasoning it is as accurate as base, or slightly better. The
  cost is that with thinking on it fails to stop reasoning on about a third of prompts, against a fifth for base,
  and an answer that never arrives scores zero. That is a real cost of the adapter in thinking mode, not a budget
  setting. The adapter was trained and scored with thinking off, and must be served that way.
