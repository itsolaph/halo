# Stage E rows and scorers (SMPO on top of ck12)

Pre-registration and results: `../PREREG_stageE.md`. Every number in it can be rebuilt offline from the rows in this folder:

```
python3 score_stageE.py   # Gate 1  -> gate1_result.json
python3 score_gate2a.py   # Gate 2A -> gate2a_result.json
python3 score_gate2b.py   # Gate 2B -> gate2b_result.json
```

Each scorer rewrites its result file, which comes out byte-identical to the copy checked in here. The only changes from the scripts that ran are the default paths, which now point at this folder.

| Folder | What | Scored by |
|---|---|---|
| `gate1/task_<arm>/extra.jsonl` | 191 selection contracts (Stage D targets), seed 0; arms `ck12`, `e1_ep1`, `e1_ep2`, `e2_ep1` | `score_stageE.py` |
| `gate1/gen_<arm>/` | 100-item IFEval and 100-item GSM8K, thinking off | `score_stageE.py` |
| `gate2a/fresh3_<arm>_s<seed>/extra.jsonl` | 194 new held-out-family contracts (generator seeds 9200:9250), decoding seeds 0/1/2; arms `base`, `prompted`, `ck12`, `e2_ep1` | `score_gate2a.py` |
| `gate2b/gen/gen_<arm>/` | Thinking-off general check: full IFEval (541), GSM8K 500, MMLU 500, BFCL 400; arms `base`, `ck12`, `e2_ep1` | `score_gate2b.py` |
| `gate2b/gen/mmlu_full_e2_ep1/` | Full MMLU (14,042), `e2_ep1`, thinking off | `score_gate2b.py` |
| `gate2b/gen/think32k_<arm>/` | Thinking on, 32k-token budget: 100 IFEval and 100 GSM8K items; arms `base`, `e2_ep1` | `score_gate2b.py` |
| `gate2b/retrain/retrain_<arm>/extra.jsonl` | The Gate 2A contracts, seed 0: the submitted `e2_ep1` (control) and three retrains from scratch with training seeds 101/202/303 | `score_gate2b.py` |

`build_pref_data.py` built the SMPO preference pairs (published as the `olaphlol/invariantgym-smpo-pref` dataset). It is included for provenance: its inputs, the Round-2 `ck12` rollouts and the Round-1 episodes, are training-split data that this folder does not ship.

`adapters_sha256.txt` lists the SHA-256 of every adapter scored here. The Gate 2A target list hash is in `../stageE_targets_gate2_sha256.txt`.

Gate 2A and Gate 2B ran on Colab G4 (RTX PRO 6000 Blackwell, 96 GB). Serving used pip-installed vLLM 0.32.0 with Halo's vLLM patches and chat template, not the `vllm-0.32.0-1.3.0` image. The three Gate 2B retrains trained in a pip environment on the same machine, with the same torch, transformers and TRL versions as the `hopper-1.3.0` image (2.11.0+cu130, 5.24.1, 1.14.2). Gate 1 and the training run that produced the submitted `e2_ep1` used the stock Halo images on one H200.
