# Submission

## Track

- Track: ft-gemma
- Model: google/gemma-4-26B-A4B-it
- Category (optimization tracks): n/a
- Reference row (optimization tracks): n/a
- Best-use tracks: white-circle, openrouter, nebius
- Team lead: @itsolaph
- Branch of the public fork that holds the final code: work

## What changed and why

InvariantGym (`competition/invariantgym`) is a Halo environment. The model reads a Solidity contract and writes a Foundry test suite. The suite must compile and pass, then forge runs it against 24 Gambit mutants, and the score is the share it kills. There is no LLM judge.

The adapter comes from two Halo steps on the model's own graded work.

- Step 1 (ck12) is SFT of a rank-64 LoRA for one epoch on 262 rows: the GRPO suites that kill at least 80% of mutants, plus 26 general chat rows.
- Step 2 uses 377 preference pairs. In 300 of them ck12 first failed and then passed on the same training contract. 52 come from the Round-1 rollouts and 25 are White Circle clean-vs-hollow pairs. ck12 is merged into the base, a rank-64 LoRA is trained on the pairs for one epoch of Halo SMPO, and the two LoRAs are stacked exactly into one rank-128 adapter.

SFT only shows the model good files. The preference step also pushes it away from its own failing ones.

## Result

The headline is Stage E: 194 new contracts from the four held-out families (generator seeds 9200-9250), drawn after the adapter was frozen, scored over 3 seeds with thinking off. The switch rule was pre-registered in `competition/selfdistill/PREREG_stageE.md`.

- Kill rate: base 33.74, base with a strong system prompt 42.04, ck12 39.81, this adapter 47.61. Paired gains are +13.9, +5.6 and +7.8 points, all with 95% CIs above 0.
- Final suite passes 39.2 -> 53.8. Final file compiles 72.0 -> 82.8.
- Three retrains with new training seeds score 55.78, 50.56 and 50.43 at decoding seed 0, against 38.92 for ck12.
- Thinking off: IFEval strict 89.46 -> 88.72, GSM8K 96.6 -> 96.6, MMLU 83.6 -> 83.2, BFCL simple 95.75 -> 96.0.
- Thinking on (32,768 tokens): IFEval 89.0 -> 67.0, GSM8K 88.0 -> 67.0. Serve the adapter with thinking off.

`result.baseline/value` is `unseen_families` (111 contracts, 3 seeds), the split `eval_command` runs: base 32.04, this adapter 55.19 (seeds 0, 1, 2: 32.70, 26.50, 36.94 against 53.34, 57.17, 55.07). They come from a clean-room rerun of the manifest commands on an archive of this branch, with the fixed grader. ck12 was picked on that split, so it flatters this adapter's first half; the Stage E contracts above are the fair test. ck12 alone scored 35.4 -> 53.7 there with the old grader, and 34.9 -> 44.8 on 380 fresh contracts.

## How to reproduce

```bash
cd competition/invariantgym && bash scripts/eval.sh --model tuned --seed 0 --out results/tuned_s0
```

- `--model tuned` pulls this adapter from the Hub and serves it with thinking off and `--max-lora-rank 128`.
- `--model base` scores the base model, `--model ck12` scores step 1, and `--seed 1` or `--seed 2` sets the seed.
- `--fresh 9200:9250` regenerates the Stage E contracts, and `--system-extra prompts/strong_baseline.md` adds the strong prompt.

The eval needs one H200; the Stage E runs used a 96 GB RTX PRO 6000. On one H200 a seed takes 14 to 18 minutes for base and 17 to 26 for this adapter, downloads and server start included.

Training runs `finetune.command` (`scripts/train_e2.sh`) on one H200 in Halo's `hopper-1.3.0` image. It downloads ck12 and the pairs from the Hub, merges ck12, runs Halo's `smpo.py` for one epoch and stacks the LoRAs; keep `e2_ep1`. Step 1 is `scripts/train.sh`, keeping `checkpoint-12`. A clean-room run of it took 7.5 minutes. The adapter it wrote isn't byte-identical to the published one, same as with the step-1 retrain, and scores 53.33 on `unseen_families` over the same three seeds, against 55.19.

## What it builds on

Gambit (Certora, Apache-2.0) for mutants, forge-std (MIT/Apache-2.0), nine OpenZeppelin Contracts 5.4.0 libraries (MIT) as training targets, and Halo's SMPO trainer for step 2. The same entries are in `builds_on`.

## Limits

- The generated contracts are small single-file components from 14 templates. On 75 real OpenZeppelin, Solady and solmate files (pre-registered Stage F, 3 seeds) this adapter kills 11.3% of mutants, against 4.9% for base, 7.3% with the strong prompt and 4.4% for ck12. Its lead over the strong prompt (+4.0, CI -0.4 to +8.4) isn't significant, and on 44 of the 84 Stage F contracts none of the four setups kills a single mutant.
- 46% of Stage E episodes still end without a passing suite.
- Thinking on costs about 22 points on IFEval and 21 on GSM8K.
- The strong prompt still wins on one family (fixed_point), and the adapter's lead over it is thin.
- Only 25 of the 377 pairs compare two passing suites.
- Retrains spread over 5.4 points.
- GRPO alone, teacher distillation and a second self-distillation round did not help; they are reported as negative results.
- vLLM with LoRA is not bit-reproducible.
- The Stage E scoring ran on Colab (pip vLLM 0.32.0 with Halo's patches), not inside the Halo image.

## Acknowledgment

- Rules read and accepted by: @itsolaph, 2026-12-05
