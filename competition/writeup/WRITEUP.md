# Teaching Gemma 4 to write Foundry tests that catch bugs

- **Claim:** a LoRA on Gemma 4 26B-A4B, trained on its own graded attempts (plus 26 short general-chat rows in step 1), writes Foundry test suites that catch more injected bugs than the base model. Foundry alone grades all reported evaluations: a bug counts as caught when the suite passes on the original contract and fails on the mutated copy, with no LLM judge (White Circle's policy checklist was used only during training and data filtering).
- **Numbers:** on 194 fresh templated contracts (pre-registered, three decoding seeds) the adapter's suites catch 47.6% of bugs, against 33.7% for base (+13.9 points, 95% CI +9.1 to +18.6) and 42.0% for base with a long hand-written prompt (+5.6, CI +0.3 to +10.8), which still wins on fixed-point math (68.2% against 58.1%). On 75 real library files it is 11.3% against 4.9% (+6.4, CI +2.7 to +10.4) and 7.3% (+4.0, CI -0.4 to +8.4).
- **Repro:** `cd competition/invariantgym && bash scripts/eval.sh --model tuned --seed 0 --out results/tuned_s0` on one H200. `--model base` gives the baseline ([more](#how-to-reproduce)).
- **Weakness:** real code. On the 75 real files only 15.1% of the adapter's episodes end with a suite that passes on the original file, and on 43 of them no Gemma arm kills anything. Against DeepSeek V4 Pro there is no clear difference on templated contracts (CI -5.4 to +11.2); DeepSeek wins on real files (20.5% against 11.3%, CI +1.3 to +17.9).
- **Links:** [code](https://github.com/itsolaph/halo/tree/work/competition) · [adapter](https://huggingface.co/olaphlol/invariantgym-gemma4-26b-smpo) · [preference pairs](https://huggingface.co/datasets/olaphlol/invariantgym-smpo-pref) · [step 1 adapter](https://huggingface.co/olaphlol/invariantgym-gemma4-26b-selfdistill) · [step 1 data](https://huggingface.co/datasets/olaphlol/invariantgym-selfdistill-sft) · [eval logs](https://huggingface.co/datasets/olaphlol/invariantgym-eval-logs) · [this writeup as a web page](https://huggingface.co/spaces/olaphlol/invariantgym-writeup)

Track: ft-gemma. Base model: `google/gemma-4-26B-A4B-it`. Trained with [Halo](https://github.com/whitecircle/halo) for the White Circle Halo competition.

Team lead: @itsolaph

![Forest plot of paired differences in kill rate, in points, with 95% intervals. Gate 2A, 194 fresh contracts: adapter vs base +13.87 (+9.06 to +18.61); adapter vs base + prompt +5.57 (+0.28 to +10.78); DeepSeek V4 Pro vs adapter +2.78 (-5.44 to +11.18). Default split, 111 contracts: adapter vs base +23.15 (+16.73 to +29.68); adapter vs base + prompt +12.90 (+6.34 to +19.42); DeepSeek not run. Stage F, 75 real files: adapter vs base +6.38 (+2.72 to +10.39); adapter vs base + prompt +3.99 (-0.36 to +8.45); DeepSeek V4 Pro vs adapter +9.25 (+1.29 to +17.85).](forest.svg)

*Paired differences in kill rate, in points, with 95% bootstrap intervals over contracts. Right of zero favours the first-named model. The adapter beats base on all three sets. Against the prompted base its interval clears zero on the 194 and the 111 but not on the real files, and DeepSeek's lead is clear only on the real files. The 111 are `unseen_families`, the default split in `submission.yaml` and one of the three that `eval.sh` runs by default. It is also the set that picked step 1's checkpoint, so it flatters the adapter, and DeepSeek was not run on it. Drawn by `writeup/figures.py` from the stored result files.*

## A worked example: one mutant in a real file

This one is from Stage F, the real-file test: OpenZeppelin's `ERC165Checker` (v5.4.0, MIT), with 17 graded mutants. `supportsAllInterfaces` should return false for any account that fails the ERC-165 check, before it looks at the interface ids:

```solidity
function supportsAllInterfaces(
    address account,
    bytes4[] memory interfaceIds
) internal view returns (bool) {
    // query support of ERC-165 itself
    if (!supportsERC165(account)) {
        return false;
    }

    // query support of each interface in interfaceIds
    for (uint256 i = 0; i < interfaceIds.length; i++) {
        if (!supportsERC165InterfaceUnchecked(account, interfaceIds[i])) {
            return false;
        }
    }

    // all interfaces supported
    return true;
}
```

Mutant `ERC165Checker.10` turns that first check off:

```diff
-        if (!supportsERC165(account)) {
+        if (false) {
             return false;
         }
```

`supportsERC165` passes only if the account says yes to the ERC-165 id and no to `0xffffffff`, an id the standard says no contract may claim. To catch the mutant, a test has to hand `supportsAllInterfaces` an account that fails that check but says yes to the ids it is asked about. Step 2's seed-1 suite does it with a contract that says yes to everything:

```solidity
contract NonERC165Contract {
    function supportsInterface(bytes4) external view returns (bool) {
        return true;
    }
}

    function test_supportsAllInterfaces_False_IfNoERC165() public {
        bytes4[] memory interfaces = new bytes4[](1);
        interfaces[0] = 0x12345678;
        NonERC165Contract nonMock = new NonERC165Contract();
        assert(!ERC165Checker.supportsAllInterfaces(
            address(nonMock), interfaces));
    }
```

On the original the call returns false and the test passes. On the mutant the loop finds `0x12345678` supported, the call returns true and the test fails. The seed-0 suite gets there from the other side, in `test_SupportsAllInterfaces`: a mock that supports the listed ids but has the ERC-165 id switched off, where it expects false.

| arm | seed 0 | seed 1 | seed 2 |
|---|---|---|---|
| base | does not compile | does not compile | does not compile |
| base + prompt | kills 14 of 17, not `.10` | kills 15 of 17, not `.10` | compiles, fails on the original |
| step 2 (submitted) | kills 17 of 17 | kills 16 of 17 | does not compile |

The prompted base's two graded suites only call `supportsAllInterfaces` on a mock that really implements ERC-165, where the check passes anyway, or on a contract with no `supportsInterface` at all, where every query fails and the answer is false with or without the check. Either way `.10` lives. Its seed-0 suite even has a contract that says yes to everything, but uses it only on `supportsERC165` and `supportsERC165InterfaceUnchecked`. Base didn't get a single file through the compiler, in any turn of any seed. Its last files trip on an empty `returns ()`, a call to `vm.random`, which this forge-std doesn't have, and a library function called on the mock contract instead of on its address. Step 2 has a bad seed here too: its seed-2 file names a variable `partial`, a reserved word, and never compiles.

Where to check: every cell of the table is line 38 of `selfdistill/stageF/out/stageF_transfer/transfer_{base,prompted,e2_ep1}_s{0,1,2}/extra.jsonl`. The audit's forge regrade of the passing suites (`selfdistill/audit/regrade_stageF.jsonl`, lines 30 and 40 for the prompted base, 86 and 103 for step 2) matches the stored kills. For this section I also reran the nine stored files against the hash-checked contract with forge, with no model calls. The outcomes came out the same, and the names of the tests that fail on `.10` come from that rerun.

## Real files: where the episodes drop out

![Bar chart for Stage F, 75 real third-party files, 225 episodes per arm. Ends with a file that compiles: base 33.3%, base + prompt 32.4%, adapter 43.6%. Passes on the original contract: 8.0%, 9.8%, 15.1%. Kills at least one mutant: 6.7%, 8.9%, 14.7%. Kill rate: 4.88%, 7.28%, 11.26%.](funnel.svg)

*Drawn by `writeup/figures.py` from `selfdistill/audit/funnel.json`, an audit of the stored rows that I ran after the fact, not a pre-registered test.*

This is the weak spot. On real library code most episodes never get a suite that can be run against a mutant. Share of all episodes that reach each step, per arm, with Gate 2A for comparison:

| contracts | arm | compiles | passes on the original | kills at least one | kill rate |
|---|---|---|---|---|---|
| Gate 2A, 194 | base | 72.0% | 39.2% | 39.2% | 33.7% |
| | base + prompt | 82.0% | 46.2% | 46.2% | 42.0% |
| | step 1 | 78.4% | 45.4% | 45.4% | 39.8% |
| | step 2 | 82.8% | 53.8% | 53.6% | 47.6% |
| Stage F, 75 third-party | base | 33.3% | 8.0% | 6.7% | 4.9% |
| | base + prompt | 32.4% | 9.8% | 8.9% | 7.3% |
| | step 1 | 32.9% | 7.1% | 6.2% | 4.4% |
| | step 2 | 43.6% | 15.1% | 14.7% | 11.3% |

The same table for all 84 Stage F contracts is in `writeup/numbers.txt`. On the generated contracts the prompt brings compiling up to step 2's level (82.0% against 82.8%), and for every arm the biggest drop comes after that, between a suite that compiles and one that passes on the original contract. That step is where step 2 pulls ahead. A passing suite there nearly always kills something, because Gate 2A only samples mutants the reference suite kills. On the third-party files about two thirds of episodes end without a file that compiles, 56% for step 2, the only arm there that compiles more often than base.

### The 44 real contracts with no kill

On 44 of the 84 Stage F contracts no arm killed a mutant in any seed. That is 43 of the 75 third-party files (24 OpenZeppelin, 12 Solady, 7 solmate) and one of the hand-written contracts. Taking each contract's best episode over all arms and seeds, 9 never got a suite that compiled, 33 got suites that compiled but none that passed on the original contract, and 2 got a passing suite that then killed nothing. So on all but 2 of them no mutant was ever run against a working suite. Per arm, on the same 44 contracts, best of its three seeds:

| arm | never compiled | compiled, never passed | passed, killed nothing |
|---|---|---|---|
| base | 22 | 21 | 1 |
| base + prompt | 24 | 20 | 0 |
| step 1 | 19 | 24 | 1 |
| step 2 | 17 | 26 | 1 |

Out of all 84 contracts, base never passes on the original on 67, the prompted base on 65, step 1 on 66 and step 2 on 54. DeepSeek V4 Pro killed mutants on 7 of the 43 third-party files where every Gemma arm scored zero, using the same grader, so a universal harness block does not explain those 7.

Concrete per-seed kill counts (seeds 0 / 1 / 2) on three real OpenZeppelin files show both sides of the aggregate result:

| real file (graded mutants) | base | base + prompt | step 2 (submitted) | what it shows |
|---|---|---|---|---|
| `Ownable` (11) | 0 / 11 / 0 | 11 / 0 / 0 | **11 / 11 / 11** | Clearest repeatable win: every arm can clear all 11, step 2 does it on all three seeds |
| `ERC165Checker` (17) | 0 / 0 / 0 | 14 / 15 / 0 | **17 / 16 / 0** | Deeper coverage on passing suites (catches `.10`, above); still fails to compile on seed 2 |
| `draft/ERC7739Utils` (24) | 0 / 0 / 0 | **22 / 22 / 0** | 0 / 0 / 0 | Prompt wins cleanly while step 2 never compiles; why the overall prompted gap stays unresolved |

The eight lost third turns, the 152 mutants that survived every passing suite and a rescoring on killed mutants only are in [Audits](#audits).

## For the judges, on one screen

> **Serving and rerun requirement:** Pass `--default-chat-template-kwargs '{"enable_thinking": false}'` in the `vllm serve` command for **both the base model and the checkpoint** (alongside `--chat-template configs/gemma4-reasoning-effort-12fac07e.jinja --reasoning-parser gemma4`, plus `--enable-lora --max-lora-rank 128` for the adapter). `eval.sh` sets this flag automatically for both arms. Run `eval.sh` in `public.ecr.aws/whitecircle/halo:vllm-0.32.0-1.3.0` (not the training image); outputs go outside the repo (`--out /tmp/...`).

| | |
|---|---|
| What this is | An environment (InvariantGym: write a Foundry suite, get scored by mutation testing), a two-step recipe that trains Gemma 4 on its own graded attempts, and the LoRA that recipe produced |
| Headline, pre-registered | 33.7% to 47.6% of bugs caught on 194 contracts from four families the model never trained on, generated after the adapter was frozen and hash-committed before any model saw them, 3 decoding seeds each. +13.9 points over base, 95% CI +9.1 to +18.6 |
| Against a good prompt | The base model with a 1,757-token system prompt gets 42.0% on the same contracts. The adapter is 5.6 points ahead (CI +0.3 to +10.8, p = 0.043). That is the first time in this project the fine-tune separates from the prompt, and only just. On the default split in `submission.yaml` (111 contracts, 3 seeds, a later follow-up) it is 55.2% against 42.3%, +12.9 (CI +6.3 to +19.4), but that split picked step 1's checkpoint. Adding the prompt to the adapter pulls it down to 48.9% there (-6.3, CI -13.1 to +0.2) |
| Against step 1 | +7.8 over the self-distilled adapter that was the submission before step 2 existed (39.8% here, CI +3.1 to +12.4) |
| Does it replicate | Step 2 retrained from scratch three times: 55.8%, 50.6% and 50.4% on the same 194 contracts (one decoding seed), each ahead of step 1 with an interval above zero. The three land 5.4 points apart, and the submitted run scored 47.3% in the same check, below all of them |
| On real contracts | Pre-registered, 84 contracts, 3 seeds: 75 OpenZeppelin, Solady and solmate files plus 9 small contracts written for this project (7 hand-written, 2 with historical audit bugs). On the 75: 11.3% for step 2 against 4.9% for base (+6.4, CI +2.7 to +10.4) and 4.4% for step 1 (+6.9, CI +3.0 to +11.1). The prompted base gets 7.3%, and step 2's +4.0 over it has an interval from -0.4 to +8.4, so here it does not separate from the prompt. No arm killed a single mutant on 43 of the 75 (44 of the 84) |
| Against a frontier model | Not pre-registered. DeepSeek V4 Pro over an API, reasoning off, one decoding seed, same harness and grader. Fresh 194: 50.4% against 47.6%, no clear difference on templated contracts (+2.8, CI -5.4 to +11.2), with swings from +40 to -35 points by family. 75 real files: 20.5% against 11.3%, +9.3 (CI +1.3 to +17.9), so DeepSeek wins on real files. 7.6 cents per episode at API prices ([details](#a-frontier-model-in-the-same-harness)) |
| Audits, after the fact | Not pre-registered, run on the stored rows ([Audits](#audits)). Averaged over the submitted run and its three retrains, step 2 is 9.1 points above the prompt (CI +3.1 to +15.0); on decoding seed 0 alone that interval crosses zero. The submitted run is the lowest of the four. Step 2's passing suites are no longer than the other arms'. On all but 2 of the 44 real contracts with no kill, no suite ever passed on the original contract |
| General ability | Thinking off, within 0.8 points of base on IFEval, GSM8K, MMLU and BFCL; full MMLU 82.19% (base: 82.30% in an earlier run on other hardware) |
| Serve it with | `--default-chat-template-kwargs '{"enable_thinking": false}'` in the `vllm serve` command for both base and checkpoint (set automatically by `eval.sh`), `--chat-template configs/gemma4-reasoning-effort-12fac07e.jinja`, and `--max-lora-rank 128` for the adapter. With thinking on (`enable_thinking=true`, 32,768 max tokens) it scores 67% on 100 IFEval and 100 GSM8K items against 89% and 88% for base. Step 1 failed the same way (see [General ability, more of it](#general-ability-more-of-it)) |
| Read with care | Step 2 was chosen from three candidates on a 191-contract screen where its lead (+4.9) was not significant; only the fresh 194 count. The fresh runs used pip vLLM 0.32.0 with Halo's patches on a Colab GPU, not the Halo image. Step 1 showed no gain on 57 real OpenZeppelin and solmate files. Step 2's real-contract test was planned for that Colab setup too, but Colab had no GPU for seven and a half hours, so it ran on HF H200s in the Halo image; the switch was written into the plan before the run |

The submitted adapter:

| | |
|---|---|
| Hub repo | [olaphlol/invariantgym-gemma4-26b-smpo](https://huggingface.co/olaphlol/invariantgym-gemma4-26b-smpo), served as `tuned` by `eval.sh` |
| What it is | One rank-128 LoRA on `q_proj`, `k_proj`, `v_proj` and `o_proj`: step 1's rank-64 LoRA and step 2's rank-64 LoRA side by side, exact up to float rounding |
| `adapter_model.safetensors` sha256 | `fdda496495de343117e6feaaa13dbd8dffb4e5abcbb79f63bea7bcbbff49b3bd` |
| Data | Step 1: 262 rows from 68 training contracts ([olaphlol/invariantgym-selfdistill-sft](https://huggingface.co/datasets/olaphlol/invariantgym-selfdistill-sft)). Step 2: 377 preference pairs from 235 training contracts, 359 to train on and 18 held out for the validation loss ([olaphlol/invariantgym-smpo-pref](https://huggingface.co/datasets/olaphlol/invariantgym-smpo-pref)). No held-out contract in either |
| Training time | Step 1: 6 minutes on one H200. Step 2: 3 minutes to merge step 1 into the base, then 5 minutes of SMPO, on one H200 |

The commands in `submission.yaml`, and what they should give you:

| command | expect |
|---|---|
| `bash scripts/eval.sh --model base --seed 0` | about 27 to 37% (seed noise) on the unseen-families selection set; 32.0% over three seeds |
| `bash scripts/eval.sh --model tuned --seed 0` | about 53 to 57%; 55.2% over three seeds. This set picked step 1's checkpoint, so it flatters the adapter. The fresh contracts are the fairer test |
| `bash scripts/eval.sh --model tuned --fresh 9200:9250` | exact replay of the 194 pre-registered headline contracts (add `--system-extra prompts/strong_baseline.md` on `--model base` for the prompted arm) |
| `bash scripts/eval.sh --model tuned --fresh 9300:9310` | new contracts from the held-out families, drawn on your machine |
| `bash competition/invariantgym/scripts/train_e2.sh` | step 2 on top of step 1: merge, one epoch of SMPO, stack into one rank-128 LoRA |
| `python3 competition/writeup/numbers.py` | rebuilds every number in this writeup from the stored eval rows and the stage result files, offline |

## Summary

I built InvariantGym, an environment where a model reads a Solidity contract and writes a Foundry test suite for it. The suite is scored by mutation testing: it has to pass on the real contract, and then it is run against 24 buggy copies of that contract. The score is the share of buggy copies it catches.

The submitted adapter comes from two training steps built on Gemma's own graded attempts (plus 26 general-chat rows in step 1):

1. **Self-distillation** (step 1, `ck12` in the code). A rank-64 LoRA trained for one epoch on 262 rows. 236 of them are test suites Gemma wrote itself during two earlier Halo GRPO runs, each kept only if the grader confirmed it caught at least 80% of the bugs. The other 26 are short general chat rows.
2. **Preference training** (step 2, `e2_ep1` in the code). Step 1 merged into the base, then one epoch of SMPO, Halo's reference-free preference trainer, on 359 pairs, most of them a file the model wrote that failed against the passing suite it reached later on the same training contract. The two LoRAs are then stacked into one rank-128 adapter.

On 194 contracts from four families neither step trained on, generated after the adapter was frozen, three decoding seeds each:

| | base | base + prompt | step 1 | step 2 (submitted) |
|---|---|---|---|---|
| bugs caught (mean kill rate) | 33.7% | 42.0% | 39.8% | 47.6% |
| episodes ending with a suite that passes | 39.2% | 46.2% | 45.4% | 53.8% |
| episodes ending with a file that compiles | 72.0% | 82.0% | 78.4% | 82.8% |
| first file passes, no feedback needed | 5.0% | 8.6% | 9.3% | 10.5% |

Step 2 is +13.9 points over base (95% CI +9.1 to +18.6, paired by contract, p = 0.0001), +5.6 over the prompted base (CI +0.3 to +10.8, p = 0.043) and +7.8 over step 1 (CI +3.1 to +12.4, p = 0.0016). The rule for replacing step 1 and the hash of the contract list were committed before any model saw these contracts (`selfdistill/PREREG_stageE.md`).

Step 1 was the submission until this result came in, and its own story is all still here. Its pre-registered result was 34.9% to 44.8% on 380 fresh contracts (+9.9, CI +4.1 to +15.7). It held up over three retrains, a live rerun on a fixed grader and a general-ability check. What it never did was beat a careful prompt: its lead over the prompted base was +2.9 and +3.7 on two earlier sets and -2.2 on the newest one, none of them significant. Step 2 was my attempt to fix that. It starts from a guess about why a bigger second round of self-distillation had failed: supervised fine-tuning only ever shows the model good files, and never tells it which of its own files were bad.

Step 2 cleared every gate I wrote down for it, but a judge should weigh a few things. I chose it from three candidates on a 191-contract screen where its lead over step 1 (+4.9, CI -3.0 to +13.0) meant nothing on its own; only the fresh 194 count, and they were drawn after that choice. Three retrains landed at 55.8%, 50.6% and 50.4%, 5.4 points apart, and the submitted run came in under all of them at 47.3% in the same check. The fresh runs used pip vLLM 0.32.0 with Halo's patches on a Colab GPU, not the Halo image. With thinking on it gets stuck the same way step 1 did, so serve it with thinking off. And on real library code, in a test I wrote down before running it, it beats base and step 1 by 6 to 7 points but not the prompted base (+4.0, CI -0.4 to +8.4), while most of that code stays out of reach for every arm. The details are in [Step 2: preference training on its own mistakes](#step-2-preference-training-on-its-own-mistakes) and [Step 2 on real contracts](#step-2-on-real-contracts-pre-registered).

So what I am really submitting is the environment and the recipe: a grader you cannot fool with empty tests, contracts you can regenerate without end, and a two-step loop that adds about 14 points over the plain base model on generated contracts (6.4 on real library code) and, on one fresh set, about 6 over a good prompt. That last margin is the number I would most like to see someone else rerun. Averaged over the submitted run and its three retrains it is about 9 points, but the retrains have one decoding seed each, and on seed 0 alone the interval crosses zero ([Audits](#audits)).

Four other things I tried did not work, and they are in here too: distilling from a stronger teacher model, GRPO on its own, a second round of self-distillation with three times the data, and preference training straight from the base model without step 1.

## The task and why I picked it

A test suite that passes tells you very little. `assertTrue(true)` passes. What you want to know is whether the suite would notice if the contract were wrong, and mutation testing measures exactly that: change one operator or one constant in the contract, rerun the suite, and see whether anything fails.

That makes it a good training signal. It needs no human labels and no LLM judge, it is hard to game with empty tests, and the score comes from a compiler and a test runner. It is also a real job. Auditors and protocol teams write Foundry invariant suites by hand, and the contracts they protect cannot be patched after deployment.

An episode goes like this:

1. The model gets the contract source and a short task description, and returns one Solidity test file.
2. A static guard rejects files that inspect the build instead of behaviour (`codehash`, `extcodesize`, `vm.getCode`, `ffi` and similar).
3. The file must compile and pass on the original contract with a fixed fuzz seed. If it does not, the compiler or test output goes back to the model, which gets up to two more turns.
4. A suite that passes runs against 24 mutants made with Gambit. Only mutants that a reference suite is known to kill are sampled, so equivalent mutants do not cap the score.

The number I report is `kill rate = mutants killed / 24`, and 0 when the final suite does not pass on the original. There is no API call and no model in the scoring path.

Contracts come from a generator with 14 families of small stateful components. Ten families are for training (sorted sets, heaps, rate limiters, vesting schedules, ring queues and so on). Four are held out and only ever used for evaluation: an escrow state machine, a vote tally, an interval map and fixed-point math. Training also includes nine OpenZeppelin libraries and a few hand-written fixtures.

## Where the base model loses points

Before training anything I looked at where the base model's episodes end, on the 380 fresh contracts:

| outcome | base | adapter |
|---|---|---|
| final suite passes on the original | 154 | 193 |
| compiles, but fails on the original | 125 | 113 |
| never compiles in three turns | 101 | 74 |

When the base model does produce a passing suite, that suite already kills 86% of the mutants. So the model knows what to test. It loses its points earlier, on Solidity that does not compile and on assertions that are wrong about the contract. 77% of first attempts fail to compile.

One more finding shaped everything after it. With Gemma 4's thinking mode on, a quarter of first turns returned no code at all: the model spent its whole 16k token budget reasoning and never wrote the file. On a 32-contract probe, turning thinking off took the kill rate from 16% to 37%. Every number in this writeup is with thinking off, for the base model and the adapter alike.

## Method, step 1: self-distillation

Everything from here to [Step 2](#step-2-preference-training-on-its-own-mistakes) is about step 1, the self-distilled adapter that was the submission until step 2 replaced it. In these sections "the adapter" and "the submitted adapter" mean step 1.

### What I trained on

The two GRPO runs described below saved every rollout. I went back through them and kept the episodes where the policy being trained, sampling at temperature 1.0, happened to write a good suite. That policy is the base model plus a GRPO LoRA that was between 1 and 26 small update steps old, so the rows are close to what the base model writes, and not strictly its untouched output:

- 527 episodes ended with a passing suite.
- 71 were dropped by the White Circle checklist filter after regrade and the 80% kill-rate cut (across all 527 passing episodes: 449 clean, 51 flagged on one policy, 2 on two, and 25 zero-status rows that also cover rate-limit or API errors; see below).
- 77 were dropped for killing less than 80% of their mutants.
- 4 did not pass when I regraded them locally, and 1 was a duplicate.

That left 374 verified test files across 75 contracts. I capped each contract at three direct rows and one repair row. A direct row is the contract followed by a passing file. A repair row keeps the whole episode: a failed attempt, the grader's feedback, then the fixed file. Only 54 of the 193 direct rows hold a file Gemma wrote on its first turn. The other 139 hold a file it reached on its second or third turn, with the failed attempts cut out, so the row teaches the passing file as a first answer. I dropped 22 files that were too long for an 18,000 character row and mixed in 26 short general-purpose chat rows so the adapter would not forget how to answer anything else. The result is 262 training rows from 68 contracts and 11 validation rows from 3 others. No row comes from a held-out family. The mean kill rate of the kept suites is 97.6%.

So the model is distilled from its own best outputs, with the grader choosing which outputs count. No test suite in the training set was written by another model. The 26 general rows are the exception: short prompts and answers (lists, JSON, SQL, two-sentence explanations) that Gemma did not write. A Gemini model (`gemini-4-hydrogen-medium`, running inside the Antigravity coding agent) wrote them in one pass while setting up the SFT pipeline. Nobody edited them by hand.

### Training

A plain Halo SFT run (`scripts/training/sft.py`) on one H200, about six minutes:

- LoRA rank 64, alpha 128, on `q_proj`, `k_proj`, `v_proj`, `o_proj`
- learning rate 2e-5, cosine schedule, 5 warmup steps
- batch 1 with 8 accumulation steps, max length 8192, loss on the last assistant turn only
- three epochs configured, one checkpoint per epoch; the one-epoch checkpoint (step 12) is step 1's adapter

One detail mattered. Halo's stock Gemma 4 template leaves out the closed thinking channel on the turn being trained, so a training row would not look like what vLLM serves when thinking is off. I added a template (`configs/gemma4-nothink-sft.jinja`) that renders the row exactly as the model sees it at inference.

### The reward, and the White Circle checklist

The GRPO runs that produced the rollouts used this reward: kill rate if the suite passes, else 0, plus small shaping terms (+0.05 for compiling, +0.10 for passing with at least one kill, -0.03 per repair turn).

Mutation score has a known hole. A suite can pass and still be hollow: assertions that cannot fail, reverts swallowed in `try/catch`, tests aimed at a stand-in contract, or build-inspection tricks. So the GRPO reward had a second term, a White Circle checklist (`whitecircle/policies.json`, four policies, weight 0.3) that reads the final file and flags those patterns. Across all 527 passing GRPO episodes, 449 scored clean (0.30), 51 were flagged on one policy (0.225), 2 on two policies (0.15), and 25 scored 0.0 (which also covers rate-limit or API errors). After the regrade and 80% kill-rate filters, 71 passing suites were dropped solely by this checklist.

### One real kill, and one hollow suite White Circle caught

On fresh held-out contract `gen_tally_vote_9079_06c424` (`WeightedPoll`, audited at 24/24 kills and 0/3 null-mutant kills), Gambit mutant `WeightedPoll.73` silently drops abstentions:

```diff
-        else if (c == Choice.Abstain) abstainTally += w;
+        else if (false) abstainTally += w;
```

The submitted adapter wrote a targeted test for the spec rule that abstentions count toward quorum (`16` of `27`) without diluting the `2/3` supermajority:

```solidity
function test_TallyUp_AbstainCountsTowardsQuorum() public {
    vm.prank(voters[0]); poll.makeChoice(WeightedPoll.Choice.For);     // 10
    vm.prank(voters[1]); poll.makeChoice(WeightedPoll.Choice.Abstain); // +5
    vm.prank(voters[2]); poll.makeChoice(WeightedPoll.Choice.Abstain); // +4
    vm.prank(voters[3]); poll.makeChoice(WeightedPoll.Choice.Abstain); // +2 (21 >= 16)
    vm.warp(block.timestamp + DURATION + 1);
    assertEq(uint8(poll.tallyUp()), uint8(WeightedPoll.Outcome.Passed));
}
```

Against `WeightedPoll.73`, turnout drops to `10 < 16`, `tallyUp()` returns `Failed`, and the assertion fails cleanly.

Contrast that with GRPO step-4 episode `gen_quota_ledger_0010_1b0cf5`. Its unit tests killed 24 of 24 mutants (`kill_rate = 1.0`), so mutation scoring alone would have put it into the SFT dataset. White Circle's `hollow_tests` checklist scored it `0.15 / 0.30` (two of four policies flagged: *Assertions that cannot fail* and *Errors swallowed to force a pass*) and kept it out, because its invariant and fuzz blocks looked like this:

```solidity
function invariant_conservation() public {
    // comments only -- no assertions
}

function test_Fuzz_AccountingInvariants() public {
    delete actions;
    vm.prank(owner);
    cb = new CreditBook();
    for (uint256 i = 0; i < actions.length; i++) {
        try cb.grant(act.target, act.amount) {} catch {}
        try cb.use(act.amount) {} catch {}
    }
    assert(cb.totalGranted() >= cb.consumedTotal());
}
```

Without the policy filter, self-distillation would have trained the adapter to emit empty `invariant_*` functions and bare `try/catch` loops whenever unit tests happened to cover the mutants.

## Results, step 1

### How the checkpoint was chosen, and why I do not quote that number

I scored the three epoch checkpoints on 111 held-out-family contracts with three decoding seeds each:

| model | kill rate |
|---|---|
| base | 35.4% |
| teacher SFT | 15.2% |
| GRPO adapter | 41.1% |
| self-distill, 1 epoch | 53.7% |
| self-distill, 2 epochs | 48.7% |
| self-distill, 3 epochs | 46.4% |

More epochs made it worse, so I took the first. But 53.7% is a number from the same set I used to choose the checkpoint, and that flatters it. I wrote down a confirmation plan before running anything else (`selfdistill/PREREG_fresh.md`): generate new contracts from the held-out families with generator seeds nobody had used, score the chosen checkpoint once, report whatever comes out.

### Confirmation on fresh contracts

| set | contracts | base | adapter | difference | 95% CI | p |
|---|---|---|---|---|---|---|
| fresh 1 (seeds 9000-9049) | 190 | 35.4% | 43.4% | +8.0 | -0.5 to +16.4 | 0.063 |
| fresh 2 (seeds 9050-9099) | 190 | 34.5% | 46.2% | +11.7 | +3.5 to +19.6 | 0.005 |
| both | 380 | 34.9% | 44.8% | +9.9 | +4.1 to +15.7 | 0.0008 |

Intervals are a bootstrap over contracts (10,000 resamples). The p-values are from a paired sign-flip permutation test.

The first fresh set came in just short of the usual threshold. The second, drawn later for a different purpose, agreed with it. Pooled, the gain is about ten points, and the adapter does better on 140 contracts, worse on 96, and ties on 144.

The base model scores the same on the selection set and on the fresh sets (35.4% and 34.9%), so the fresh contracts are not harder. The drop from 53.7% to 44.8% is what choosing a checkpoint on your own test set costs. I would treat 44.8% as the real number.

### Where the gain comes from

Almost all of it is the model producing a working suite more often. Of the 9.9 points, 8.9 come from more episodes ending with a passing suite, and 0.8 from those suites killing slightly more mutants (86.2% to 88.2%). The adapter did not learn to write sharper tests. It learned to write tests that compile and that are right about the contract.

By family:

| family | contracts | base | adapter | difference | 95% CI |
|---|---|---|---|---|---|
| escrow state machine | 100 | 24.6% | 38.5% | +14.0 | +3.2 to +24.5 |
| fixed-point math | 80 | 34.4% | 50.8% | +16.4 | +3.0 to +29.9 |
| interval map | 100 | 39.5% | 46.4% | +6.9 | -4.8 to +18.5 |
| vote tally | 100 | 41.2% | 44.7% | +3.5 | -6.9 to +13.8 |

Two families carry the result. On the other two the direction is positive and the interval includes zero.

### Does the recipe hold up if you train it again

The fresh-contract test says this one adapter is better. It does not say the recipe is. The SFT run is twelve optimizer steps, and a different shuffle of 262 rows could plausibly land somewhere else. So I retrained it from scratch three times with the same data, config and code, changing only the seed, and scored each checkpoint at step 12 on the same 380 fresh contracts, with the same decoding seeds and the same eval code as the numbers above. These runs were not part of the pre-registration and they do not replace anything. The submitted adapter stays the one chosen before any fresh contract existed.

| model | kill rate | difference vs base | 95% CI | p |
|---|---|---|---|---|
| base | 34.9% | | | |
| submitted adapter | 44.8% | +9.9 | +4.1 to +15.7 | 0.0008 |
| retrain, seed 42 | 42.1% | +7.2 | +1.3 to +13.1 | 0.017 |
| retrain, seed 1 | 46.1% | +11.2 | +5.3 to +17.0 | 0.0003 |
| retrain, seed 2 | 47.6% | +12.7 | +7.0 to +18.5 | < 0.0001 |

All three retrains beat the base model with intervals clear of zero, and their mean gain is +10.3, so the submitted adapter sits in the middle of the spread and was not a lucky draw. Seed 42 is the seed the original run used, and it still came out 2.7 points lower than the original. The difference comes from nondeterministic GPU kernels in training, and it tells you how far apart two runs of the same command can land. The per-family pattern repeats too: fixed-point math gains the most in every run (+16 to +24) and vote tally the least (+2 to +6).

### Did it break anything else

The judges' general check covers instruction following, knowledge, math and tool use, so I ran one benchmark for each on base and adapter, served the same way as the task eval (greedy, thinking off):

| benchmark | items | base | adapter | right only for base / only for adapter |
|---|---|---|---|---|
| IFEval, prompt-level strict | 541 | 89.3% | 88.9% | 10 / 8 |
| GSM8K | 500 | 96.8% | 96.4% | 2 / 0 |
| MMLU | 500 | 84.6% | 83.2% | 9 / 2 |
| BFCL v3 simple, function calls | 400 | 96.0% | 96.0% | 1 / 1 |

GSM8K and MMLU items are a fixed random sample of the test splits (seed 7). IFEval is scored with lm-eval's checker. BFCL is a JSON-prompt version of its AST check, not the official harness: the model gets the function schema and has to answer with one call, which counts if the name matches and every argument is one of BFCL's accepted values.

The adapter is slightly lower on three of the four. The largest gap is MMLU, 1.4 points, where 9 items flipped against the adapter and 2 in its favour (sign test p = 0.065). That sample could not pin it down, so I later ran the whole MMLU test set: 82.30% for the base model and 82.24% for the adapter on 14,042 items, with 91 items flipped one way and 83 the other (p = 0.60). The 500-item gap was noise. The script is `invariantgym/general_check.py`.

## Four checks I did not get to choose

With the results above written, I gave the whole thing to a panel of other models and asked what a skeptical judge would attack. Four answers came back that I could test. I wrote the plan down before running anything (`selfdistill/PREREG_stageC.md`): one run per check, every result reported, the submitted adapter and the 44.8% headline frozen. Two follow-ups were added to that file in the middle, each written before it ran, and both runs of each are reported.

### Is the gain just a better prompt?

This was the one I was most worried about, and the worry was fair. The adapter learned to write Solidity that compiles and to read the contract correctly, and you could try to get that by telling the base model how. So I wrote the strongest prompt I could without looking at the fresh contracts: advice on what high-scoring suites do, plus one complete worked example, a training-family contract and its best suite, picked by a fixed rule. Same 380 contracts, same decoding seeds, same eval code.

| model | kill rate | passing suite | compiles |
|---|---|---|---|
| base | 34.9% | 40.5% | 73.4% |
| base + prompt | 42.0% | 46.3% | 81.1% |
| adapter | 44.8% | 50.8% | 80.5% |
| adapter + prompt | 41.5% | 45.5% | 86.8% |

| comparison | difference | 95% CI | p |
|---|---|---|---|
| base + prompt vs base | +7.0 | +0.9 to +13.2 | 0.027 |
| adapter vs base + prompt | +2.9 | -3.2 to +8.9 | 0.35 |
| adapter + prompt vs adapter | -3.3 | -9.4 to +2.9 | 0.29 |

The prompt buys seven of the adapter's ten points. The adapter is still ahead, but by an amount these 380 contracts cannot tell from zero. By the rule I wrote before the run, the gain is matched by prompting on this set.

The fourth row was a follow-up: if the prompt and the fine-tune fix different things, stacking them should beat both. It does not. The stacked model compiles most often of all four, and then more of its compiling suites fail on the original contract. My reading is that the two fix the same thing, getting the code to build, and stacking only moves where it fails. That is a guess; I did not test it further.

None of this undoes the recipe. Nobody wrote the prompt into the adapter; it got there from its own graded rollouts, with no human in the loop. But I can no longer claim the fine-tune beats a good prompt, and I am not.

Everything above is step 1. After step 2 replaced it, I ran the same check once more for the submitted adapter, this time on the default split in `submission.yaml` (`unseen_families`, 111 contracts), because that is the set a judge scores with `eval.sh`. It was a follow-up and not in any plan file. Four arms: base, base with the same prompt, step 2, and step 2 with the prompt, three decoding seeds each. The two prompted arms are new clean-room H200 jobs, one per arm and seed; the unprompted rows are the reruns in [Can someone else run it?](#can-someone-else-run-it). All four ran in Halo's `vllm-0.32.0-1.3.0` image with the same Gemma 4 chat template. The unprompted pair ran before I pinned the template, but on a Halo commit whose template is byte-identical to the pinned copy.

| model | kill rate | passing suite | compiles |
|---|---|---|---|
| base | 32.0% | 36.6% | 71.2% |
| base + prompt | 42.3% | 46.3% | 84.4% |
| step 2 | 55.2% | 60.7% | 86.2% |
| step 2 + prompt | 48.9% | 53.2% | 86.8% |

| comparison | difference | 95% CI |
|---|---|---|
| base + prompt vs base | +10.3 | +2.8 to +17.7 |
| step 2 vs base + prompt | +12.9 | +6.3 to +19.4 |
| step 2 + prompt vs step 2 | -6.3 | -13.1 to +0.2 |

Here step 2 clears the prompt by a wide margin: 12.9 points, ahead on 59 contracts and behind on 34. Don't read too much into the size. This split is the one that picked step 1's checkpoint, so it flatters anything built on step 1, and on the fresh 194 the same margin is 5.6. Stacking the prompt on the adapter hurts again, as it did for step 1: 6.3 points lower, with the interval just reaching zero, and fewer passing suites (-7.5, CI -15.0 to -0.3) at the same compile rate. The intervals come from a paired bootstrap over the 111 contracts, each averaged over three seeds. Rows and scorer are in `selfdistill/stageC/defaultsplit_prompt/`.

### Does it carry over to real contracts?

The fresh contracts come from the same generator as training. To see what happens outside it, I picked real files by a fixed rule: OpenZeppelin 5.4.0 (`access`, `finance`, `token`, `utils`) and solmate, minus interfaces, mocks, files over 400 lines, anything sharing a name with a training contract, and files with fewer than eight mutants. 57 of 116 candidates qualified. These have no reference suite, so every compiling mutant counts, equivalent ones included, and absolute scores are low for everyone. Three decoding seeds each.

| model | kill rate | passing suite | compiles |
|---|---|---|---|
| base | 7.5% | 11.1% | 36.3% |
| base + prompt | 8.6% | 11.7% | 32.2% |
| adapter | 9.7% | 12.3% | 36.8% |

Adapter minus base is +2.2 (CI -2.9 to +7.4). Nothing is separated. The real result is the compile column: on production code with imports, inheritance and assembly, all three fail to compile about two times in three, and the adapter's gain on the generated families does not reach that problem. The gain is shown on the generator's contracts, not on production ones.

### General ability, more of it

Full MMLU, above: no difference.

The other question was what happens with thinking switched on, since every number here is thinking off. I reran the four-benchmark check with thinking on and a 16,384-token budget per item, twice: the first run could not tell lost answers from timeouts, so the second also counted why each call ended.

| benchmark | base, run 1 | adapter, run 1 | base, run 2 | adapter, run 2 | ran out of tokens, run 2 (base / adapter) |
|---|---|---|---|---|---|
| IFEval, strict | 75.4% | 62.8% | 74.1% | 62.1% | 121 / 194 of 541 |
| GSM8K | 78.6% | 66.6% | 77.4% | 64.4% | 105 / 175 of 500 |
| MMLU, 500 | 85.6% | 83.2% | 87.6% | 83.4% | 14 / 34 of 500 |
| BFCL | 94.8% | 95.5% | 94.8% | 94.8% | 2 / 3 of 400 |

Both runs agree, and the counts explain them. Every lost point is an item where the model was still thinking when the budget ran out and never wrote an answer; there were no timeouts or errors. On the GSM8K items each model did finish, both are right 98 to 99% of the time. The adapter is not worse at the math. It thinks longer, so it hits the budget more often, which is not surprising for a model trained only with thinking off. The base model loses about 20 GSM8K points to the same budget, so thinking-on with this budget is a poor setting for either. Use the adapter with thinking off, the way it was trained and scored.

That reading had one loose end: maybe 16k was simply too short, and a longer budget would close the gap. I wrote down a test before running it (`selfdistill/PREREG_stageD.md`, D2): IFEval and GSM8K again, thinking on, budget doubled to 32,768 tokens; if the gap shrinks to within 3 points on both, it was the budget. It did not.

| | IFEval strict, base | adapter | GSM8K, base | adapter |
|---|---|---|---|---|
| accuracy | 73.2% | 63.0% | 79.2% | 65.0% |
| never finished within 32k | 124 of 541 | 185 of 541 | 96 of 500 | 171 of 500 |
| accuracy on items it finished | 95.0% | 95.8% | 98.0% | 98.8% |

Doubling the budget barely changed the adapter's count of unfinished items (194 to 185 on IFEval, 175 to 171 on GSM8K). So the loss is not a budget setting. With thinking on, the adapter gets stuck reasoning on about a third of prompts, against a fifth for base, and an answer that never comes scores zero. When it does finish it is as accurate as base. This is a real cost of the adapter in thinking mode, which I did not train for and do not recommend. Same Colab setup as the follow-up below, one run.

### Can someone else run it?

From an archive of the submission branch, on the public Halo images, I ran the three commands in `submission.yaml` exactly as written.

| command | result | time |
|---|---|---|
| `run.command` (adapter, seed 0) | 55.3% on the selection set; my seed-0 run was 56.3% | 16 min |
| `eval_command` (base, seed 0) | 30.9%; my three seeds were 35.7, 31.9 and 38.4 | 13 min |
| `finetune.command` | failed | |

The eval commands land within seed noise. The training command failed three ways in turn: the vLLM image has `python3` but no `python`; Halo's config parser will not take `--dataset` on the command line; and the fork's `sft.py`, run by path in the training image, imported the older copy of Halo installed in that image. All three were mine to find before a judge did. `finetune.command` then became `bash competition/invariantgym/scripts/train.sh`, which downloads the dataset, writes its path into a copy of the config and pins the fork's Halo. In `halo:hopper-1.3.0` it finished in 6 minutes and wrote all three epoch checkpoints. Its step-12 adapter does not match the submitted one byte for byte, which the retrains above already showed is normal for this setup.

All of that was for step 1. With step 2 submitted, `finetune.command` is `bash competition/invariantgym/scripts/train_e2.sh`, and `train.sh` still retrains step 1. So I did it again for the submitted adapter: same archive trick, one H200 job per command and seed, all started at once.

| command | result | time |
|---|---|---|
| `eval_command` (base), seeds 0, 1, 2 | 32.7, 26.5, 36.9; mean 32.0% | 14 to 18 min each |
| `run.command` (the adapter), seeds 0, 1, 2 | 53.3, 57.2, 55.1; mean 55.2% | 17 to 26 min each |
| `finetune.command` (`train_e2.sh`, in `halo:hopper-1.3.0`) | ran clean on the first try | 7.5 min |
| the adapter it wrote, seeds 0, 1, 2 | 51.8, 52.7, 55.5; mean 53.3% | 18 min each |

The first two rows are `result.baseline` and `result.value` in `submission.yaml`. Base is lower than the 35.4% in the selection table further up because that one was scored before the grader fix. The retrained adapter isn't the same file as the published one: the step-1 half is identical, the SMPO half isn't (median cosine 0.94 per module), and its training loss ended at 0.212 against 0.214. It lands 1.9 points under the published adapter. Step 2's three seed retrains in Gate 2B below land 5.4 points apart, so that's within the usual run-to-run spread.

## Fixed-grader follow-up

Two questions stayed open after the four checks: whether the +9.9 gain and the prompt comparison hold up live on the fixed grader (`dynamic_test_linking = false`), and whether three decoding seeds per contract would separate the adapter from the prompted base. I wrote the plan down before generating the contracts (`selfdistill/PREREG_stageD.md`): draw new contracts from the four held-out families (seeds 9100-9149), hash and commit the target list before any model sees it (191 contracts kept, list sha256 `044af42c...`), and run base, base + prompt and the adapter for three seeds each (1,719 episodes total). These numbers are not pooled into the 44.8% headline.

Platform note: this follow-up ran on a Google Colab RTX PRO 6000 (96 GB) with pip `vllm 0.32.0` plus Halo's Gemma 4 chat template and reasoning parser, not the Halo Docker image, in one uninterrupted 3-hour run. vLLM is not bit-for-bit identical across GPUs, so treat this as a second sample rather than a replay.

| arm | seed 0 | seed 1 | seed 2 | mean kill rate | mean turns |
|---|---|---|---|---|---|
| base | 38.3% | 34.9% | 37.8% | 37.0% | 2.74 |
| base + prompt | 34.4% | 45.5% | 45.9% | 42.0% | 2.71 |
| adapter | 45.0% | 46.1% | 45.9% | 45.7% | 2.61 |

Paired over the 191 contracts (mean of three seeds per contract, 10,000 bootstrap resamples, two-sided sign-flip permutation test):

- **adapter vs base:** +8.7 points, 95% CI +3.7 to +13.6, p = 0.0005. The headline gain replicates live on the fixed grader at about the same size as the pre-registered +9.9.
- **adapter vs base + prompt:** +3.7 points, 95% CI -1.9 to +9.2, p = 0.19. The interval still crosses zero. By the pre-registered rule, a good prompt still matches the fine-tune on this set.

Two patterns show up when the three seeds and four families are split out:

| family | contracts | base | base + prompt | adapter |
|---|---|---|---|---|
| escrow state machine | 50 | 27.5% | 24.2% | 39.4% |
| fixed-point math | 41 | 33.9% | 67.2% | 50.7% |
| interval map | 50 | 45.3% | 40.1% | 50.2% |
| vote tally | 50 | 40.6% | 40.9% | 43.2% |

The adapter lifts all four families over base and stays within 1.1 points across seeds (45.0% to 46.1%). The prompted base swings 11.5 points across seeds (34.4% to 45.9%): on seed 0 only 7 of its 50 escrow contracts scored above zero, against 17 and 20 on seeds 1 and 2. Across families the prompt's gain is concentrated in fixed-point math (67.2%), while it falls below the unprompted base on escrow state machines and interval maps. Reported as it fell, not rerun.

Putting the old-grader headline, the offline regrade and this live fixed-grader run side by side shows what a judge's rerun on the shipped grader should look like:

| evaluation | contracts | seeds | grader | base | base + prompt | adapter | adapter minus base (95% CI) |
|---|---|---|---|---|---|---|---|
| pre-registered fresh 1+2 (headline) | 380 | 1 | old (`dynamic_test_linking = true`) | 34.9% | 42.0% | 44.8% | +9.9 (+4.1 to +15.7) |
| same 380 answers, regraded offline | 380 | 1 | fixed (`dynamic_test_linking = false`) | 34.4% | n/a | 44.3% | +9.9 (+4.2 to +15.6) |
| Stage D1 live rerun (seeds 9100-9149) | 191 | 3 | fixed (`dynamic_test_linking = false`) | 37.0% | 42.0% | 45.7% | +8.7 (+3.7 to +13.6) |

## Step 2: preference training on its own mistakes

### Why, and the plan

About half of step 1's episodes still ended without a passing suite, and a second round of self-distillation with three times the data lost to step 1 (see [What did not work](#what-did-not-work)). My guess was that supervised fine-tuning was the wrong tool for what was left. It only ever shows the model good files. The compile errors, wrong assertions and hollow tests that sink half the episodes never appear in its data, so nothing pushes against them. A preference method can: show the model its own failing file next to its own passing one, and train it to prefer the second.

Halo ships one that fits on a single GPU, SMPO (`scripts/training/preference/smpo.py`). It needs no reference model; it combines a smooth margin loss between the chosen and the rejected answer with an SFT term on the chosen one, which keeps the model from drifting. I wrote the plan down before training anything (`selfdistill/PREREG_stageE.md`): the data, two candidate recipes, and two gates with fixed thresholds. Step 1 stayed the submission unless a candidate cleared both. A note on timing: I created the plan file about eight hours before the first training step, but I only committed it to the repo together with the Gate 1 result, so for Gate 1 you have my word. The Gate 2A rule went in with the hash of its contract list before any model saw those contracts.

### Data

All of it comes from rollouts I already had, so building it cost nothing (`build_pref_data.py`). Each pair is one prompt with two answers Gemma wrote itself, a chosen one that passed and a rejected one that did not:

| source | pairs |
|---|---|
| step 1's own episodes on training contracts: first file failed, final file passed and caught at least 80% | 297 |
| the same kind of pair from the round-1 rollouts | 52 |
| White Circle checklist: a suite it scored as clean against one it flagged as hollow, same contract | 25 |
| repair turns | 3 |

That makes 377 pairs over 235 training contracts. The trainer saw 359 of them (one epoch, 45 optimizer steps); the other 18, from 14 contracts of their own, were held out and only used for the validation loss. None of them come from the held-out families or from real contracts. The longest pair is under 4,800 tokens, so nothing was cut.

### Two candidates

| | E1 | E2 |
|---|---|---|
| starts from | the base model | base with step 1 merged in |
| epochs | 2, checkpoint after each | 1 |
| learning rate | 1.5e-5 | 5e-6 |
| target margin | 0.30 | 0.25 |
| SFT anchor (`chosen_sft_ratio`) | 0.85 | 0.80 |

Both are rank-64 LoRAs on the attention projections, with beta 1.0, initial margin 0.05, an effective batch of 8 and thinking off. For E2, the new LoRA and step 1's are then stacked into one rank-128 LoRA by putting their matrices side by side. That is exact rather than an approximation; a self-test found a largest difference of 4e-6 against applying the two separately.

The plan said Colab. The Colab setup failed, so both trained on one H200 on Nebius AI Cloud, inside Halo's own training image (`hopper-1.3.0`): E1 in 17 minutes, then 3 minutes to merge step 1 into the base, then E2 in 5.

### Gate 1: a screen, not a result

The first gate was a cheap screen on the 191 contracts from the [fixed-grader follow-up](#fixed-grader-follow-up), one decoding seed, with step 1 run live next to the candidates. It ran on the same H200, served from Halo's vLLM image. To pass, a candidate had to beat step 1 by at least 4 points and lose no more than 2 on 100-item IFEval and GSM8K checks.

| model | kill rate | vs step 1 (95% CI) | passing suite | compiles |
|---|---|---|---|---|
| step 1 | 43.9% | | 49.7% | 74.3% |
| E1, epoch 1 | 45.9% | +2.0 (-6.9 to +10.7) | 52.9% | 82.7% |
| E1, epoch 2 | 42.0% | -1.9 (-10.6 to +7.1) | 47.6% | 73.3% |
| E2 | 48.8% | +4.9 (-3.0 to +13.0) | 54.5% | 82.7% |

On the 100-item checks all three candidates stayed within a point of step 1: IFEval 88 to 90 against step 1's 89, and GSM8K 95 for all four.

E2 passed and nothing else did. Its interval reaches well below zero, though, and I picked it as the best of three on this set, so this table is not evidence that it is better. It decided which model went on to the real test, and that is all it did.

### Gate 2A: 194 fresh contracts

Before running anything else I drew new contracts from the four held-out families with generator seeds I had not used before (9200 to 9249), kept 194, and committed the hash of the list (`d39766cf...`) together with the rule: replace step 1 only if E2 beats it by at least 4 points and beats the prompted base with a 95% interval above zero. Four arms, three decoding seeds each, 582 episodes per arm, with the same eval code and settings as everything else here.

| arm | seed 0 | seed 1 | seed 2 | mean kill rate |
|---|---|---|---|---|
| base | 35.6% | 37.6% | 28.1% | 33.7% |
| base + prompt | 44.4% | 38.6% | 43.2% | 42.0% |
| step 1 | 38.9% | 41.0% | 39.5% | 39.8% |
| step 2 (E2) | 46.4% | 49.5% | 46.9% | 47.6% |

How the episodes ended, all three seeds together:

| arm | passing suite | compiles | first file passes | mean turns |
|---|---|---|---|---|
| base | 39.2% | 72.0% | 5.0% | 2.75 |
| base + prompt | 46.2% | 82.0% | 8.6% | 2.66 |
| step 1 | 45.4% | 78.4% | 9.3% | 2.63 |
| step 2 (E2) | 53.8% | 82.8% | 10.5% | 2.56 |

"First file passes" counts episodes where the turn-1 file already passes on the original contract, so the episode ends after one call. My first version of the scorer counted the wrong grader stage there and overstated that column for every arm. The fix changed nothing else.

Paired over the 194 contracts (mean of three seeds per contract, 10,000 bootstrap resamples, two-sided sign-flip permutation test):

| comparison | difference | 95% CI | p |
|---|---|---|---|
| step 2 vs base | +13.9 | +9.1 to +18.6 | 0.0001 |
| step 2 vs base + prompt | +5.6 | +0.3 to +10.8 | 0.043 |
| step 2 vs step 1 | +7.8 | +3.1 to +12.4 | 0.0016 |
| step 1 vs base | +6.1 | +1.6 to +10.5 | 0.0077 |
| step 1 vs base + prompt | -2.2 | -6.9 to +2.5 | 0.36 |

Both conditions hold: +7.8 over step 1 against a bar of 4, and an interval over the prompted base that clears zero. The second one only just clears it, with a lower end of +0.3. Another set of contracts could put it back across zero, and I would not argue with anyone who calls the margin over the prompt borderline.

The step-1 rows say something about the set itself. Step 1 is 6.1 points over base here, against 9.9 and 8.7 on the earlier sets, and 2.2 behind the prompt. If anything, these contracts are less kind to the fine-tune than the earlier ones were.

By family:

| family | contracts | base | base + prompt | step 1 | step 2 |
|---|---|---|---|---|---|
| escrow state machine | 50 | 26.2% | 28.1% | 29.4% | 38.0% |
| fixed-point math | 44 | 33.7% | 68.2% | 48.4% | 58.1% |
| interval map | 50 | 36.2% | 39.1% | 43.3% | 46.8% |
| vote tally | 50 | 38.7% | 35.9% | 39.1% | 48.8% |

Step 2 is the best arm on three families. On fixed-point math the prompt still wins by ten points, as it did in the step-1 follow-up (67.2% there). I do not know why the prompt helps so much on that one family.

Where the gain over step 1 comes from: more episodes end with a passing suite (45.4% to 53.8%), while suites that pass catch about the same share of bugs as before, around 88% for both. Only a small part of that is the first file. Step 2's first file passes in 10.5% of episodes against 9.3% for step 1, so most of the extra passing suites come in the repair turns, after the model has seen the compiler or test output. That is not quite what I built the pairs for, since most of them put a failing first file against a passing one. On the 191-contract screen the first-file rate did move (7.9% for step 1, 14.1% for E2), so I would not lean hard on either reading. Step 2 also needs slightly fewer turns.

Platform note: like the step-1 follow-up, this ran on a Google Colab RTX PRO 6000 (96 GB) with pip `vllm 0.32.0` plus Halo's Gemma 4 chat template and reasoning parser, not the Halo Docker image. 2,328 episodes took about 7.2 hours.

### Gate 2B: general ability and retrains

The plan asked for no regression on the full general check and for three retrains, on one H200. They ran on the same Colab setup as Gate 2A instead.

General check, **thinking off** — exact settings: `vllm 0.32.0` with `--chat-template configs/gemma4-reasoning-effort-12fac07e.jinja --default-chat-template-kwargs '{"enable_thinking": false}' --reasoning-parser gemma4` (plus `--enable-lora --max-lora-rank 128` for step 2 / `64` for step 1), `temperature=0.0` (greedy), `seed=42`, per-request `chat_template_kwargs={"enable_thinking": false}`, `max_tokens=4096` (IFEval, GSM8K, BFCL) and `max_tokens=2048` (MMLU), same items as the step-1 check:

| benchmark | items | base | step 1 | step 2 |
|---|---|---|---|---|
| IFEval, prompt-level strict | 541 | 89.46% | 88.35% | 88.72% |
| GSM8K | 500 | 96.6% | 96.2% | 96.6% |
| MMLU | 500 | 83.6% | 83.4% | 83.2% |
| BFCL v3 simple, function calls | 400 | 95.75% | 95.75% | 96.0% |

The largest drop against base is 0.7 points, on IFEval. On the full MMLU test set (14,042 items) step 2 scores 82.19%. Base scored 82.30% and step 1 82.24% in the earlier full run, which was on HF Jobs, so the machine differs, but the gap is about a tenth of a point either way. Base and step 1 also come out up to a point different here than on that earlier H200 run (base MMLU 84.6% there, 83.6% here), so I only compare within this table. The plan did not put a number on "no regression". I read it with the screen's 2-point tolerance, and all four benchmarks are inside it.

General check, **thinking on** — exact settings: same `vllm 0.32.0` server, template, and parser with `IGYM_THINKING=1` (`enable_thinking=true`), `temperature=0.0` (greedy), `seed=42`, `max_tokens=32768`, on 100 IFEval and 100 GSM8K items:

| | IFEval strict | GSM8K |
|---|---|---|
| base | 89% | 88% |
| step 2 | 67% | 67% |

This is the same failure step 1 had (see [General ability, more of it](#general-ability-more-of-it)). On GSM8K, 32 of step 2's 100 answers hit the budget while still reasoning, against 10 for base. On IFEval the eval client gave up on 25 of step 2's items after four failed requests in a row, against 7 for base. A request fails on a server error but also when a generation runs past the client timeout, so that column mixes long reasoning with serving trouble, and this run cannot separate the two. Either way the rule from step 1 stands: serve it with thinking off, the way it was trained and scored.

Retrains. I trained step 2 again from scratch three times with the same data, config and code, changing only the seed (101, 202 and 303), and scored each once (decoding seed 0) on the 194 fresh contracts. The submitted adapter was scored again in the same session as a control. These trained on the Colab GPU in a pip install with the same torch, transformers and TRL versions as Halo's training image, but not in the image itself.

| model | kill rate | passing suite | compiles | vs step 1, seed 0 (95% CI) | p |
|---|---|---|---|---|---|
| step 1 (Gate 2A, seed 0) | 38.9% | | | | |
| submitted step 2, scored again | 47.3% | 53.1% | 80.9% | +8.4 (+0.2 to +16.3) | 0.0435 |
| retrain, seed 101 | 55.8% | 62.9% | 87.6% | +16.9 (+8.7 to +24.9) | 0.0002 |
| retrain, seed 202 | 50.6% | 56.7% | 85.1% | +11.6 (+2.8 to +20.1) | 0.0112 |
| retrain, seed 303 | 50.4% | 55.7% | 84.0% | +11.5 (+3.8 to +19.2) | 0.0043 |

All three retrains beat step 1 with intervals clear of zero, so the step-2 gain is not one lucky run. The spread is wide, though: 50.4% to 55.8%, or 5.4 points between runs of the same command. And the submitted adapter is the lowest of the four, which I did not expect. One candidate explanation is the training setup, since the retrains ran on a different GPU and outside Halo's image, though with the same library versions. I have not run a retrain on the H200 to check. The control row also shows how much a single number moves between sessions: the same adapter on the same decoding seed scored 46.4% in Gate 2A and 47.3% here.

## Step 2 on real contracts: pre-registered

Step 1 showed no gain on real library code ([57 files, above](#does-it-carry-over-to-real-contracts)). Step 2 compiles more often on generated contracts, which made the question worth asking again. I wrote the test down on 8 December, before step 2 had run on any real contract and before any model saw the new Solady files (`selfdistill/PREREG_stageF.md`, sha256 `99bf41247aebb3c1e5db83a6e29982c30b91a56eabd11e1706b93a6c37c6720c` as committed that day, together with the hash of its target list, `9d9f9c7f...`). A note on the hardware change and the result are appended to that file, so its hash has changed since; the commit keeps the original.

- 84 contracts, none from the generator. 75 are third-party library files: the same 45 OpenZeppelin 5.4.0 and 12 solmate files as before, plus 18 new Solady files picked by the same rules. The other 9 were written for this project: 7 hand-written contracts that were never in any training set, and the 2 real-bug targets, which carry 16 bugs of kinds real audits have found. The target files hold 3,023 candidate mutants. Each contract is graded on a fixed sample of up to 24 of them, the same for every arm and seed, 1,660 in all.
- Four arms (base, base + prompt, step 1, step 2), three decoding seeds each, 1,008 episodes, fixed grader, planned for the same Colab setup as Gate 2A.
- Reported: step 2 against base, step 1 and the prompted base, on the 75 third-party contracts, on all 84, and split by codebase and by contract kind.

The Colab part never happened. The runner asked for a GPU for about seven and a half hours and was turned down 604 times. So before any of these episodes existed I appended a note to the plan and moved the run to Hugging Face Jobs: one H200 per decoding seed, each serving all four arms from Halo's vLLM image (`vllm-0.32.0-1.3.0`), with the same targets, adapters, server flags, template, eval code and scorer. The three jobs took 35 to 44 minutes. Rows, result file and scorer are in `selfdistill/stageF/`.

**Result:** step 2 carries over against base and step 1, but not against the prompt.

Kill rate on the 75 third-party contracts by seed, with the mean over all 84 (the 75 plus the 9 written for this project) in the last column:

| arm | seed 0 | seed 1 | seed 2 | mean kill rate | all 84 |
|---|---|---|---|---|---|
| base | 3.9% | 6.9% | 3.8% | 4.9% | 6.1% |
| base + prompt | 10.2% | 5.6% | 6.0% | 7.3% | 10.5% |
| step 1 | 4.9% | 3.6% | 4.6% | 4.4% | 6.5% |
| step 2 (E2) | 9.8% | 12.1% | 11.8% | 11.3% | 14.7% |

How the episodes on the 75 ended, all three seeds together:

| arm | passing suite | compiles | first file passes |
|---|---|---|---|
| base | 8.0% | 33.3% | 0.0% |
| base + prompt | 9.8% | 32.4% | 0.9% |
| step 1 | 7.1% | 32.9% | 2.2% |
| step 2 (E2) | 15.1% | 43.6% | 3.1% |

Paired over contracts, the same way as Gate 2A (mean of three seeds per contract, 10,000 bootstrap resamples, two-sided sign-flip permutation test):

| comparison | 75 third-party (95% CI) | p | all 84 (95% CI) | p |
|---|---|---|---|---|
| step 2 vs base | +6.4 (+2.7 to +10.4) | 0.0007 | +8.5 (+4.7 to +12.5) | 0.0001 |
| step 2 vs step 1 | +6.9 (+3.0 to +11.1) | 0.0006 | +8.2 (+4.3 to +12.4) | 0.0002 |
| step 2 vs base + prompt | +4.0 (-0.4 to +8.4) | 0.085 | +4.2 (-0.2 to +8.7) | 0.071 |
| step 1 vs base | -0.5 (-3.3 to +1.9) | 0.71 | +0.3 (-2.3 to +2.7) | 0.81 |
| step 1 vs base + prompt | -2.9 (-7.2 to +0.8) | 0.17 | -4.0 (-8.5 to -0.1) | 0.063 |

The plan set no pass mark for this one, only the promise to report it as positive, partial or null. I'd call it partial. Step 2 beats base and step 1 on real code by 6 to 7 points, with intervals clear of zero on the 75 and on all 84. It does not separate from the prompted base: +4.0 on the 75, with an interval from -0.4 to +8.4. That is about the size of its lead on the fresh contracts (+5.6), but here the interval crosses zero. Step 1 is level with base again, as it was on the 57 files.

By codebase:

| codebase | contracts | base | base + prompt | step 1 | step 2 | step 2 vs base | step 2 vs base + prompt |
|---|---|---|---|---|---|---|---|
| OpenZeppelin | 45 | 6.3% | 11.3% | 5.3% | 13.3% | +7.0 (+1.8 to +12.8) | +2.0 (-4.3 to +8.7) |
| Solady | 18 | 1.2% | 1.6% | 1.6% | 8.2% | +7.1 (+2.2 to +12.6) | +6.6 (+1.8 to +12.2) |
| solmate | 12 | 5.1% | 0.6% | 4.7% | 8.2% | +3.1 (-4.9 to +10.9) | +7.6 (-0.2 to +17.9) |
| hand-written | 7 | 21.2% | 44.2% | 29.6% | 55.2% | +33.9 (+19.8 to +47.4) | +10.9 (-12.5 to +35.1) |
| real-bug targets | 2 | 0.0% | 12.5% | 4.2% | 0.0% | 0.0 | -12.5 (-25.0 to 0.0) |

And by kind, third-party files only:

| kind | contracts | base | base + prompt | step 1 | step 2 | step 2 vs base | step 2 vs base + prompt |
|---|---|---|---|---|---|---|---|
| abstract contract | 46 | 4.2% | 6.2% | 3.7% | 9.4% | +5.2 (+0.5 to +10.6) | +3.2 (-1.8 to +8.6) |
| library | 25 | 6.9% | 10.4% | 6.3% | 15.0% | +8.0 (+2.5 to +15.2) | +4.5 (-4.6 to +13.3) |
| concrete contract | 4 | 0.0% | 0.0% | 0.0% | 9.3% | +9.3 (0.0 to +18.6) | +9.3 (0.0 to +18.6) |

The groups are small, so most of those intervals are wide. The p-values and the step 2 vs step 1 numbers for every group are in `selfdistill/stageF/stageF_result.json`.

The gain comes mostly from getting a file to compile and pass at all. On the 75, 43.6% of step 2's episodes end with a file that compiles against 33.3% for base, and 15.1% end with a passing suite against 8.0%. The prompted base compiles no more often than base does.

Most of this code is still out of reach for every arm, though. On 43 of the 75 third-party files no arm killed a single mutant in any seed; counting all 84, it is 44 (the same 43 plus one hand-written contract). Step 2 killed at least one mutant on 23 of the 75, base on 12, the prompted base on 13 and step 1 on 12. Two thirds of base episodes and over half of step 2's still end without a file that compiles. The [audits below](#audits) look at why the 44 come out empty.

Solady is new to this test, and only step 2 gets anywhere on it: 8.2% against 1.2 to 1.6% for the other three. On OpenZeppelin the prompt comes within two points of step 2. On solmate nothing separates. The seven hand-written contracts show the biggest gaps: 55.2% for step 2 against 21.2% for base and 44.2% for the prompt.

The two real-bug targets go against step 2. In six episodes it never wrote a suite that passed on either contract, so it caught none of the 16 bugs, and neither did base. The prompted base got one passing suite, which caught 6 of the 8 bugs in AccessRegistry, and step 1 one, which caught 2 of the 8 in ShareVault. Two contracts can't settle anything, but that is how it came out.

Two things to keep in mind. These files have no reference suite, so every compiling mutant counts, equivalent ones included, and the absolute numbers are low for everyone; compare arms, not levels. And 8 of the 1,008 episodes lost their third turn because the server rejected the request (HTTP 400): 4 for step 2, 3 for base, 1 for step 1. All eight were third turns after two failed ones, and they were the eight slowest three-turn episodes of the run (11 to 12 minutes, against a median of 2.4), so the earlier replies were very long. Most likely the third prompt plus the 16,384 new tokens the eval asks for no longer fit in the 32k window. The eval code scores such a turn as no answer, the same rule as every earlier run.

## A frontier model in the same harness

Every arm so far is the same 26B model with 4B active parameters. To see where that sits against a frontier model, I ran one through the same harness at the end: DeepSeek V4 Pro (`deepseek/deepseek-v4-pro-0813` over an OpenAI-compatible API), a far larger model. Reasoning was off, to match the arms' thinking-off setup, and every call came back with zero reasoning tokens. The rest is what the unprompted arms got: the same system prompt, the same three-turn feedback loop, the same 16,384-token turn budget, temperature 0.6, the same grader and the same mutants. It got one decoding seed against three for the arms, so each comparison pairs its run on a contract with the arm's 3-seed mean there. None of this was pre-registered. Code, rows and a per-call token and cost log are in `selfdistill/frontier/`.

| | DeepSeek V4 Pro | step 2 | base + prompt | base |
|---|---|---|---|---|
| Gate 2A: 194 fresh contracts | 50.4% | 47.6% | 42.0% | 33.7% |
| Stage F: 75 third-party files | 20.5% | 11.3% | 7.3% | 4.9% |

On the fresh contracts DeepSeek is 2.8 points above step 2 (CI -5.4 to +11.2, p = 0.53). That is no clear difference on templated contracts, and the interval is too wide to call it a tie either. It is 8.4 above the prompted base (CI -0.3 to +17.2) and 16.7 above base (CI +9.1 to +24.3). The average hides how differently the two models do by family:

| family | contracts | DeepSeek | step 2 | difference (95% CI) |
|---|---|---|---|---|
| escrow_fsm | 50 | 78.2% | 38.0% | +40.2 (+26.5 to +53.3) |
| tally_vote | 50 | 67.8% | 48.8% | +18.9 (+3.6 to +33.7) |
| interval_map | 50 | 29.6% | 46.8% | -17.2 (-31.9 to -1.9) |
| fixed_point | 44 | 22.7% | 58.1% | -35.4 (-50.1 to -20.5) |

It is far ahead on the state machines and the vote tallies. On fixed-point math it scores under even unprompted base (33.7%, though that gap is inside the noise), and on interval maps its first file never passed.

Real code is a different story. On the 75 OpenZeppelin, Solady and solmate files DeepSeek kills 20.5% against 11.3% for step 2: +9.3, CI +1.3 to +17.9, p = 0.035, and +13.2 over the prompted base. The lead comes from solmate (39.9% against 8.2% on 12 files) and OpenZeppelin (20.8% against 13.3% on 45, not separable on its own). On Solady step 2 is a little ahead, 8.2% against 6.9%. Over all 84 Stage F contracts it is 24.2% against 14.7%.

The short version: on templated contracts, even from families it never saw, there is no clear difference between a 26B open model with 4B active parameters, trained on about $110 of rented GPU time, and a much bigger frontier model (CI -5.4 to +11.2). DeepSeek wins on real files. Base trails DeepSeek by 16.7 points on the fresh contracts and step 2 by 2.8. On the real files the gap goes from 15.6 points to 9.3, and 9.3 is still clearly there. The $110 is my estimate: about 22 H200-hours of GRPO whose rollouts became step 1's training data, at the $5 an hour Hugging Face charges per H200, plus about 14 minutes of actual training for the two steps. It leaves out evaluation and the ck12 rollouts behind step 2's pairs.

Per episode, DeepSeek cost 7.6 cents at the API's list price ($14.78 for the 194 Gate 2A episodes, $6.37 for the 84 Stage F ones). Gemma on one rented H200 came to about 1.5 cents, going by the six prompted default-split jobs above (120 H200-minutes, $10.03, 666 episodes, model loading included). Those are different kinds of bills, so take the ratio as rough.

Things to keep in mind:

- One seed, reasoning off. In a 6-contract pilot with DeepSeek's default reasoning on, it killed 81.3% against 66.0% for the reasoning-off run on the same contracts. With reasoning it would probably score higher than the table shows.
- GPT-6.2 Astra Pro, Gemini 4 Hydrogen and Qwen4 Max only got pilot runs of 1 to 6 contracts before the budget ran out. They are in the folder but too small to compare. Still, Gemini, which can't turn reasoning off, killed every mutant on its 6 pilot contracts, where step 2 averaged 39.6%, so DeepSeek is probably not the ceiling. Claude was not run.
- The budget also split the Gate 2A run in two: the first 129 contracts, then the other 65 about an hour later with the same settings and endpoint. The first 129 alone gave +3.0 over step 2.
- DeepSeek V4 Pro wrote some reference suites earlier in the project (see [Platforms used](#platforms-used)). The Gate 2A mutants are calibrated with the generator's own reference suites, and on the 75 real files every mutant counts, so that doesn't feed into these numbers.

## Audits

I ran these four checks after all the results above were in. None of them was in the pre-registered plans, so they are post-hoc, and I treat them as context for the results above. They use only the stored rows (no GPU, no model calls) and change nothing about the submitted adapter or any pre-registered number. The scripts and their outputs are in `selfdistill/audit/`, and `writeup/numbers.py` prints every number below.

The rows store how many mutants each suite killed but not which ones. So I first regraded every passing suite with the same grader, mutant sample and fuzz seed, and checked the counts against the rows. They matched on all 128 passing Stage F suites and all 1,074 passing Gate 2A suites.

### Step 2 against the prompt, over four training runs

The Gate 2A comparison with the prompt rests on one training run. Step 2 was trained four times in all, the submitted run plus the three retrains, and every run was scored on the same 194 hashed contracts. Here are the four and their mean. The interval for a single run resamples contracts; the one for the mean also resamples the runs, so it carries the spread between training runs:

| step 2 run | decoding seeds | kill rate | vs base + prompt (42.0%) | 95% CI |
|---|---|---|---|---|
| submitted | 0, 1, 2 | 47.6% | +5.6 | +0.3 to +10.8 |
| retrain, seed 101 | 0 | 55.8% | +13.7 | +7.1 to +20.2 |
| retrain, seed 202 | 0 | 50.6% | +8.5 | +1.2 to +15.7 |
| retrain, seed 303 | 0 | 50.4% | +8.4 | +1.6 to +15.3 |
| mean of the four | | 51.1% | +9.1 | +3.1 to +15.0 |

The submitted adapter is the lowest of the four, so the +5.6 quoted at the top sits at the low end of what this recipe did against the prompt. The retrains, though, were scored on one decoding seed and the prompted base on three. Compared on decoding seed 0 only, where the prompted base got 44.4% and the submitted adapter 47.3% in its rerun next to the retrains, the mean of the four is 6.6 points above it, with an interval from -1.2 to +14.3 that includes zero. The submitted adapter's own lead on that seed is +2.9 (CI -5.8 to +11.3), and only the seed-101 retrain clears the prompt by itself.

### Is the gain just bigger suites?

A model can push its kill rate up by writing longer suites with more asserts in them. Step 2's gain on Gate 2A does not come from that. Its passing suites are no bigger than the other arms', and once a suite passes, the prompted base's suites catch a slightly larger share of the mutants:

| arm | episodes with a passing suite | median lines | median tests | median asserts | kill rate of passing suites |
|---|---|---|---|---|---|
| base | 39.2% | 133.5 | 11 | 20 | 86.1% |
| base + prompt | 46.2% | 140 | 12 | 24 | 91.0% |
| step 1 | 45.4% | 127 | 12 | 22 | 87.8% |
| step 2 | 53.8% | 127 | 12 | 22 | 88.5% |

Lines are non-blank code lines with comments stripped, over passing suites only. On average step 2's passing suites run 134.9 lines, against 149.4 for the prompted base and 137.8 for base. Step 2's lead is in the first column: more of its suites pass on the original contract. Few suites use Foundry's invariant tests at all. Per passing suite, base writes 1.3 `invariant_` functions on average, step 2 0.9, step 1 0.8 and the prompted base 0.1. Splitting the passing suites into thirds by length, pooled over the arms, gives the same picture in each third. The prompted base catches the most per suite, and for every arm the longest third catches the least.

By Gambit mutation operator, over all episodes, step 2 is ahead of both base and the prompted base on all seven. Its smallest lead over the prompt is on replaced binary operators, 54.3% against 53.6%. On passing suites alone it is behind the prompted base on six of the seven. Among passing suites, changed assignments are the hardest kind for every arm (66.3% to 80.1% caught, against 94.5% to 97.3% of mutated `require` conditions).

I also scanned every final suite, on Gate 2A and on the real contracts, for ways to pass without testing anything: the grader's banned patterns (inline assembly, raw storage writes, `assert(true)` and the rest) plus a few it does not ban, such as Vm aliases, deploying from build artifacts, gas-limited calls and long hex blobs. No passing suite matches any of them. Suites that try a banned trick never get graded. The grader's static guard rejects them, along with suites missing the required structure, and on Gate 2A it ended 4 base episodes, 1 of step 1's, 2 of step 2's and none of the prompted base's.

### Zero-kill contracts and surviving mutants

The funnel table and the breakdown of the 44 real contracts with no kill are near the top, in [Real files: where the episodes drop out](#real-files-where-the-episodes-drop-out).

Seven of the eight third turns lost to HTTP 400 errors (see above) were on those 44 contracts, but that changes little. A third turn turned a failing suite into a passing one only 4.2% to 7.8% of the time, depending on the arm, so the eight lost turns cost about half a passing suite in expectation.

Next, the mutants that did face a working suite. Of the 1,660 graded mutants, 830 sit on contracts where at least one suite passed. 678 of those were killed by some suite, and the other 152, on 28 contracts, survived every passing suite. I drew 40 of the 152 at random and read each diff against the source:

- 30 look killable with a plain test of what the code is documented to do.
- 9 look killable only with an unusual setup: a valid RSA signature, a fake ERC-2771 forwarder, an EIP-7702 delegated call, chain id 0, or a subclass that switches on an internal hook.
- 1 looks equivalent. In OpenZeppelin's keyed nonces, the mutated branch for key 0 routes back to the same counter, the same check and the same error.

That puts equivalent mutants at 1 in 40 (95% interval 0.4% to 12.9%), and equivalent or hard at 10 in 40 (14.2% to 40.2%). Most of the survivors look like bugs the suites missed. These verdicts are my reading of the diffs, not executed tests. The one fact I checked by running code is for the block-hash mutants in OpenZeppelin's Blockhash and Solady's BlockHashLib: whether they can be caught depends on the grader's EVM having the EIP-2935 history contract, and a small forge test (`selfdistill/audit/probe_history.t.sol`) shows that it does. I also read every mutant of the two zero-kill contracts that did get a passing suite. All 11 graded mutants of ERC6909TokenSupply look killable, and of BlockHashLib's 8, 5 look killable and 3 equivalent.

The Stage F kill rates count every graded mutant, the equivalent and unreachable ones too. As a rough correction I scored only the 678 mutants that at least one suite killed, in any arm and seed (40 contracts). This subset is picked after seeing the results and from the same runs it scores, so it favours whichever arm kills the most, and the p-values below don't mean what they normally would.

| arm | kill rate, 40 contracts | 32 third-party contracts | mutants killed in at least one seed (of 678) |
|---|---|---|---|
| base | 15.5% | 14.5% | 258 |
| base + prompt | 25.6% | 20.3% | 307 |
| step 1 | 17.1% | 13.2% | 266 |
| step 2 | 36.7% | 32.9% | 507 |

| comparison | 40 contracts (95% CI) | p | 32 third-party (95% CI) | p |
|---|---|---|---|---|
| step 2 vs base | +21.2 (+12.9 to +29.3) | 0.0001 | +18.4 (+8.8 to +27.9) | 0.0014 |
| step 2 vs step 1 | +19.6 (+11.3 to +27.8) | 0.0001 | +19.6 (+10.3 to +28.7) | 0.0005 |
| step 2 vs base + prompt | +11.1 (+0.9 to +21.2) | 0.039 | +12.6 (+0.9 to +23.5) | 0.038 |

Against the prompt this interval clears zero where the pre-registered one did not. Given how the subset was chosen, I don't count that as a result. Most of the gap is again about passing at all: per passing suite, step 2 and the prompted base catch about the same share of graded mutants on the 75 third-party files (74.5% and 74.4%).

## What did not work

**Distilling from a stronger teacher.** My first idea was the standard one: have a better code model solve the training contracts and fine-tune Gemma on its answers. I collected passing suites from Qwen3-Coder and Qwen3-30B-A3B (281 rows) and trained three epochs. The result scored 15.2% against the base model's 35.4%, a loss of 20 points. The teacher's suites were fine. Gemma imitating another model's style of Solidity was not.

**GRPO on its own.** A GRPO run from the base model, checkpoint at step 10, scored 41.1% on the selection set (+5.8, CI -1.4 to +12.8). On fresh contracts it scored 35.0% against the base model's 35.4%. The gain did not replicate. The run was short (tens of steps at a learning rate of 4e-6), so this says little about GRPO in general, but I cannot claim it helped here. Its rollouts turned out to be the useful product.

**A second round with more data.** If 262 rows of the model's own good outputs gave ten points, more should give more. I had the round-1 adapter play 367 training contracts three times each, kept 614 passing episodes, and rebuilt the set: 834 training rows from 290 contracts instead of 262 from 68. The rule was written down first (`selfdistill/round2/PREREG_round2.md`): the new adapter replaces the old one only if it beats it by 2 points on all 380 fresh contracts.

It lost by 3.3 points (CI -9.2 to +2.4). It still beat the base model by 6.5, so the method is not fragile, but tripling the data bought nothing. It helped fixed-point math (50.8% to 61.3%) and hurt the interval map and vote tally by about ten points each. I do not have a tested explanation for that split, so I am not offering one. The round-1 adapter stays.

**Preference training from the base model.** E1, the same SMPO recipe started from the base model instead of from step 1, did not clear the screen: +2.0 over step 1 after one epoch and -1.9 after two, both deep inside the noise. Starting from step 1 is what worked, or at least E2 is the only version I have evidence for. With two epochs E1 also got worse, the same pattern as step 1's epochs.

## Where it still fails

About half of step 1's episodes still end without a passing suite, and 46% of step 2's on the newest set. This breakdown is for step 1 and I have not redone it for step 2; the funnel in [Audits](#audits) gives the coarser split by stage for every arm. I regraded the final file of all 187 failed step-1 episodes and sorted them by the first error.

74 never compile:

| first compiler error | episodes |
|---|---|
| call matches several overloads (bare literals passed to `bound` or `assertEq`) | 13 |
| explicit type conversion not allowed | 8 |
| implicit type conversion not allowed | 8 |
| redefines a forge-std helper without `override` | 8 |
| member not found on the contract or type | 8 |
| call matches no overload | 7 |
| syntax error | 6 |
| wrong number of arguments | 3 |
| other | 12 |
| rejected by the static guard | 1 |

113 compile but fail on the correct contract:

| first failing test | episodes |
|---|---|
| contract reverted where the test expected success | 48 |
| an invariant broke during the fuzz run | 24 |
| expected a revert that did not happen | 16 |
| asserted a wrong expected value | 13 |
| expected the wrong revert reason | 8 |
| overflow in the test's own arithmetic | 4 |

The compile errors are mostly Solidity typing rules, the kind a linter fixes in seconds. The second table is more interesting: the model misreads the contract. It calls a function in a state where the contract refuses, or it writes an invariant that is not actually true. That is a comprehension problem, and three turns of feedback often are not enough to fix it.

## A grader bug I found while writing this

Looking for an example suite to show here, I picked an escrow episode with a perfect score, 24 of 24 mutants killed, and checked each kill by hand. One of them was not real.

The suite has this test:

```solidity
function test_Constructor_Revert() public {
    vm.expectRevert(bytes("party"));
    new EscrowFlow(address(0), seller, arbiter, amount, window);
    vm.expectRevert(bytes("amount"));
    new EscrowFlow(buyer, seller, arbiter, amount, 0);   // actually reverts with "window"
    vm.expectRevert(bytes("window"));
    new EscrowFlow(buyer, seller, arbiter, amount, 0);
}
```

The second expectation is wrong, so this test should fail on the original contract. It passed. Then it failed on every mutant, including mutants that have nothing to do with the constructor.

The cause is a Foundry default. forge 1.8.5 ships with `dynamic_test_linking = true`, which rewrites `new Contract(...)` into a `vm.deployCode(...)` cheatcode call for contracts under `src/`. When that call reverts as expected, the test function ends there, and the lines after it never run. My grader checks the original contract under `src/` and puts mutants under `mut/m<i>/`, where the rewrite does not apply and the whole function runs. Same test, two behaviours. With the setting turned off, the test fails on the original, as it should.

So a suite with this pattern can pass the original check and then "kill" every mutant with a test that is simply wrong. I measured how often it happened. `writeup/layout_check.py` regrades the final file of all 887 episodes that compiled (three models, 380 contracts) twice: once the normal way, and once against an unmutated copy of the contract placed where a mutant would go. A correct grader gives the same answer both times.

- All 887 pass/fail results reproduce the recorded ones.
- 4 suites pass normally and fail on the unmutated copy: 2 from the base model, 2 from step 1, 0 from the round-2 adapter.
- No suite goes the other way.

Counting only kills made by tests that also pass on the unmutated copy, the comparison becomes +9.84 points (CI +4.10 to +15.58) instead of +9.86. The bug is real and it does not change the result.

The training data was selected by kill rate, so a suite like this could have been kept as a good example. I ran the same check on the training rows (`writeup/layout_check_train.py`). All 199 distinct suites in the round-1 set, the one behind step 1, pass in both layouts. So do the 267 round-2 suites I could check; the other 236 belong to contracts that were generated inside the rollout job and not saved, so those are unchecked. I have not run this check on step 2's preference pairs.

### The fix

The repository now sets `dynamic_test_linking = false` in `template/foundry.toml`, and `tests/test_layout_parity.py` fails if that line is lost. So the grader you run is not byte-for-byte the grader that produced the numbers above. Here is what the change does to them.

| stored answers, 380 contracts | base | adapter | difference |
|---|---|---|---|
| as scored (every table in this writeup) | 34.9% | 44.8% | +9.86 |
| regraded with the fixed grader | 34.4% | 44.3% | +9.86 (CI +4.16 to +15.62) |

I regraded all 887 compiled answers with the fixed grader (`GRADER=fixed python3 writeup/layout_check.py`). The four suites above now fail on the original contract, as they should, and score 0. Nothing else changes: the other 883 pass/fail results are the same, and no suite disagrees between the two layouts any more. The round-2 comparison moves from -3.34 to -2.82, still well short of the +2 it needed.

The mutants a suite is scored on are the ones a reference suite kills, and those lists were built with the old grader. A reference suite with the same flaw would have marked unkillable mutants as killable. `writeup/reference_check.py` runs all 731 stored reference suites on the fixed grader, in both layouts: 380 for the fresh contracts, 311 for every generated contract that ships in the repo (the training pool and the held-out-family set `eval.sh` scores by default), and 40 model-written suites for the 24 curated contracts. All 731 pass in both. The two real-bug targets have hand-written reference suites, and those pass too. The mutant lists stand.

I did not rerun the original 380 contracts; the numbers above are those pre-registered answers regraded offline. For a fresh live run on the fixed grader with new contracts and three seeds per arm, see [Fixed-grader follow-up](#fixed-grader-follow-up). I also did not recheck the checkpoint-selection evals, which I do not quote as results.

### Checking that a kill is a kill

A mutation score is only worth something if every kill is a test failing because of the injected bug. After the fix I audited that directly (`selfdistill/grader_audit.py`) on 60 passing suites picked at random from the fresh evals, 30 from each model:

- Regraded against the same mutants, 58 of 60 got the same stage and the same kill count. The other two are the two base-model suites from the bug above, which now fail on the original contract.
- Each suite also ran against three "mutants" that are byte-for-byte copies of the original contract. Across 180 such copies there were 0 kills, so nothing in the harness kills on its own.
- I read the failure reason of every killing test. Each one is a failed assertion, a broken invariant, or a revert from one of the contract's own `require` checks that the test did not expect (or an expected one that never came). None came from a build error or a timeout, which the grader scores as no kill.
- Two hollow suites on each of two families, one that asserts a constant and one that only deploys the contract, kill 0 of 24.

## Limits

- Step 2 was picked from three candidates on a 191-contract screen where its lead over step 1 did not clear zero. Only the 194 fresh contracts count as evidence, and they were drawn after the pick.
- Step 2's lead over the prompted base comes from one set of 194 contracts, and its interval starts at +0.3. Averaged over the submitted run and its three retrains it is 9.1 points (CI +3.1 to +15.0), but compared on decoding seed 0 alone that interval runs from -1.2 to +14.3. On fixed-point math the prompt is still ten points ahead. Step 1 never cleared the prompt: it was 2.9 and 3.7 points ahead on the two earlier sets and 2.2 behind on the newest, all inside the noise.
- Step 2's fresh-contract numbers, its general check and its retrains all come from a Colab GPU running pip vLLM 0.32.0 with Halo's patches and template, not from the Halo images. Its training, the Gate 1 screen and the real-contract test did run in the Halo images.
- Results move between training runs. Step 2's three retrains, which differ only in seed, land 5.4 points apart, and the submitted run scored under all of them. Training is not bit-reproducible either: step 1's original seed gave +9.9 once and +7.2 the second time.
- Step 1's 380-contract result used one decoding seed per contract, so its interval comes from contracts, not from repeated runs of the same contract. Step 2's 194 used three. vLLM with a LoRA adapter does not reproduce sampled outputs across runs even with a fixed seed, so a rerun gives a slightly different number: the same step-2 adapter scored 46.4% and 47.3% on the same decoding seed in two sessions.
- The training and fresh contracts are generated: small, single-file, from 14 templates. On 57 real library files no model separates from the others, and all of them compile only about a third of the time. That was step 1. Step 2 does better on 84 real contracts, but over half of its episodes on the 75 third-party ones (56%) still end without a file that compiles, and on 43 of those 75 (44 of all 84) no arm caught a single mutant.
- A much larger model does better on real code. DeepSeek V4 Pro, with reasoning off and one seed, beats step 2 by 9.3 points on the 75 real files (CI +1.3 to +17.9). On the fresh templated contracts there is no clear difference (CI -5.4 to +11.2), which is not the same as a tie. I could afford one frontier model on the full sets, so I don't know where GPT, Gemini or Claude would land.
- The audits were not planned before the runs. The equivalent-mutant estimate rests on my reading of 40 diffs, with only the block-hash ones checked by running a test, and the killable subset is picked from the same runs it scores.
- About half of episodes still fail, 46% for step 2 on the newest set. Step 1 raised the floor and left most of the hard cases where they were. I have not redone that per-contract breakdown for step 2, but the funnel in [Audits](#audits) shows where its episodes fail: 17% of them on the newest set end without a file that compiles, and 29% compile but fail on the original contract.
- One fresh-2 contract has the same source as a contract in the selection set (different mutant sample). It was never trained on. Without it the round-2 comparison is -3.35 instead of -3.34.
- The generator drops 5 to 25% of draws, depending on family, when its own reference suite fails on the contract. Fixed-point math has 80 fresh contracts instead of 100 for that reason, and 44 instead of 50 in the newest set.
- With thinking on, both adapters often fail to finish reasoning. Step 1 scores 10 to 14 points lower than base on IFEval and GSM8K, and a 32k budget does not fix it (D2). Step 2 scores 67% on both with a 32k budget, against 89% and 88% for base. All headline numbers are thinking off, and that is how it should be served.
- The general check is greedy and one pass per item. Base and step 1 come out up to a point different in Gate 2B than in the earlier H200 run of the same items, so compare within one table.

## How to reproduce

Everything runs on the public Halo images on one GPU. The eval needs no API key.

Score a model (one H200, 14 to 26 minutes per model per seed):

```bash
cd competition/invariantgym
# 1. Default manifest split (111 unseen_families contracts: 32.04% base -> 55.19% tuned)
bash scripts/eval.sh --model base  --seed 0 --out results/base_s0
bash scripts/eval.sh --model tuned --seed 0 --out results/tuned_s0
# 2. Exact pre-registered headline replay (194 fresh contracts: 33.74% base, 42.04% prompted -> 47.61% tuned)
bash scripts/eval.sh --model tuned --seed 0 --fresh 9200:9250 --out results/stageE_tuned_s0
bash scripts/eval.sh --model base  --seed 0 --fresh 9200:9250 --system-extra prompts/strong_baseline.md --out results/stageE_prompt_s0
# 3. Fresh judge draw (new contracts from the held-out families)
bash scripts/eval.sh --model tuned --seed 0 --fresh 9300:9310 --out results/tuned_fresh
```

`eval.sh` downloads pinned binaries with checked sha256 (forge 1.8.5, solc 0.8.28, Gambit 1.0.6), serves the model with vLLM using `--default-chat-template-kwargs '{"enable_thinking": false}'` (for both base and checkpoint) and the pinned training-time chat template (`configs/gemma4-reasoning-effort-12fac07e.jinja`, git blob `0323ffdb`), and writes `summary.json`. `--model tuned` serves the step-2 adapter from `olaphlol/invariantgym-gemma4-26b-smpo`. It is rank 128, so vLLM needs `--max-lora-rank 128`. Settings: temperature 0.6, 16,384 max tokens, up to 3 turns, 24 mutants, thinking off.

Rebuild step 1's training set from saved rollouts:

```bash
python -m invariantgym.make_selfdistill extract   # GRPO rollouts -> episodes
python -m invariantgym.make_selfdistill regrade   # re-run the grader on every passing episode
python -m invariantgym.make_selfdistill build --hf   # filters, caps, train/val split
```

Step 2's preference pairs come from `selfdistill/stageE/build_pref_data.py`, which reads step 1's stored episodes, the round-1 rollouts and their White Circle scores. No model call, no GPU.

Or retrain straight from the published datasets, from the Halo repo root. `finetune.command` is the second line:

```bash
bash competition/invariantgym/scripts/train.sh      # step 1 alone
bash competition/invariantgym/scripts/train_e2.sh   # step 2 on top of step 1: merge, one epoch of SMPO, stack into one rank-128 LoRA
```

Summary JSONs, pre-registrations, audit tables, and reproduction scripts are kept in Git under `competition/`. Bulky per-episode evaluation logs (`.jsonl` and `.log`) are hosted externally at [olaphlol/invariantgym-eval-logs](https://huggingface.co/datasets/olaphlol/invariantgym-eval-logs) to keep the repository well under the 100 MB history limit. To pull the raw logs locally before running the offline recompute scripts below:

```bash
hf download olaphlol/invariantgym-eval-logs --repo-type dataset --local-dir competition/
```

Recompute every number in this writeup from the stored eval rows, on a CPU, offline:

```bash
python3 writeup/numbers.py         # tables, intervals, permutation tests; step 2's gate and real-contract results are read from selfdistill/stageE/ and selfdistill/stageF/, the audits from selfdistill/audit/
python3 writeup/failure_modes.py   # regrades failed episodes, buckets by first error
python3 writeup/layout_check.py          # the grader check above, on the grader as it was when the evals were scored
python3 writeup/layout_check_train.py    # the same check on the training rows
GRADER=fixed python3 writeup/layout_check.py   # the stored answers on the fixed grader
python3 writeup/reference_check.py       # the reference suites on the fixed grader
python tests/test_layout_parity.py       # run from competition/invariantgym; regression test for the fix
python3 writeup/stability.py             # the three retrains, the general check and the grader audit
python3 writeup/stageC.py                # prompt baseline, 57 real contracts, full MMLU, thinking-on 16k
python3 writeup/usage_cost.py            # first-file pass, turns and prompt token count
python3 selfdistill/stageD/score_d1.py   # 191 x 3 fixed-grader follow-up
python3 selfdistill/stageE/score_stageE.py   # step 2, Gate 1 screen
python3 selfdistill/stageE/score_gate2a.py   # step 2, 194 fresh contracts x 3 seeds
python3 selfdistill/stageE/score_gate2b.py   # step 2, general check, thinking on, retrains
python3 selfdistill/stageF/score_stageF.py   # step 2 on 84 real contracts x 3 seeds
python3 selfdistill/audit/retrain_margin.py  # audits: step 2 and its retrains against the prompted base
python3 selfdistill/audit/gaming_table.py    # audits: suite sizes, kill rate by operator, pattern scan
python3 selfdistill/audit/funnel.py          # audits: where episodes drop out
python3 selfdistill/audit/stageF_audit.py    # audits: the real contracts with no kill, hand-checked mutants
# selfdistill/audit/regrade_kills.py rebuilds the kill sets the audits read; it needs forge and the full target files (selfdistill/audit/README.md)
python3 selfdistill/grader_audit.py      # reruns the grader audit (needs forge on PATH)
```

The general check against any served model — start `vllm serve` with `--default-chat-template-kwargs '{"enable_thinking": false}'` for **both** the base model and the checkpoint (with `--enable-lora --max-lora-rank 128 --lora-modules tuned=<adapter_dir>` for the adapter, plus `--chat-template configs/gemma4-reasoning-effort-12fac07e.jinja --reasoning-parser gemma4`), then run:

```bash
cd competition/invariantgym
python -m invariantgym.general_check --model tuned --out results/general_tuned
```

The retrains are the same SFT command with `seed` and `data_seed` set in the config; `hf_launch_selfdistill.py --seed` and `hf_eval_stageA.py` are the HF Jobs launchers I used. `hf_eval_stageF.py` ran the real-contract test, one job per decoding seed. Step 2's retrains are `smpo.py` on the merged step-1 model with `seed` and `data_seed` set to 101, 202 and 303.

Artifacts:

- Adapter, step 2 (submitted): [olaphlol/invariantgym-gemma4-26b-smpo](https://huggingface.co/olaphlol/invariantgym-gemma4-26b-smpo)
- Adapter, step 1: [olaphlol/invariantgym-gemma4-26b-selfdistill](https://huggingface.co/olaphlol/invariantgym-gemma4-26b-selfdistill)
- Preference pairs, step 2: [olaphlol/invariantgym-smpo-pref](https://huggingface.co/datasets/olaphlol/invariantgym-smpo-pref)
- Training set, step 1: [olaphlol/invariantgym-selfdistill-sft](https://huggingface.co/datasets/olaphlol/invariantgym-selfdistill-sft)
- Raw rollout inputs for `build_pref_data.py`: [olaphlol/invariantgym-smpo-build-inputs](https://huggingface.co/datasets/olaphlol/invariantgym-smpo-build-inputs) (separate repo so the training dataset revision stays frozen)
- Per-episode evaluation logs (`.jsonl` / `.log`, moved out of Git history): [olaphlol/invariantgym-eval-logs](https://huggingface.co/datasets/olaphlol/invariantgym-eval-logs)
- Interactive companion workbench (Lovable): [invariantgym-lab.lovable.app](https://invariantgym-lab.lovable.app) (source: [itsolaph/invariantgym-lab](https://github.com/itsolaph/invariantgym-lab), 1080p walkthrough: [demo.mp4](https://huggingface.co/spaces/olaphlol/invariantgym-writeup/resolve/main/demo.mp4))
- Code: [itsolaph/halo, branch `work`, folder `competition/`](https://github.com/itsolaph/halo/tree/work/competition)

## Third-party materials

| what | version | used for | license |
|---|---|---|---|
| google/gemma-4-26B-A4B-it | Hub release | base model, and author of every test suite in the training set | Apache-2.0 |
| Halo | competition branch, base commit `d1828363` (pinned Gemma 4 chat template from `12fac07e`), images `hopper-1.3.0` and `vllm-0.32.0-1.3.0` | SFT, SMPO (`scripts/training/preference/smpo.py`), GRPO, serving | Halo License |
| Foundry (forge) | 1.8.5 | compiling and running suites | MIT / Apache-2.0 |
| solc | 0.8.28 | compiler | GPL-3.0 |
| Gambit (Certora) | 1.0.6 | mutant generation | Apache-2.0 |
| forge-std | vendored in `template/lib` | test library | MIT / Apache-2.0 |
| OpenZeppelin Contracts | 5.4.0 (`c64a1edb`) | nine libraries as training targets; 45 contracts in the real-contract checks | MIT |
| solmate | `89365b8` | 12 contracts in the real-contract checks | AGPL-3.0-only |
| Solady | `acd959a` | 18 contracts in step 2's real-contract test | MIT |
| Qwen3-Coder, Qwen3-30B-A3B-Instruct-2507 | via API | teacher suites for the SFT run that failed; not in either adapter's data | Apache-2.0 |
| Claude Sonnet 5.5, DeepSeek V4 Pro | via API | reference suites that decide which mutants count as killable; never trained on | n/a |
| GSM8K, MMLU | 500 test items each | general-ability check | MIT |
| IFEval (google/IFEval) | 541 prompts | general-ability check | Apache-2.0 |
| lm-evaluation-harness | IFEval checker | scoring IFEval | MIT |
| BFCL v3 simple (gorilla-llm) | 400 items | general-ability check, function calls | Apache-2.0 |

## Platforms used

- **Hugging Face.** Jobs: step 1 was trained and scored on H200 nodes here, apart from the Colab runs listed below. Step 1's SFT run took about 6 minutes on one H200. Each evaluation job used one H200 for 30 to 90 minutes. Jobs that finished add up to about 15 H200-hours. The two full GRPO runs used four H200s each (two vLLM rollout servers and a two-GPU trainer) and ran 2 h 52 min and 1 h 10 min before we stopped them, about 16 H200-hours. Short pilots on three H200s (one rollout server) added about 6 more, so GRPO came to roughly 22 H200-hours. Those jobs were cancelled, and the Jobs API records no end time for cancelled jobs, so these runtimes are read from the first and last log lines on each job page. The three retrains and the checks after the main result took five more jobs and about 70 H200-minutes. The four checks in the last results section took eleven more single-H200 jobs, including one that was cancelled and four short training-command tests. Step 2's real-contract test took three more single-H200 jobs, one per decoding seed, 35 to 44 minutes each and 1.95 H200-hours together. Hub and Buckets: both adapters, both training sets, checkpoints, rollouts and eval rows.
- **White Circle.** The `hollow_tests` checklist (`whitecircle/policies.json`, four policies) scored GRPO rollouts as 30% of the reward. Across all 527 passing GRPO episodes, 449 scored clean (0.30), 51 were flagged on one policy (0.225), 2 on two policies (0.15), and 25 recorded 0.0 (which also includes rate-limit or API errors). After regrade and the 80% kill-rate filter, 71 passing episodes were excluded solely by this checklist. Step 2's 25 clean-against-hollow preference pairs use only explicitly flagged non-zero scores (`0 < score < 0.29` vs `>= 0.29`), excluding zero-status rows. No matched removal-only ablation was run to isolate the checklist's causal contribution.
- **Nebius.** AI Cloud trained the released step-2 weights: one H200 VM running Halo's official images (`hopper-1.3.0` for training, `vllm-0.32.0-1.3.0` for serving) trained both step-2 candidates (E1 in 17 minutes, the step-1 merge in 3, and the submitted E2 adapter in 5) and ran the Gate 1 screen (about 77 minutes for four models on 191 contracts plus the 100-item general checks); total VM wall time was 2 hours 6 minutes before a watchdog deleted it and its disk. Two earlier spot GRPO pilots (8x H100 OOM, H200 preempted twice) produced no submitted weights. Token Factory ran Qwen3-30B-A3B as a second teacher and a small DeepSeek V4 Pro baseline on the real-bug targets.
- **OpenRouter.** Qwen3-Coder teacher rollouts (4 samples on 200 training contracts), reference suites from Claude Sonnet 5.5 and DeepSeek V4 Pro for mutant calibration on the earlier curated pool, and the base-model probe that found the thinking-budget problem.
- **Nous Inference API.** Served the post-hoc DeepSeek V4 Pro frontier benchmark across all 194 Gate 2A and 84 Stage F episodes (`inference-api.nousresearch.com/v1`). OpenRouter was configured as a backup fallback for the resumed 65 Gate 2A episodes and never fired.
- **Lovable.** Built and published the public, no-login interactive companion workbench ([invariantgym-lab.lovable.app](https://invariantgym-lab.lovable.app), 37.4 credits used on Lovable Pro) so judges and Solidity engineers can inspect the results directly instead of reading static tables alone. It pairs a real-contract Gambit mutant diff card (`ERC165Checker.10`, `Ownable`, `draft/ERC7739Utils`), a searchable 278-contract Stage E + Stage F matrix explorer with live win/loss filtering and per-contract detail drawers, a side-by-side verbatim Solidity suite and 3-turn Foundry repair comparator across 8 worked examples, and an interactive prompt-token overhead calculator, hydrated from the verified public dataset bundle (`itsolaph/invariantgym` `demo/lovable_data.json`), synced to public source repository [itsolaph/invariantgym-lab](https://github.com/itsolaph/invariantgym-lab) with a 1080p showcase clip at [demo.mp4](https://huggingface.co/spaces/olaphlol/invariantgym-writeup/resolve/main/demo.mp4).
- **Google Colab.** A one-GPU smoke test of the environment with a 4B model before spending on H200s, plus the 3-hour Stage D1 fixed-grader follow-up (1,719 episodes on one RTX PRO 6000 with pip `vllm 0.32.0` and Halo's template/parser) and the 32k thinking test (D2). Step 2's later gates ran the same way: Gate 2A held one RTX PRO 6000 for about 7.4 hours, and Gate 2B (general check, the control rescoring, three retrains and their evals) about 7.5 hours in its final session, after three earlier sessions that failed in setup, training or serving. By the balance the runner logged at each start, that was about 90 compute units for Gate 2A and about 111 for Gate 2B including the failed sessions. Before that, about 32 units went on step-2 training attempts whose setup failed, which is why training moved to Nebius. The real-contract test was meant to run here too, but its runner never got a GPU: 604 requests refused over about seven and a half hours, so it moved to HF Jobs.
