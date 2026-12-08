# Stage F: Real-Contract EVM Transfer Evaluation (pre-registered 8 Dec 2026)

Written and hash-locked before `e2_ep1` evaluates any real-world transfer contract and before any model sees the new Solady transfer targets. Reported honestly regardless of outcome (positive, partial, or null).

## Motivation
Stage C2 found that SFT-only `ck12` did not establish statistically significant transfer to the 57 OpenZeppelin + Solmate real contracts (`9.7%` vs `7.5%` base, `+2.2 pp`, 95% CI `[-2.9, +7.4]`, `p = 0.40`), largely because ~63% of episodes failed to compile on real-world multi-file/abstract Solidity contracts. Stage E (`e2_ep1`, 2-stage SFT -> on-policy SMPO stacked to exact rank-128 LoRA) cleared Gate 2A (`47.61%` vs `base 33.74%`, `ck12 39.81%`, `prompted 42.04%`, all 95% CI > 0) and Gate 2B (zero thinking-off general-check drift across 5 benchmarks + 3/3 independent retrains `50.43%–55.78%`, all `p <= 0.011`), driven in large part by higher compile and first-file pass rates. Stage F tests whether that gain transfers out-of-distribution to audited third-party Solidity codebases.

## Targets (`84` non-generator contracts, `3,023` total mutants, zero training overlap)
Target list SHA-256 (`targets_stageF_sha256.txt`): `9d9f9c7f0c73181056dda2d4b868bbc5d80a9a8a1503ec11e851f56a9c78a15c`
- **Third-party audited Solidity codebases (`75` contracts):**
  - `openzeppelin` (OpenZeppelin Contracts v5.4.0, MIT): `45` contracts (`29` abstract, `16` library) — exact Stage C2 `targets/transfer` subset.
  - `solady` (Vectorized/solady `acd959a`, MIT): `18` brand-new contracts (`4` concrete, `7` library, `7` abstract), selected deterministically by the exact `realset.py` rules (skipping `src/utils/g/` gas-golfed duplicates, `<= 400` lines, `solc 0.8.28`, `>= 8` distinct compiling Gambit mutants, zero training contract-name overlap).
  - `solmate` (transmissions11/solmate `89365b8`, AGPL-3.0-only): `12` contracts (`10` abstract, `2` library) — exact Stage C2 `targets/transfer` subset.
- **Hand-written unseen concrete fixtures (`synth_b`, `7` contracts):** `CivilDate`, `FenwickTree`, `Histogram`, `LinkedQueue`, `Rational`, `SearchTree`, `UnionFind`.
- **Historical audit bug classes (`real_bugs`, `2` contracts, `16` bugs):** `AccessRegistry` (2-step ownership, role pause, fee cap) and `ShareVault` (ERC-4626 rounding direction & virtual offset).

## Protocol
- **Arms (all live on the same vLLM 0.32.0 + Halo patches/template server on Colab RTX PRO 6000 `G4`, `--max-loras 2 --max-lora-rank 128`):**
  1. `base` (`google/gemma-4-26B-A4B-it`)
  2. `prompted` (`base` + `prompts/strong_baseline.md`)
  3. `ck12` (Stage A SFT-only rank-64 LoRA, sha256 `1edbd0dd840fb1f25ea21d7ec3d22046d77e4a50b7121980c43c3f3ca523a29f`)
  4. `e2_ep1` (Stage E 2-stage SFT -> SMPO exact rank-128 LoRA, sha256 `fdda496495de343117e6feaaa13dbd8dffb4e5abcbb79f63bea7bcbbff49b3bd`)
- **Decoding:** 3 seeds (`0, 1, 2`) per arm (`252` episodes/arm, `1,008` episodes total), thinking off, temperature `0.6`, 3 turns, up to 24 Gambit mutants/episode (fixed grader).
- **Primary metrics & statistics:** Mean kill rate across 3 seeds, paired bootstrap 95% CI and two-sided sign-flip permutation `p`-value (10,000 resamples over contracts) for `e2_ep1 - base`, `e2_ep1 - ck12`, and `e2_ep1 - prompted` on (a) all `75` third-party real contracts, (b) all `84` non-generator contracts, and (c) breakdowns by codebase (`openzeppelin`, `solady`, `solmate`, `synth_b`, `real_bugs`) and contract kind (`concrete`, `library`, `abstract`).
