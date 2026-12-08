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

## Deviation 1 (appended 2026-12-08 18:23 UTC, before any Stage F output exists): Colab G4 -> HF Jobs H200

The Colab runner (`igym-stageF-transfer`) asked for a GPU from 2026-12-08 10:49 UTC to 18:15 UTC: 497 G4-only tries, then 107 G4-or-H100 tries, every one refused ("Service Unavailable"). It never got a GPU, so no Stage F episode exists. The runner is stopped and stays stopped. Stage F moves to Hugging Face Jobs.

What changes:
- Hardware: one NVIDIA H200 (141 GB) per job instead of one Colab RTX PRO 6000 (G4).
- Engine install: the public Halo image `public.ecr.aws/whitecircle/halo:vllm-0.32.0-1.3.0` (vLLM 0.32.0 with Halo's patches built in; the image every earlier HF eval used) instead of pip `vllm==0.32.0` with the same patches applied by hand.
- Layout: three jobs in parallel, one per decoding seed. Each job serves all four arms of its seed from one server, so arms stay paired on one server within a seed; the three seeds run on three servers of the same image instead of one after another on one server.

What does not change:
- Targets: the same `targets_stageF.tgz` (84 contracts, list hash `9d9f9c7f0c73181056dda2d4b868bbc5d80a9a8a1503ec11e851f56a9c78a15c`, re-checked inside each job).
- Arms and adapters: base, prompted (`prompts/strong_baseline.md`), ck12 (sha256 `1edbd0dd...a29f`) and e2_ep1 (sha256 `fdda4964...b3bd`), rebuilt from the same split files and checked with `sha256sum -c` inside each job.
- Serving: the flags of `colab/stage/serve.sh` (`--max-model-len 32768 --max-loras 2 --max-lora-rank 128 --gpu-memory-utilization 0.85 --moe-backend triton --enable-prefix-caching`, `VLLM_USE_FLASHINFER_SAMPLER=0`), Halo's `gemma4-reasoning-effort.jinja` from the same `halo_bits.tgz`, `--reasoning-parser gemma4`.
- Eval code and decoding: the same `igym.tgz`, the `halo_eval` call of `run_stageF.sh` (thinking off, temperature 0.6, 3 turns, 24 mutants, `--workers 8`), decoding seeds 0, 1, 2.
- Analysis: `score_stageF.py` unchanged, same metrics, comparisons and breakdowns. Rows land in `out/stageF_transfer/` in the layout `run_stageF.sh` writes.

Rule for failures: a job that dies is rerun as is for its seed. Nothing is scored until all 12 arm-seed folders hold 84 rows each.

Reason: no Colab GPU for 7+ hours. Decided before any Stage F output exists.
