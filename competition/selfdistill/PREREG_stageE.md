# Stage E: On-policy SMPO preference optimization (written before any training, 6 Dec 2026)

Does not touch or replace the frozen `ck12` submission unless every gate below is cleared.

## Hypothesis
Round-2 SFT failed (-3.3 pp vs `ck12`) because pure SFT only reinforces good files and never penalizes the exact compile errors, broken assertions, and hollow-test patterns that cause ~50% of `ck12` episodes to fail. Halo's reference-free SMPO (`scripts/training/preference/smpo.py`) combines a scheduled smooth margin loss (`chosen` vs `rejected`) with an SFT anchor (`chosen_sft_ratio`), fitting 1 GPU (96 GB RTX PRO 6000 / 1x H200) with rank-64 LoRA.

## Dataset (`stageE/data/pref/`, zero held-out contamination)
Built deterministically by `stageE/build_pref_data.py` from stored training-only rollouts ($0 generation cost):
- 359 train pairs / 18 val pairs across 235 training contracts (10 train generator families, 2 OpenZeppelin libs, 6 synth_a fixtures; 0 held-out/transfer contracts).
- Sources: 297 minimal-edit on-policy `ck12` pairs (turn-1 fail -> final passing >=80% kill suite), 52 Round-1 minimal-edit pairs, 25 White Circle clean-vs-hollow pairs (`logged_policy >= 0.29` vs `0 < logged_policy < 0.29`), 3 repair pairs.
- Max sequence length verified with Gemma 4 tokenizer: 4,798 tokens (zero truncation at `max_length: 6144`).

## Arms (both trained on 1x Colab RTX PRO 6000, $0 cash)
- **E1 (1-stage from base):** `google/gemma-4-26B-A4B-it` -> rank-64 LoRA SMPO (`chosen_sft_ratio: 0.85`, `beta: 1.0`, `initial_margin: 0.05`, `target_margin: 0.30`, `lr: 1.5e-5`, 2 epochs, checkpoints at epoch 1 and epoch 2).
- **E2 (2-stage warm-start from ck12):** merge `ck12` into base in host RAM -> rank-64 LoRA SMPO (`chosen_sft_ratio: 0.80`, `beta: 1.0`, `initial_margin: 0.05`, `target_margin: 0.25`, `lr: 5e-6`, 1 epoch) -> exact-stacked into one rank-128 LoRA (`scale = 2.0`, zero approximation error).

## Gates (strict, written before any run)
1. **Gate 1 (Screening, $0 cash on Colab):** Evaluate `ck12` (live control), `e1_ep1`, `e1_ep2`, and `e2_ep1` on the 191 fixed-grader contracts (`targetsD`, seed 0, thinking off), plus a 100-item GSM8K + 100-item IFEval thinking-off drift check.
   - Advance ONLY IF the best candidate beats live `ck12` by **>= +4.0 pp** on the 191 contracts AND drops **<= 2.0 pp** on both GSM8K-100 and IFEval-100.
   - Otherwise STOP immediately, keep `ck12` as the submission, and report Stage E as a negative result.
2. **Gate 2 (Fresh Confirmation, only if Gate 1 passes):** Pre-register and evaluate on brand-new held-out-family contracts (generator seeds `9200:9250`, ~190 contracts, 3 decoding seeds) vs `base`, `base + prompt`, and `ck12`, plus full general check (IFEval 541, GSM8K 500, MMLU 500, BFCL 400) and 3 retrains on 1x H200. Replace `ck12` ONLY IF the candidate beats `ck12` by >= +4.0 pp AND beats `base + prompt` with 95% CI > 0 and no general-check regression.

## Gate 1 Result (appended 6 Dec 2026, Nebius 1x H200 SXM, official Halo images)
- 191 fixed-grader contracts (`targetsD`, seed 0, thinking off) + 100-item IFEval / 100-item GSM8K:
  - `ck12` (live control): kill 43.85%, valid 49.7%, compile 74.3%, IFEval-100 89.0%, GSM8K-100 95.0%
  - `e1_ep1`: kill 45.88% (+2.03 pp, CI [-6.89, +10.73], p=0.6542), IFEval 88.0%, GSM8K 95.0%
  - `e1_ep2`: kill 41.95% (-1.90 pp, CI [-10.62, +7.05], p=0.6819), IFEval 88.0%, GSM8K 95.0%
  - `e2_ep1` (stacked rank-128 LoRA, sha256 `fdda496495de343117e6feaaa13dbd8dffb4e5abcbb79f63bea7bcbbff49b3bd`): kill 48.78% (+4.93 pp, CI [-3.03, +13.00], p=0.2440), valid 54.5%, compile 82.7%, IFEval 90.0%, GSM8K 95.0%
- Verdict: **PASS (`e2_ep1`)**.

## Gate 2A Pre-registration (committed before any model sees targets)
- Targets: 194 brand-new held-out-family contracts (`escrow_fsm,tally_vote,interval_map,fixed_point`, seeds `9200:9250`, fixed grader).
- Target list SHA-256 (`targets_gate2_sha256.txt`): `d39766cf9596a5c74ae520fad7e0167254764aa7e0d3a4ed6deb9946964af0d7`
- Arms: `base` (`google/gemma-4-26B-A4B-it`), `prompted` (`base` + `prompts/strong_baseline.md`), `ck12`, `e2_ep1`.
- Decoding: seeds 0, 1, 2 per arm, thinking off, temp 0.6, 3 turns, 24 mutants/episode, vLLM 0.32.0 + Halo patches/template on Colab G4/H100 (disclosed as pip vLLM + Halo patches).
- Kill gate before Gate 2B (full general check + 3 retrains on 1x H200): advance ONLY IF `e2_ep1 - ck12 >= +4.0 pp` AND `e2_ep1 - prompted` 95% CI > 0 (paired bootstrap over targets, 10,000 resamples).
