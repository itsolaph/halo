# Stage C checks, written before the runs (5 Dec 2026)

None of this changes the headline. The submitted adapter stays checkpoint-12 (ck12) and the pre-registered fresh
number stays 34.9 -> 44.8. These runs answer four questions an outside reviewer asked, and every result goes
in the writeup whichever way it falls. One run each, no reruns to improve a number.

## C1. Is the gain just a better prompt?

- Arm: the base model `google/gemma-4-26B-A4B-it` with the task system prompt plus
  `invariantgym/prompts/strong_baseline.md`, built by `selfdistill/make_prompted_baseline.py`: written advice on
  what high-kill suites do, and one complete worked example (contract and suite). The example is chosen by rule:
  among first-shot SFT rows with kill rate 1.0, the shortest suite. It is `gen_multiset_counter_0006_ed115e`,
  a training family.
- Targets and decoding: the same 380 fresh contracts and the same four blocks and decoding seeds as the
  pre-registered run (fresh1 a seed 0, fresh1 b seed 1, fresh2 a/b seed 0), eval code d61955a (the code the
  base and ck12 rows came from) with only the `--system-extra` option added. Rows pair one to one with the
  existing base and ck12 rows.
- Numbers: prompted base minus base, and ck12 minus prompted base, paired per target, bootstrap over targets,
  95% CI, the same keys as `writeup/numbers.py`.
- Reading: if ck12 minus prompted base has a 95% CI above zero, the fine-tune does something the prompt does
  not. If it includes zero, we say the gain is matched by prompting on this set.

## C2. Does it transfer to real contracts?

- Targets: `python -m invariantgym.realset select` (rules in its docstring): files from the vendored
  OpenZeppelin v5.4.0 (`access`, `finance`, `token`, `utils`) and solmate, minus interfaces, mocks, files over
  400 lines, files that share a contract name with training, and files with fewer than 8 Gambit mutants;
  ordered by sha256 of the path, at most 100 kept. The contracts were not seen in training (training used
  generated contracts and nine other OpenZeppelin libraries). No calibration: every compiling, distinct mutant
  counts, so equivalent mutants stay in and both models' absolute kill rates are lower than on the generated
  sets. The paired difference is the number to read.
- Arms: base, ck12, prompted base (C1's prompt). Eval code: InvariantGym HEAD at launch (with the
  dynamic-test-linking grader fix). Decoding seeds 0, 1, 2, thinking off, temperature 0.6, 3 turns,
  24 mutants per episode, same as every other eval.
- Numbers: kill rate, passing-suite rate, compile rate per arm; ck12 minus base and ck12 minus prompted base,
  paired per target (mean over the three seeds), bootstrap over targets, 95% CI.

## C3. General ability, more of it

- Full MMLU test set (14,042 items), greedy, thinking off, base and ck12; sign test on discordant items.
- The four-benchmark check (IFEval 541, GSM8K 500, MMLU 500, BFCL v3 simple 400) again with thinking ON
  (`IGYM_THINKING=1`, 16,384-token budget per item), base and ck12. BFCL stays the JSON-prompt version of
  its AST check; the official harness is not run, and the writeup says so.

## C4. Clean-room rerun

- On the public Halo image, from an archive of the submission branch: run `run.command` and the
  `eval_command` as submission.yaml states them (tuned and base, seed 0), and the `finetune.command`
  training line, and time each. The adapter and dataset are still private during this run, so the job carries a
  read token; a token-free download check is repeated after they are made public.
- Pass: both eval commands finish and their seed-0 numbers land within run-to-run noise of the reported seed-0
  rows; the training command finishes and writes an adapter.

Recorded before launch: 57 files kept of 116 candidates (all candidates were looked at; fewer than 100 qualify): {'solmate': 12, 'openzeppelin': 45}; 1938 mutants in total, 24 sampled per episode. Rejected: 59 (reasons in targets/transfer_selection.json). Sanity check, a hand-written 5-test suite for Ownable passes and kills 10 of 11 mutants.


## Addendum, 5 Dec, after the first Stage C runs and before the two follow-ups

First-run results, recorded here before anything else runs (all of them go in the writeup):
- C1: prompted base 42.0 on the 380 fresh contracts (base 34.9, ck12 44.8). Prompted minus base +7.0
  (CI +0.9..+13.2); ck12 minus prompted base +2.9 (CI -3.2..+8.9, p=0.35). By the reading rule above, the
  gain is matched by prompting on this set.
- C2: 57 real contracts x 3 seeds. Kill rate base 7.5, ck12 9.7, prompted 8.6; ck12 minus base +2.2
  (CI -2.9..+7.4). All three arms compile only about a third of the time; no arm is separated.
- C3: full MMLU 82.30 vs 82.24 (91 vs 83 flipped items, sign p=0.60). Thinking on: IFEval strict 75.4 vs
  62.8, GSM8K 78.6 vs 66.6, MMLU-500 85.6 vs 83.2, BFCL 94.75 vs 95.5 (base vs ck12).
- C4: run.command (tuned, seed 0) rc 0 in 955 s, unseen_families kill 55.3 (3-seed mean reported: 53.7);
  eval_command (base, seed 0) rc 0 in 779 s, 30.9 (reported mean 35.4). finetune.command failed at once:
  `python: command not found`.

Two follow-ups, both measurement fixes, both reported next to the first run:
- think2: the thinking-on numbers are below the thinking-off numbers for both models (GSM8K 78.6 with
  thinking vs 96.8 without, for the base model), so answers were lost. The first run cannot say whether to the
  token budget or to the 900 s request timeout under 64 concurrent requests. Rerun with 24 workers, a 3600 s
  timeout and per-call counts (finish reason, empty answers, request errors). Same items, same budget. Both
  runs are printed; if the second still loses answers, its counts say where.
- cleantrain: the clean-room job ran the commands under `bash -lc`, a login shell, which may reset PATH in the
  image. Rerun finetune.command under plain `bash -c`, and record which `python` and `python3` each shell
  sees. If `python` is missing in a plain shell too, submission.yaml switches to `python3` and says so.


## Addendum 2, 5 Dec, before launch

- think2 was cancelled after 42 minutes with no output and no reason given; it is launched again unchanged.
- cleantrain found the cause: the vllm image has `python3` but no `python`. The adapter was trained in
  `halo:hopper-1.3.0`, which has `python`. submission.yaml now says `python3`, and the finetune command is run
  as written, in the hopper image, under plain `bash -c`, through to a saved adapter.
- C1b (new, one run): ck12 with the same added system prompt as the prompted base, on the same 380 contracts,
  blocks, decoding seeds and eval code. Question: do the prompt and the fine-tune add up? Numbers: ck12+prompt
  minus prompted base and minus ck12, paired, bootstrap 95% CI. Reported whichever way it falls; the headline
  stays ck12 without the prompt (the pre-registered number).


## Results of the follow-ups (5 Dec)

- C1b: ck12 + prompt 41.5 (prompted base 42.0, ck12 44.8). ck12+prompt minus prompted base -0.4 (CI -6.3..+5.5);
  minus ck12 -3.3 (CI -9.4..+2.9). The two do not add up. It compiles most often (86.8%).
- think2: same picture as the first run (IFEval 74.1 vs 62.1, GSM8K 77.4 vs 64.4, MMLU-500 87.6 vs 83.4, BFCL 94.8
  vs 94.8). The counts say why: answers are lost to the 16384-token budget (finish_reason length, empty content),
  not to timeouts. GSM8K: base 105/500 run out, ck12 175/500; on the items both finish, accuracy is ~98-99% for
  both. ck12 thinks longer when thinking is switched on; it was trained thinking-off.
- cleantrain: finetune.command failed three times before it ran (no `python` in the vllm image; Halo's parser
  rejects `--dataset` on the command line; the fork's sft.py picked up the image's older Halo library). Fixed in
  scripts/train.sh (halo-private 6e7955c4). Run in halo:hopper-1.3.0: rc 0, 363 s, checkpoints 12/24/36 written.
  checkpoint-12 sha256 c4957f18... differs from ck12 (1edbd0dd...), as expected from the seed reruns
  (nondeterministic GPU kernels); this run checks the command, not bit-exactness.
