# Stage F rows and scorer (step 2 on 84 real contracts)

Pre-registration, deviation note and the target list hash: `../PREREG_stageF.md`, `../stageF_targets_sha256.txt`.
The result rebuilds offline from this folder:

```
python3 score_stageF.py   # -> stageF_result.json, byte-identical to the copy checked in here
```

`score_stageF.py` is the scorer exactly as pre-registered; its default paths already point at this folder.

| Path | What |
|---|---|
| `out/stageF_transfer/transfer_<arm>_s<seed>/extra.jsonl` | one row per contract (84), arms `base`, `prompted`, `ck12`, `e2_ep1`, decoding seeds 0/1/2 |
| `out/stageF_transfer/transfer_<arm>_s<seed>/summary.json` | the eval client's own summary of that folder |
| `out/stageF_transfer/{started,finished,env}_s<seed>.txt` | run stamps and the in-job record (asset and adapter SHA-256, GPU, vLLM version) |
| `targets_all/<target_id>.json` | the 84 targets trimmed to the fields the scorer reads (`target_id`, `family`, `source`); the full files, with mutants, are hashed in `../stageF_targets_sha256.txt` |
| `hf_jobs.json` | the three Hugging Face Jobs (one H200 each, one per decoding seed): ids, image, timings |

Hardware: three single-H200 Hugging Face Jobs on the public Halo image `vllm-0.32.0-1.3.0`, one per decoding seed,
each serving all four arms of its seed from one server (`hf_eval_stageF.py` at the top of `competition/`).
The pre-registration named a Colab RTX PRO 6000; Colab gave no GPU for over seven hours, and the move is recorded
in Deviation 1 of the pre-registration, written before any Stage F output existed.

`first_pass` in `stageF_result.json` counts episodes whose first file reached the grader's `pass` stage, which is
where a compiled file fails on the original contract. It is not the first-file pass rate. That rate is the share
of rows with `first_turn_stage == "graded"` and is computed from these rows in `writeup/numbers.py`.
