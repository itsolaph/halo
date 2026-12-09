# Audits (post-hoc)

Four checks run after all the results were in, on the stored eval rows only. None of them was pre-registered, no
model was called, and nothing here changes the submitted adapter or a pre-registered number. The writeup's
"Audits" section reports them, and `writeup/numbers.py` prints every number in its "audits" block.

| script | output | what it does |
|---|---|---|
| `regrade_kills.py` | `regrade_<stage>.jsonl`, `mutants_<stage>.json` | the rows store how many mutants each suite killed, not which; this regrades every passing final suite with the same grader, mutant sample and fuzz seed, asserts the count matches the row, and writes the killed ids and each graded mutant's Gambit operator |
| `retrain_margin.py` | `retrain_margin.json` | Gate 2A: step 2 against the prompted base averaged over the submitted adapter and its three retrains, hierarchical bootstrap over adapters and contracts; also the seed-0-only version |
| `gaming_table.py` | `gaming_table.json` | Gate 2A: size of the passing suites, pass and kill rates, kill rate by suite size and by Gambit operator, and a pattern scan of every final suite (Gate 2A and Stage F) |
| `funnel.py` | `funnel.json` | compiles, passes on the original, kills at least one, kill rate, per arm, for Gate 2A, Stage F's 75 third-party contracts and all 84 |
| `equivalence_sample.py` | `equivalence_sample.json` | Stage F: draws 40 of the never-killed mutants (seed 20261209) and dumps their diffs for the hand check |
| (by hand) | `equivalence_labels.json` | one verdict per drawn mutant (killable, hard, equivalent), with the reason |
| `stageF_audit.py` | `stageF_audit.json` | Stage F: denominators, why 44 contracts have no kill, harness errors, the hand-check counts, and kill rates on the mutants some arm killed |
| `probe_history.t.sol` | `probe_history.txt` | a forge test of what the grader's EVM does with old block hashes, which the hand verdicts on the block-hash mutants depend on |

`common.py` holds the loaders and the statistics. Paired comparisons use the same bootstrap and permutation test as
the stage scorers, so the published intervals come out identical.

Rerun from `competition/`, offline:

```
python3 selfdistill/audit/retrain_margin.py
python3 selfdistill/audit/funnel.py
python3 selfdistill/audit/gaming_table.py
python3 selfdistill/audit/stageF_audit.py
python3 writeup/numbers.py
```

`regrade_kills.py` and `equivalence_sample.py` need the full target files (with mutant sources), which are not in
this repo. Their docstrings say where the files come from; each file is checked against the stored hash list before
use. Their outputs are committed, so the scripts above do not need the targets.

The "killable subset" in `stageF_audit.json` is picked from the same runs it scores, so it leans toward whichever
arm kills the most mutants, and its p-values don't mean what they normally would.
