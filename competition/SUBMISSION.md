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

InvariantGym (`competition/invariantgym`) is a Halo environment where the model reads a Solidity contract and writes a Foundry test suite. The suite has to compile and pass on the real contract, then it runs against 24 Gambit mutants, and the score is the share it kills. Forge does the scoring, with no LLM judge. Two Halo GRPO runs produced rollouts. From those I kept the suites the grader confirmed kill at least 80% of mutants, added 26 general chat rows, and trained a rank-64 LoRA for one epoch on the 262 rows with Halo SFT. The model learned from its own verified work, and it now ends more episodes with a suite that passes and catches bugs.

## Result

Mutation kill rate, percent of 24 mutants killed, on `unseen_families` (111 contracts from four generator families never used in training). Eval seeds 0, 1, 2. 1x H200, vLLM, temperature 0.6, 16,384 max tokens, thinking off, up to 3 turns. Training seed is the default 42.

- unseen_families, 3 seeds x 111 (checkpoint picked on this set): 35.4 -> 53.7
- fresh contracts, 380 new held-out-family items (seeds 9000-9099), picked before scoring: 34.9 -> 44.8
- fresh contracts, final suite passes: 40.5 -> 50.8
- fresh contracts, final file compiles: 73.4 -> 80.5
- GSM8K, 100 items: 95.0 -> 95.0
- MMLU, 100 items: 84.0 -> 84.0

The fresh-contract number is the honest headline. The 53.7 comes from the set the checkpoint was chosen on.

## How to reproduce

```bash
cd competition/invariantgym && bash scripts/eval.sh --model tuned --seed 0 --out results/tuned_s0
```

One H200 (any 80 GB+ GPU works), about 25 minutes per model per seed. Use `--model base` for the baseline and `--seed 1` or `--seed 2` for the other seeds. Training: `finetune.command` in `submission.yaml`, keeping `checkpoint-12` (end of epoch 1 of the 3-epoch recipe).

## What it builds on

Gambit (Certora, Apache-2.0) for mutants, forge-std (MIT/Apache-2.0), and nine OpenZeppelin Contracts 5.4.0 libraries (MIT) as training targets. The same entries are in `builds_on`.

## Limits

The contracts are small generated single-file components from 14 templates. The two real-bug targets are too few to show transfer to production code. Half of all episodes still end without a passing suite. GRPO alone, teacher distillation and a second self-distillation round did not help, and the writeup reports them as negative results. vLLM with LoRA does not reproduce outputs bit for bit across runs, even with fixed seeds.

## Acknowledgment

- Rules read and accepted by: TODO (@itsolaph, date)
