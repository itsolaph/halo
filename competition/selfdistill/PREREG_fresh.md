# Fresh-item confirmation, written before the run (4 Dec 2026)

Why: self-distill checkpoint-12 (1 epoch) was picked among three checkpoints on the same 111 unseen-family
targets it is reported on. That choice can flatter the number, so it is tested once on targets nobody has scored.

Fixed before any model output on these targets exists:

- Model under test: `checkpoints/sft-selfdistill/checkpoint-12`. No other checkpoint is run.
- Comparators, scored in the same job on the same targets: base `google/gemma-4-26B-A4B-it` and the GRPO adapter
  `olaphlol/invariantgym-gemma4-26b-grpo`.
- Targets: `python -m invariantgym.generate --families escrow_fsm,tally_vote,interval_map,fixed_point`
  with seeds 9000:9025 (chunk a, decoding seed 0) and 9025:9050 (chunk b, decoding seed 1). Every earlier target
  uses a seed of 117 or lower. All targets the generator keeps are scored; none are dropped afterwards.
- Code and settings: InvariantGym d61955a, thinking off, temperature 0.6, 3 turns, 24 mutants, as in the earlier evals.
- Primary number: mean kill rate, checkpoint-12 minus base, paired per target, bootstrap over targets (95% CI).
- Secondary: checkpoint-12 minus GRPO adapter, valid-suite rate, per-family means.
- The result is reported whichever way it falls. One run, no reruns to improve it.

Recorded after generation, before the job was launched: 190 targets kept (escrow_fsm 50, tally_vote 50, interval_map 50,
fixed_point 40). The generator skipped 10 fixed_point seeds because its own reference suite failed on the original
contract. No kept target has the same source as any earlier target.
