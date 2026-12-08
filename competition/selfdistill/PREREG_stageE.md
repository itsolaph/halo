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

## Gate 2A Result (appended 8 Dec 2026, 23:38 WIB / 16:38 UTC)
- Ran 6 Dec 21:03 UTC to 7 Dec 04:16 UTC on Colab G4 (RTX PRO 6000 Blackwell, 96 GB): pip vLLM 0.32.0 with Halo's vLLM patches and chat template, thinking off, all other settings as pre-registered above. 194 contracts x 3 decoding seeds = 582 episodes per arm.
- Rows, result and scorer: `selfdistill/stageE/gate2a/`, `gate2a_result.json`, `score_gate2a.py` (`competition/selfdistill/stageE/` in the submission repo; the scorer rebuilds the result file byte for byte).
- Mean kill rate (decoding seeds 0 / 1 / 2):
  - `base`: **33.74%** (35.57 / 37.61 / 28.05)
  - `prompted`: **42.04%** (44.42 / 38.55 / 43.15)
  - `ck12`: **39.81%** (38.92 / 41.02 / 39.48)
  - `e2_ep1`: **47.61%** (46.39 / 49.51 / 46.93)
- Valid suite / compiles / first file passes / mean turns: base 39.2 / 72.0 / 5.0 / 2.75; prompted 46.2 / 82.0 / 8.6 / 2.66; ck12 45.4 / 78.4 / 9.3 / 2.63; e2_ep1 53.8 / 82.8 / 10.5 / 2.56. (First file passes = the turn-1 file passes on the original contract, grader stage `graded`. The Stage E scorers first counted grader stage `pass`, which is where a compiled file fails on the original; fixed in `score_stageE.py` and `score_gate2a.py` before this section was committed. Kill rates, valid, compile, CIs and the verdict do not use this field and are unchanged.)
- Paired differences over the 194 contracts (seed-averaged per contract; 95% bootstrap CI, 10,000 resamples; two-sided sign-flip p):
  - `e2_ep1 - ck12`: **+7.80 pp**, CI [+3.06, +12.44], p=0.0016
  - `e2_ep1 - prompted`: **+5.57 pp**, CI [+0.28, +10.78], p=0.0432
  - `e2_ep1 - base`: +13.87 pp, CI [+9.06, +18.61], p=0.0001
  - `ck12 - base`: +6.06 pp, CI [+1.56, +10.49], p=0.0077
  - `ck12 - prompted`: -2.23 pp, CI [-6.94, +2.48], p=0.3552 (on these contracts `ck12` alone does not beat the strong prompt)
- Per family (contracts; base / prompted / ck12 / e2_ep1): escrow_fsm (50) 26.2 / 28.1 / 29.4 / 38.0; fixed_point (44) 33.7 / 68.2 / 48.4 / 58.1; interval_map (50) 36.2 / 39.1 / 43.3 / 46.8; tally_vote (50) 38.7 / 35.9 / 39.1 / 48.8. The strong prompt beats `e2_ep1` on fixed_point; `e2_ep1` leads on the other three families.
- Verdict: **PASS_GATE2A** (`e2_ep1 - ck12` = +7.80 pp >= +4.0; `e2_ep1 - prompted` CI lower bound +0.28 > 0). The margin over the strong prompt is the thinner of the two.

## Gate 2B Result (appended 8 Dec 2026, 23:38 WIB / 16:38 UTC)
- Deviation from the plan: Gate 2B ran on the same Colab G4 machine as Gate 2A, not on 1x H200. Serving as in Gate 2A. The three retrains used Halo's `scripts/training/preference/smpo.py` with the E2 config (only `seed`, `data_seed` and paths changed) in a pip environment with the `hopper-1.3.0` versions of torch / transformers / TRL (2.11.0+cu130 / 5.24.1 / 1.14.2), not in the container itself.
- Note on the Arms section: `e1_ep1`, `e1_ep2` and the submitted `e2_ep1` were trained on Nebius 1x H200 in the stock `hopper-1.3.0` image (see Gate 1 Result), not on Colab as written there.
- Rows, result and scorer: `selfdistill/stageE/gate2b/`, `gate2b_result.json`, `score_gate2b.py` (rebuilds the result file byte for byte).
- The plan gives no numeric bar for "no general-check regression" or for the retrains; the numbers below are reported as measured.

General check, thinking off, greedy (8 Dec 02:32-06:21 UTC):

| Model | IFEval strict (541) | IFEval loose | GSM8K (500) | MMLU (500) | BFCL (400) |
|---|---|---|---|---|---|
| base | 89.46 | 91.13 | 96.6 | 83.6 | 95.75 |
| ck12 | 88.35 | 89.83 | 96.2 | 83.4 | 95.75 |
| e2_ep1 | 88.72 | 90.57 | 96.6 | 83.2 | 96.0 |

- `e2_ep1` minus `ck12`: +0.37 / +0.74 / +0.4 / -0.2 / +0.25 pp. `e2_ep1` minus `base`: -0.74 / -0.56 / 0.0 / -0.4 / +0.25 pp. No change exceeds 0.74 pp (4 of 541 IFEval prompts).
- Full MMLU (14,042 questions), `e2_ep1`: 82.19%. Stage C measured base 82.30% and `ck12` 82.24% in an earlier run.

Thinking on (extra check, not a gate criterion; 32,768-token budget, greedy, 100 IFEval and 100 GSM8K items):
- base: IFEval 89.0%, GSM8K 88.0%. `e2_ep1`: IFEval 67.0%, GSM8K 67.0%.
- GSM8K: 32 of 100 `e2_ep1` answers hit the token budget (base 10). IFEval: 25 of 100 `e2_ep1` prompts got no answer after four request attempts (base 7), so the IFEval figure mixes long reasoning with request timeouts.
- This is the failure mode Stage D found for `ck12` (reasoning runs out of budget more often). `e2_ep1` is served and evaluated with thinking off, like `ck12`.

Retrains (8 Dec 07:14-07:38 UTC, about 8 minutes of training each): `ck12` merged into base once, then SMPO for 1 epoch with `seed` = `data_seed` = 101 / 202 / 303, each stacked onto `ck12` as one rank-128 LoRA. Each was scored on the 194 Gate 2A contracts at decoding seed 0, against `ck12` seed 0 from the Gate 2A run (38.92%):

| Adapter | Kill | Valid | Compile | vs ck12 seed 0 (pp, 95% CI, p) |
|---|---|---|---|---|
| e2_ep1 (submitted; training seed 42; re-served in this run) | 47.27 | 53.1 | 80.9 | +8.35 [+0.19, +16.30], p=0.0435 |
| e2_s101 | 55.78 | 62.9 | 87.6 | +16.86 [+8.68, +24.94], p=0.0002 |
| e2_s202 | 50.56 | 56.7 | 85.1 | +11.64 [+2.84, +20.12], p=0.0112 |
| e2_s303 | 50.43 | 55.7 | 84.0 | +11.51 [+3.76, +19.18], p=0.0043 |

- Retrain mean 52.26%, range 50.43-55.78% (spread 5.35 pp). All three retrains beat `ck12` with CI > 0, and all three score above the submitted adapter, so the Gate 2A gain does not come from a lucky training seed.
- `ck12` was not re-served in this run; the comparison uses one decoding seed from an earlier run, so these CIs are wider and the gaps less reliable than in Gate 2A. The submitted adapter scored 47.27% here and 46.39% at the same decoding seed in Gate 2A.
- Adapter SHA-256s: `selfdistill/stageE/adapters_sha256.txt`.

**Gate 2 verdict: PASS.** On fresh contracts `e2_ep1` beats `ck12` by +7.80 pp (>= +4.0) and the strong prompt with CI > 0, with no thinking-off general-check change beyond 0.74 pp. It replaces `ck12` as the submitted checkpoint, served with thinking off. The headline is the Gate 2A fresh-contract result; Gate 1 used the selection contracts and is not reported as the result. Published as `olaphlol/invariantgym-gemma4-26b-smpo` (adapter) and `olaphlol/invariantgym-smpo-pref` (preference pairs).
