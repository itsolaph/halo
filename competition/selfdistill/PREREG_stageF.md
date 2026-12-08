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

## Result (appended 8 Dec 2026, 19:41 UTC / 9 Dec 2026, 02:41 WIB, after all 12 arm-seed folders were checked and scored)
- Ran 8 Dec 2026 18:27 to 19:12 UTC as set out in Deviation 1: three single-H200 Hugging Face Jobs on `public.ecr.aws/whitecircle/halo:vllm-0.32.0-1.3.0`, one per decoding seed (s0 `6b184c276c85904311521331`, s1 `6b184c276c85904311521333`, s2 `6b184c276c85904311521335`), each serving all four arms of its seed. Running time 2,622 / 2,127 / 2,254 s, 1.95 H200-hours in all (about $9.73 at $5 per H200-hour). No job died. All 12 arm-seed folders hold 84 rows (1,008 episodes), checked before scoring. The Colab runner was not restarted.
- Rows, result and scorer: `selfdistill/stageF/` (`out/stageF_transfer/`; `stageF_result.json`, sha256 `450d91a9751e5d47edd964f8a1484d51bbfb1118a40e318038a9bc2f2690f4cb`; `score_stageF.py` as locked, sha256 `b43e44c4b5d0cccac621de56d529df8c952a7ee4128be0b106020d29aad5e3bb`). The scorer rebuilds the result file byte for byte.
- Mean kill rate, 75 third-party contracts (decoding seeds 0 / 1 / 2):
  - `base`: **4.88%** (3.94 / 6.93 / 3.77)
  - `prompted`: **7.28%** (10.18 / 5.62 / 6.04)
  - `ck12`: **4.35%** (4.87 / 3.60 / 4.59)
  - `e2_ep1`: **11.26%** (9.83 / 12.13 / 11.83)
- Mean kill rate, all 84: base 6.13 (5.80 / 7.38 / 5.20); prompted 10.48 (13.10 / 8.04 / 10.30); ck12 6.45 (6.33 / 6.24 / 6.78); e2_ep1 14.65 (14.24 / 15.04 / 14.68).
- Valid suite / compiles / first file passes / mean turns, 75 third-party: base 8.0 / 33.3 / 0.0 / 2.96; prompted 9.8 / 32.4 / 0.9 / 2.94; ck12 7.1 / 32.9 / 2.2 / 2.94; e2_ep1 15.1 / 43.6 / 3.1 / 2.88. (First file passes = turn-1 grader stage `graded`, counted from the rows by `writeup/numbers.py`. The `first_pass` field in `stageF_result.json` counts grader stage `pass`, the miscount already fixed in the Stage E scorers; the Stage F scorer stays as locked. Kill rates, CIs and the verdict do not use that field.)
- Paired differences, 75 third-party (seed-averaged per contract; 95% bootstrap CI, 10,000 resamples; two-sided sign-flip p; wins / losses / ties):
  - `e2_ep1 - base`: **+6.38 pp**, CI [+2.72, +10.39], p=0.0007 (18 / 4 / 53)
  - `e2_ep1 - ck12`: **+6.91 pp**, CI [+3.02, +11.10], p=0.0006 (20 / 4 / 51)
  - `e2_ep1 - prompted`: **+3.99 pp**, CI [-0.36, +8.45], p=0.0851 (19 / 7 / 49)
  - `ck12 - base`: -0.53 pp, CI [-3.33, +1.89], p=0.7127
  - `ck12 - prompted`: -2.92 pp, CI [-7.23, +0.83], p=0.1724
- Same, all 84: `e2_ep1 - base` +8.53 pp, CI [+4.75, +12.52], p=0.0001; `e2_ep1 - ck12` +8.20, CI [+4.35, +12.38], p=0.0002; `e2_ep1 - prompted` +4.17, CI [-0.20, +8.67], p=0.0713; `ck12 - base` +0.32, CI [-2.31, +2.69], p=0.8108; `ck12 - prompted` -4.03, CI [-8.46, -0.05], p=0.0635.
- By codebase (contracts; base / prompted / ck12 / e2_ep1; `e2_ep1 - base`; `e2_ep1 - prompted`): openzeppelin (45) 6.3 / 11.3 / 5.3 / 13.3, +6.98 [+1.80, +12.77], +1.96 [-4.31, +8.70]; solady (18) 1.2 / 1.6 / 1.6 / 8.2, +7.07 [+2.22, +12.59], +6.60 [+1.76, +12.19]; solmate (12) 5.1 / 0.6 / 4.7 / 8.2, +3.12 [-4.86, +10.88], +7.64 [-0.23, +17.94]; synth_b (7) 21.2 / 44.2 / 29.6 / 55.2, +33.93 [+19.84, +47.42], +10.91 [-12.50, +35.12]; real_bugs (2) 0.0 / 12.5 / 4.2 / 0.0, +0.00, -12.50 [-25.00, +0.00]. On real_bugs `e2_ep1` wrote no passing suite in its 6 episodes and caught none of the 16 bugs, and neither did `base`; `prompted` caught 6 of 8 (AccessRegistry, seed 2) and `ck12` 2 of 8 (ShareVault, seed 2).
- By kind, third-party (same columns): abstract (46) 4.2 / 6.2 / 3.7 / 9.4, +5.23 [+0.53, +10.56], +3.23 [-1.75, +8.58]; library (25) 6.9 / 10.4 / 6.2 / 15.0, +8.03 [+2.50, +15.21], +4.52 [-4.58, +13.31]; concrete (4) 0.0 / 0.0 / 0.0 / 9.3, +9.31 [+0.00, +18.61] for both. Per-group p-values and `e2_ep1 - ck12` are in `stageF_result.json`.
- On 43 of the 75 third-party contracts no arm killed any mutant in any seed. Contracts with at least one kill: e2_ep1 23, prompted 13, base 12, ck12 12.
- 8 of 1,008 episodes got no third answer: the server returned HTTP 400 to all four tries (32 such lines in the vLLM logs), e2_ep1 4, base 3, ck12 1, prompted 0. All eight are third turns after two failed ones and the eight slowest three-turn episodes of the run (674 to 715 s; median of the other 923: 144 s), which points to the third prompt plus `max_tokens` 16,384 not fitting the 32,768-token window. The unchanged eval code scores them as no answer, as in every earlier run.
- Verdict: **PARTIAL.** No pass mark was set for Stage F. `e2_ep1` beats `base` and `ck12` with the 95% CI above zero on the 75 and on all 84, so the Stage E gain carries over to real third-party code against those two arms. It does not separate from the strong prompt (`e2_ep1 - prompted` +3.99 pp, CI [-0.36, +8.45] on the 75; +4.17 pp, CI [-0.20, +8.67] on all 84). `ck12 - base` is null again (-0.53 pp on the 75), as in Stage C2. Absolute kill rates stay low for every arm: these targets have no reference suites, so equivalent mutants count against everyone.
