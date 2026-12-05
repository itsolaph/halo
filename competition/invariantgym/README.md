# InvariantGym

An RL environment where a model writes Foundry invariant (stateful fuzz) test suites for a Solidity
contract and is rewarded for how many mutants of that contract its suite kills.

The task is about specification, not exploits. Targets are data structures and small stateful
components: OpenZeppelin libraries (heap, checkpoints, enumerable map/set, circular buffer, ...) and
hand-written fixtures (sorted set, Fenwick tree, union-find, token bucket, calendar math, ...). A good
suite states what the contract is supposed to do and checks it after every random call sequence.

## Reward

For each episode the grader:

1. drops the model's test file into a fixed Foundry project (`template/`) with a fixed fuzz seed,
2. rejects suites that read the build instead of behaviour (`codehash`, `extcodesize`, `gasleft`,
   `ffi`, `vm.getCode`, `vm.store`, ...),
3. requires the suite to compile and pass on the original contract,
4. runs it against a fixed sample of 24 precompiled Gambit mutants and scores the fraction killed.

Only mutants that at least one strong reference suite kills count (`killable`, from
`invariantgym.calibrate`), so equivalent mutants do not cap the score. Compile errors and failures on
the original come back as feedback and the model gets up to two repair turns, each with a small cost.

`objective = kill_rate if passes_original else 0`, plus small compile / pass / repair shaping terms
(`invariantgym/protocol.py`). In the full recipe the score is multiplied by a White Circle checklist
(`whitecircle/policies.json`) that flags hollow suites: assertions that cannot fail, swallowed
reverts, testing a stand-in contract, detecting the build.

## Layout

| path | what |
|---|---|
| `invariantgym/` | grader, protocol, target builder, calibration, Halo environment, OpenAI-compatible eval |
| `corpus/` | target sources and `manifest.json` (split, license, origin per target) |
| `targets/{train,heldout,dev}/` | built targets: flattened source, mutants, killable set, calibration |
| `template/` | the Foundry project suites are graded in |
| `data/halo/` | Halo dataset (136 train prompts, 7 held-out), plus `hf/` DatasetDict |
| `configs/` | Halo GRPO recipes (8-GPU Gemma 4 26B-A4B LoRA, one-GPU smoke configs) |
| `halo-patch/` | patch registering the environment in Halo, against `BASE_COMMIT` |
| `whitecircle/` | White Circle policy checklist |

17 train targets, 7 held-out targets (all held-out targets are fixtures never seen in training).

## Setup

Requires Python 3.12 and [Foundry](https://getfoundry.sh) (`forge` on PATH).

```bash
pip install -e .
forge build --root template
python tests/test_metrics_survive_drop.py
python tests/test_layout_parity.py   # the pass stage (src/) and the kill stage (mut/) must run a test the same way
python scripts/time_grader.py data/base_gemma26b.jsonl --parallel 4   # regrade recorded suites
```

`tests/smoke_counter.py` and `tests/smoke_halo_env.py` need Halo installed (see below).

The first `forge build` downloads solc 0.8.28; grading itself runs offline.

## Evaluate a model

```bash
export OPENROUTER_API_KEY=...
python -m invariantgym.eval_openai --targets targets/heldout --model google/gemma-4-26b-a4b-it \
  --samples 2 --out data/eval.jsonl
# any OpenAI-compatible server: --base-url http://localhost:8000/v1 --key-env MY_KEY
```

## Train with Halo

```bash
git clone https://github.com/whitecircle/halo && cd halo
git checkout $(cat ../invariantgym/halo-patch/BASE_COMMIT)
git apply ../invariantgym/halo-patch/0001-register-invariant-gym.patch
uv pip install -e ../invariantgym
export INVARIANTGYM_TARGETS=$PWD/../invariantgym/targets
```

Then serve the rollout model with Halo's vLLM image and launch
`configs/gemma4-26b-a4b-invariantgym-lora.yaml` (4 trainer GPUs + 2 vLLM servers on GPUs 4-7; see
the header of the config).

## Rebuilding targets

```bash
scripts/fetch_vendor.sh
python -m invariantgym.build_targets --manifest corpus/manifest.json --corpus corpus --out targets
python -m invariantgym.calibrate --targets targets --runs "data/ref*.jsonl"
python -m invariantgym.make_dataset --targets targets --out data/halo --repeat 8
```

Rebuilding a target drops its `killable` set; rerun the reference suites for it
(`scripts/recal_one.sh`) before calibrating. Gambit is only needed here, not at train time.

## License

Apache-2.0 (see `LICENSE`). Third-party material and its licenses are listed in `NOTICE`.
