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
