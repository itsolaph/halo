# Teaching Gemma 4 to write Foundry tests that catch bugs

Track: ft-gemma. Base model: `google/gemma-4-26B-A4B-it`. Trained with [Halo](https://github.com/whitecircle/halo) for the White Circle Halo competition.

Team lead: @itsolaph

## For the judges, on one screen

| | |
|---|---|
| What this is | An environment (InvariantGym: write a Foundry suite, get scored by mutation testing), a self-distillation recipe built on it, and the LoRA that recipe produced |
| Headline, pre-registered | 34.9% to 44.8% of bugs caught on 380 contracts generated after the adapter was frozen, from four families it never trained on. +9.9 points, 95% CI +4.1 to +15.7 |
| Does it replicate | Three retrains from scratch: +7.2, +11.2, +12.7, every interval above zero. Live rerun on 191 new contracts x 3 seeds with the fixed grader: +8.7 over base (CI +3.7 to +13.6) |
| General ability | Within 1.4 points of base on IFEval, GSM8K, MMLU and BFCL; full MMLU 82.30 vs 82.24 |
| Serve it with | Thinking off (`chat_template_kwargs: {enable_thinking: false}`). It was trained and scored that way. With thinking on it fails to stop reasoning on about a third of IFEval and GSM8K prompts (base: a fifth), even with a 32k budget, and scores 10 to 14 points lower there. When it does finish, it is as accurate as base (see [General ability, more of it](#general-ability-more-of-it)) |
| What a prompt does | A 1,757-token system prompt gets the base model to 42.0% on both the 380 fresh contracts and the 191 x 3 fixed-grader set. The adapter's lead (+2.9 and +3.7) is not significant on either. The adapter gets there without the prompt, skipping about 4,700 input tokens per episode (2.7 calls on average) |
| What it does not do | No measurable gain on 57 real OpenZeppelin and solmate files: everyone fails to compile about two times in three |

The commands in `submission.yaml`, and what they should give you:

| command | expect |
|---|---|
| `bash scripts/eval.sh --model base --seed 0` | about 31 to 38% (seed noise) on the unseen-families selection set |
| `bash scripts/eval.sh --model tuned --seed 0` | about 55%. Higher than 44.8 because this set picked the checkpoint; the 44.8 is on fresh contracts |
| `bash scripts/eval.sh --model tuned --fresh 9000:9025` | new contracts from the held-out families, drawn on your machine |
| `bash competition/invariantgym/scripts/train.sh` | about 6 minutes on one H200, three epoch checkpoints; the submitted one is step 12 |
| `python3 competition/writeup/numbers.py` | rebuilds every number in this writeup from the stored eval rows, offline |

## Summary

I built InvariantGym, an environment where a model reads a Solidity contract and writes a Foundry test suite for it. The suite is scored by mutation testing: it has to pass on the real contract, and then it is run against 24 buggy copies of that contract. The score is the share of buggy copies it catches.

The submitted adapter is a rank-64 LoRA trained for one epoch on 262 rows. 236 of them are test suites Gemma wrote itself during two earlier Halo GRPO runs, each kept only if the grader confirmed it caught at least 80% of the bugs. The other 26 are short general chat rows.

On 380 contracts from four contract families the model never trained on, generated after the adapter was frozen:

| | base | adapter |
|---|---|---|
| bugs caught (mean kill rate) | 34.9% | 44.8% |
| episodes ending with a suite that passes | 40.5% | 50.8% |
| episodes ending with a file that compiles | 73.4% | 80.5% |

The difference in kill rate is +9.9 points (95% CI +4.1 to +15.7, paired by contract, p = 0.0008).

After that result was in, I checked whether it survives a retrain. Training the same recipe from scratch three more times gave +7.2, +11.2 and +12.7 on the same 380 contracts, every interval above zero. On a general check of 1,941 items (IFEval, GSM8K, MMLU and BFCL function calls) the adapter stays within 1.4 points of the base model on each benchmark.

Then I asked a panel of other models what would sink this, and ran the four checks they named, written down before running (`selfdistill/PREREG_stageC.md`). Two came back against me. A careful prompt on the untouched base model gets 42.0% on the same 380 contracts, so most of the gain is something a prompt can also buy: the adapter's lead over that prompt is +2.9 points and not significant. And on 57 real OpenZeppelin and solmate files, every model compiles only about a third of the time and none separates from the others. Full MMLU (14,042 items) shows no cost at all, and the submission's train and eval commands now run start to finish on the public Halo images. A pre-registered follow-up on 191 more fresh contracts x 3 seeds with the fixed grader (`selfdistill/PREREG_stageD.md`) tells the same story: +8.7 over base (CI +3.7 to +13.6) and +3.7 over the prompted base (CI -1.9 to +9.2). All of it is in [Four checks I did not get to choose](#four-checks-i-did-not-get-to-choose) and [Fixed-grader follow-up](#fixed-grader-follow-up).

So what I am really submitting is the environment and the recipe: a grader you cannot fool with empty tests, contracts you can regenerate without end, and a self-distillation loop that reliably adds about ten points over the plain base model. Whether it adds anything over a good prompt is, on this evidence, an open question.

Three other things I tried did not work, and they are in here too: distilling from a stronger teacher model, GRPO on its own, and a second round of self-distillation with three times the data.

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

## Method

### What I trained on

The two GRPO runs described below saved every rollout. I went back through them and kept the episodes where the policy being trained, sampling at temperature 1.0, happened to write a good suite. That policy is the base model plus a GRPO LoRA that was between 1 and 26 small update steps old, so the rows are close to what the base model writes, and not strictly its untouched output:

- 527 episodes ended with a passing suite.
- 71 were dropped because the White Circle checklist flagged them as hollow (see below).
- 77 were dropped for killing less than 80% of their mutants.
- 4 did not pass when I regraded them locally, and 1 was a duplicate.

That left 374 verified test files across 75 contracts. I capped each contract at three direct rows and one repair row. A direct row is the contract followed by a passing file. A repair row keeps the whole episode: a failed attempt, the grader's feedback, then the fixed file. Only 54 of the 193 direct rows hold a file Gemma wrote on its first turn. The other 139 hold a file it reached on its second or third turn, with the failed attempts cut out, so the row teaches the passing file as a first answer. I dropped 22 files that were too long for an 18,000 character row and mixed in 26 short general-purpose chat rows so the adapter would not forget how to answer anything else. The result is 262 training rows from 68 contracts and 11 validation rows from 3 others. No row comes from a held-out family. The mean kill rate of the kept suites is 97.6%.

So the model is distilled from its own best outputs, with the grader choosing which outputs count. No test suite in the training set was written by another model. The 26 general rows are the exception: short prompts and answers (lists, JSON, SQL, two-sentence explanations) that Gemma did not write. A Gemini model (`gemini-4-hydrogen-medium`, running inside the Antigravity coding agent) wrote them in one pass while setting up the SFT pipeline. Nobody edited them by hand.

### Training

A plain Halo SFT run (`scripts/training/sft.py`) on one H200, about six minutes:

- LoRA rank 64, alpha 128, on `q_proj`, `k_proj`, `v_proj`, `o_proj`
- learning rate 2e-5, cosine schedule, 5 warmup steps
- batch 1 with 8 accumulation steps, max length 8192, loss on the last assistant turn only
- three epochs configured, one checkpoint per epoch; the one-epoch checkpoint (step 12) is the submission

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

## Results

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

The eval commands land within seed noise. The training command failed three ways in turn: the vLLM image has `python3` but no `python`; Halo's config parser will not take `--dataset` on the command line; and the fork's `sft.py`, run by path in the training image, imported the older copy of Halo installed in that image. All three were mine to find before a judge did. `finetune.command` is now `bash competition/invariantgym/scripts/train.sh`, which downloads the dataset, writes its path into a copy of the config and pins the fork's Halo. In `halo:hopper-1.3.0` it finished in 6 minutes and wrote all three epoch checkpoints. Its step-12 adapter does not match the submitted one byte for byte, which the retrains above already showed is normal for this setup.

## Fixed-grader follow-up

Two questions stayed open after the four checks: whether the +9.9 gain and the prompt comparison hold up live on the fixed grader (`dynamic_test_linking = false`), and whether three decoding seeds per contract would separate the adapter from the prompted base. I wrote the plan down before generating the contracts (`selfdistill/PREREG_stageD.md`): draw new contracts from the four held-out families (seeds 9100-9149), hash and commit the target list before any model sees it (191 contracts kept, list sha256 `044af42c...`), and run base, base + prompt and the adapter for three seeds each (1,719 episodes total). These numbers are not pooled into the 44.8% headline.

Platform note: this follow-up ran on a Google Colab RTX PRO 6000 (96 GB) with pip `vllm 0.32.0` plus Halo's Gemma 4 chat template and reasoning parser, not the Halo Docker image, in one uninterrupted 3-hour run. vLLM is not bit-for-bit identical across GPUs, so treat this as a second sample rather than a replay.

| arm | seed 0 | seed 1 | seed 2 | mean kill rate | first file passes | mean turns |
|---|---|---|---|---|---|---|
| base | 38.3% | 34.9% | 37.8% | 37.0% | 11.3% | 2.74 |
| base + prompt | 34.4% | 45.5% | 45.9% | 42.0% | 18.5% | 2.71 |
| adapter | 45.0% | 46.1% | 45.9% | 45.7% | 16.1% | 2.61 |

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

## What did not work

**Distilling from a stronger teacher.** My first idea was the standard one: have a better code model solve the training contracts and fine-tune Gemma on its answers. I collected passing suites from Qwen3-Coder and Qwen3-30B-A3B (281 rows) and trained three epochs. The result scored 15.2% against the base model's 35.4%, a loss of 20 points. The teacher's suites were fine. Gemma imitating another model's style of Solidity was not.

**GRPO on its own.** A GRPO run from the base model, checkpoint at step 10, scored 41.1% on the selection set (+5.8, CI -1.4 to +12.8). On fresh contracts it scored 35.0% against the base model's 35.4%. The gain did not replicate. The run was short (tens of steps at a learning rate of 4e-6), so this says little about GRPO in general, but I cannot claim it helped here. Its rollouts turned out to be the useful product.

**A second round with more data.** If 262 rows of the model's own good outputs gave ten points, more should give more. I had the round-1 adapter play 367 training contracts three times each, kept 614 passing episodes, and rebuilt the set: 834 training rows from 290 contracts instead of 262 from 68. The rule was written down first (`selfdistill/round2/PREREG_round2.md`): the new adapter replaces the old one only if it beats it by 2 points on all 380 fresh contracts.

It lost by 3.3 points (CI -9.2 to +2.4). It still beat the base model by 6.5, so the method is not fragile, but tripling the data bought nothing. It helped fixed-point math (50.8% to 61.3%) and hurt the interval map and vote tally by about ten points each. I do not have a tested explanation for that split, so I am not offering one. The round-1 adapter stays.

## Where it still fails

Half of the adapter's episodes still end without a passing suite. I regraded the final file of all 187 failed episodes and sorted them by the first error.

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
- 4 suites pass normally and fail on the unmutated copy: 2 from the base model, 2 from the adapter, 0 from the round-2 adapter.
- No suite goes the other way.

Counting only kills made by tests that also pass on the unmutated copy, the comparison becomes +9.84 points (CI +4.10 to +15.58) instead of +9.86. The bug is real and it does not change the result.

The training data was selected by kill rate, so a suite like this could have been kept as a good example. I ran the same check on the training rows (`writeup/layout_check_train.py`). All 199 distinct suites in the round-1 set, the one behind the submitted adapter, pass in both layouts. So do the 267 round-2 suites I could check; the other 236 belong to contracts that were generated inside the rollout job and not saved, so those are unchecked.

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

- One decoding seed per fresh contract. The interval comes from 380 contracts, not from repeated runs of the same contract. vLLM with a LoRA adapter does not reproduce sampled outputs across runs even with a fixed seed, so a rerun will give a slightly different number. Training is not bit-reproducible either: the same seed gave +9.9 once and +7.2 the second time.
- The training and fresh contracts are generated: small, single-file, from 14 templates. On 57 real library files no model separates from the others, and all of them compile only about a third of the time.
- Half of episodes still fail. The adapter raises the floor and leaves most of the hard cases where they were.
- One fresh-2 contract has the same source as a contract in the selection set (different mutant sample). It was never trained on. Without it the round-2 comparison is -3.35 instead of -3.34.
- The generator drops 5 to 25% of draws, depending on family, when its own reference suite fails on the contract. Fixed-point math has 80 fresh contracts instead of 100 for that reason.
- A careful prompt on the base model gets within 2.9 points of the adapter on the 380 fresh contracts and within 3.7 points on the 191 x 3 fixed-grader follow-up; neither interval clears zero.
- With thinking on, the adapter fails to finish reasoning on about a third of IFEval and GSM8K prompts, against a fifth for base, and scores 10 to 14 points lower there. A 32k budget does not fix it (D2). All headline numbers are thinking off, and that is how it should be served.
- The general check is greedy and one pass per item.

## How to reproduce

Everything runs on the public Halo images on one GPU. The eval needs no API key.

Score a model (one H200, about 25 minutes per model per seed):

```bash
cd competition/invariantgym
bash scripts/eval.sh --model base  --seed 0 --out results/base_s0
bash scripts/eval.sh --model tuned --seed 0 --out results/tuned_s0
bash scripts/eval.sh --model tuned --seed 0 --fresh 9000:9025 --out results/tuned_fresh   # new contracts from the held-out families
```

`eval.sh` downloads pinned binaries with checked sha256 (forge 1.8.5, solc 0.8.28, Gambit 1.0.6), serves the model with vLLM, and writes `summary.json`. Settings: temperature 0.6, 16,384 max tokens, up to 3 turns, 24 mutants, thinking off.

Rebuild the training set from saved rollouts, then train:

```bash
python -m invariantgym.make_selfdistill extract   # GRPO rollouts -> episodes
python -m invariantgym.make_selfdistill regrade   # re-run the grader on every passing episode
python -m invariantgym.make_selfdistill build --hf   # filters, caps, train/val split
```

Or retrain the submitted recipe straight from the published dataset, from the Halo repo root, as `finetune.command` does:

```bash
bash competition/invariantgym/scripts/train.sh
```

Recompute every number in this writeup from the stored eval rows, on a CPU, offline:

```bash
python3 writeup/numbers.py         # tables, intervals, permutation tests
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
python3 selfdistill/grader_audit.py      # reruns the grader audit (needs forge on PATH)
```

The general check against any served model (vLLM on port 8000, adapter loaded as `tuned`):

```bash
cd competition/invariantgym
python -m invariantgym.general_check --model tuned --out results/general_tuned
```

The retrains are the same SFT command with `seed` and `data_seed` set in the config; `hf_launch_selfdistill.py --seed` and `hf_eval_stageA.py` are the HF Jobs launchers I used.

Artifacts:

- Adapter: [olaphlol/invariantgym-gemma4-26b-selfdistill](https://huggingface.co/olaphlol/invariantgym-gemma4-26b-selfdistill)
- Training set: [olaphlol/invariantgym-selfdistill-sft](https://huggingface.co/datasets/olaphlol/invariantgym-selfdistill-sft)
- Code: [itsolaph/halo, branch `work`, folder `competition/`](https://github.com/itsolaph/halo/tree/work/competition)

## Third-party materials

| what | version | used for | license |
|---|---|---|---|
| google/gemma-4-26B-A4B-it | Hub release | base model, and author of every test suite in the training set | Apache-2.0 |
| Halo | competition branch, base commit `12fac07`, images `hopper-1.3.0` and `vllm-0.32.0-1.3.0` | SFT, GRPO, serving | Halo License |
| Foundry (forge) | 1.8.5 | compiling and running suites | MIT / Apache-2.0 |
| solc | 0.8.28 | compiler | GPL-3.0 |
| Gambit (Certora) | 1.0.6 | mutant generation | Apache-2.0 |
| forge-std | vendored in `template/lib` | test library | MIT / Apache-2.0 |
| OpenZeppelin Contracts | 5.4.0 (`c64a1edb`) | nine libraries as training targets | MIT |
| Qwen3-Coder, Qwen3-30B-A3B-Instruct-2507 | via API | teacher suites for the SFT run that failed; not in the submitted adapter's data | Apache-2.0 |
| Claude Sonnet 5.5, DeepSeek V4 Pro | via API | reference suites that decide which mutants count as killable; never trained on | n/a |
| GSM8K, MMLU | 500 test items each | general-ability check | MIT |
| IFEval (google/IFEval) | 541 prompts | general-ability check | Apache-2.0 |
| lm-evaluation-harness | IFEval checker | scoring IFEval | MIT |
| BFCL v3 simple (gorilla-llm) | 400 items | general-ability check, function calls | Apache-2.0 |

## Platforms used

- **Hugging Face.** Jobs: all training and every evaluation ran on H200 nodes. The SFT run behind the submitted adapter took about 6 minutes on one H200. Each evaluation job used one H200 for 30 to 90 minutes. Jobs that finished add up to about 15 H200-hours. The two full GRPO runs used four H200s each (two vLLM rollout servers and a two-GPU trainer) and ran 2 h 52 min and 1 h 10 min before we stopped them, about 16 H200-hours. Short pilots on three H200s (one rollout server) added about 6 more, so GRPO came to roughly 22 H200-hours. Those jobs were cancelled, and the Jobs API records no end time for cancelled jobs, so these runtimes are read from the first and last log lines on each job page. The three retrains and the checks after the main result took five more jobs and about 70 H200-minutes. The four checks in the last results section took eleven more single-H200 jobs, including one that was cancelled and four short training-command tests. Hub and Buckets: adapters, datasets, checkpoints, rollouts and eval rows.
- **White Circle.** The `hollow_tests` checklist (four policies) scored every GRPO rollout as 30% of the reward. The same scores filtered the self-distillation set: 71 of 527 passing episodes were dropped as hollow.
- **OpenRouter.** Qwen3-Coder teacher rollouts (4 samples on 200 training contracts), reference suites from Claude Sonnet 5.5 and DeepSeek V4 Pro for mutant calibration, and the base-model probe that found the thinking-budget problem.
- **Nebius.** Token Factory: Qwen3-30B-A3B as a second teacher, and a small DeepSeek V4 Pro baseline on the real-bug targets. AI Cloud: two attempts to run GRPO on spot nodes (8x H100, then H200). The first ran out of memory before its first checkpoint and the second was preempted twice, so nothing from Nebius GPUs is in the result.
- **Google Colab.** A one-GPU smoke test of the environment with a 4B model before spending on H200s, plus the 3-hour Stage D1 fixed-grader follow-up (1,719 episodes on one RTX PRO 6000 with pip `vllm 0.32.0` and Halo's template/parser).
