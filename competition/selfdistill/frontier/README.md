# Frontier API models in the InvariantGym harness (Gate 2A and Stage F)

Frontier models answer the same episodes as our arms: the same targets, the same agent loop and the same grader, so
their kill rates sit on the same scale as the Stage E Gate 2A and Stage F numbers. Claude was not run (routing rule).

## What is the same as the arms' runs

`run_frontier.py` calls `invariantgym.halo_eval.episode` unchanged (the bundle used for Gate 2A and Stage F; its
protocol, grader, template and prompts are identical to `../../invariantgym`):

- the base arm's system prompt (no `--system-extra`), up to 3 turns, compiler and test feedback from
  `protocol.repair_prompt`, and the episode ends when a file passes on the original contract;
- the grader `invariantgym.grader.grade` with `template/foundry.toml` (`dynamic_test_linking = false`, 30M gas cap,
  build 240 s and test 120 s timeouts, fuzz seed 0x1) on the 24 sampled mutants of each target;
- temperature 0.6, `max_tokens` 16384 per turn, request seed 1000 + 17 x seed + turn, and the same request body
  (`chat_template_kwargs` included, which hosted APIs ignore);
- the targets: the 194 Gate 2A contracts (generator seeds 9200:9250, `../stageE_targets_gate2_sha256.txt`) and the
  84 Stage F targets (`../stageF_targets_sha256.txt`), both hash-checked before the runs.

Grading ran on our own CPU host (forge 1.8.5, solc 0.8.28, at most 3 forge runs at once in the main runs). Before
the runs, 24 stored arm rows (seed 0 of e2_ep1, base and prompted; 12 Gate 2A, 12 Stage F) were graded again on that
host: 24 of 24 gave the same stage and kill count (`grader_parity.py`, `parity_E.json`, `parity_F.json`). Across the
main runs no grade timed out (`grades.jsonl`).

## What differs

- The client calls a hosted OpenAI-compatible API (the Nous inference API, `https://inference-api.nousresearch.com/v1`)
  instead of a local vLLM server, and logs every call's tokens, finish reason and the gateway's reported cost
  (`usage.jsonl`).
- Fallback endpoint. For the last 65 Gate 2A episodes the runner also had OpenRouter (`https://openrouter.ai/api/v1`,
  same slug, same request body) as a fallback, to be used only after 3 balance errors in a row from Nous. It never
  fired: all 194 Gate 2A and 84 Stage F episodes ran on Nous. The 65 resumed episodes and their calls record the
  endpoint in an `api` field (`"nous"` on every one); rows written before that have no field and had no fallback
  configured. `summary.json` gives `episodes_by_api` and `cost_usd_by_api`.
- Infrastructure errors (HTTP 429/5xx, timeouts, broken responses) are retried with backoff instead of being scored
  as a turn without code. No episode of the main runs failed this way.
- A run stops starting episodes when its budget would be exceeded. Every model walks one fixed random order of the
  targets (`ORDER_SEED` 20261209), so a run stopped by the budget covers a random prefix of the set; the scorer pairs
  it with our arms on exactly those contracts.
- One decoding seed (0) per model; our arms have seeds 0, 1 and 2. The scorer compares each model with the arms'
  3-seed mean per contract (the published numbers) and with the arms' seed-0 run alone.
- Reasoning. Our arms ran Gemma with thinking off. Hosted APIs ignore the `enable_thinking` flag, and with their
  default reasoning DeepSeek and Qwen spent most of the 16,384-token turn budget on reasoning (pilot: 4 of 13 and 9 of
  17 calls ended at the token cap). The main runs therefore send `{"reasoning": {"enabled": false}}`; every call came
  back with 0 reasoning tokens. Gemini 4 Hydrogen rejects that switch (HTTP 400, "Reasoning is mandatory for this
  endpoint and cannot be disabled"), so it could only run with reasoning.

## Results

Spend: $24.69 logged by the gateway (main runs $21.14, pilots $3.55), plus a few cents of one-call probes. The first budget was a $20 cap, and with it only one model could cover both sets, so DeepSeek V4 Pro (`deepseek/deepseek-v4-pro-0813`; the lowest input price of the four, $0.30 per million tokens, and multi-turn episodes are input-heavy) ran the main runs with reasoning off: all 84 Stage F targets, and the first 129 of the 194 Gate 2A contracts before the budget stop ($9.42). A separate $6 budget then finished the other 65 Gate 2A contracts with the same settings, the same target order and the same endpoint ($5.36), so Gate 2A covers all 194 pre-registered contracts and the arm numbers below are the published 194-contract ones. GPT-6.2 Astra Pro, Gemini 4 Hydrogen and Qwen4 Max only have pilot episodes (below). Claude was not run.

Kill % is the mean per-episode kill rate (0 when the suite fails on the original contract), with a bootstrap 95% CI over contracts. The paired columns give DeepSeek minus the arm per contract: bootstrap 95% CI, sign-flip permutation p and wins/losses/ties, against the arm's 3-seed mean and against its seed-0 run.

### Gate 2A, all 194 contracts

| Arm or model | kill % [95% CI] | valid % | first file passes % | mean turns |
|---|---|---|---|---|
| base, 3-seed mean | 33.74 [30.06, 37.47] | 39.2 | 5.0 | 2.75 |
| prompted, 3-seed mean | 42.04 [37.75, 46.28] | 46.2 | 8.6 | 2.66 |
| ck12, 3-seed mean | 39.81 [36.09, 43.42] | 45.4 | 9.3 | 2.63 |
| e2_ep1 (ours), 3-seed mean | 47.61 [43.43, 51.75] | 53.8 | 10.5 | 2.56 |
| DeepSeek V4 Pro, seed 0 | **50.39** [43.64, 57.24] | 51.0 | 16.5 | 2.49 |

| DeepSeek minus | vs 3-seed mean: pp [95% CI], p, W/L/T | vs seed 0: pp [95% CI], p, W/L/T |
|---|---|---|
| base | +16.65 [9.05, 24.29], p 0.0001, 99/68/27 | +14.82 [5.73, 24.31], p 0.0025, 94/41/59 |
| prompted | +8.35 [-0.31, 17.24], p 0.0657, 96/78/20 | +5.97 [-4.27, 16.34], p 0.2666, 89/55/50 |
| ck12 | +10.58 [2.51, 18.74], p 0.0135, 98/81/15 | +11.47 [1.89, 21.24], p 0.0247, 94/44/56 |
| e2_ep1 (ours) | +2.78 [-5.44, 11.18], p 0.53, 96/84/14 | +3.99 [-5.58, 13.75], p 0.4251, 88/51/55 |

By generator family (kill %, 3-seed means for the arms):

| Family | n | base | prompted | ck12 | e2_ep1 | DeepSeek | DeepSeek minus e2_ep1 (3-seed) |
|---|---|---|---|---|---|---|---|
| escrow_fsm | 50 | 26.25 | 28.14 | 29.44 | 37.97 | 78.17 | +40.19 [26.50, 53.31] |
| fixed_point | 44 | 33.74 | 68.15 | 48.36 | 58.14 | 22.73 | -35.42 [-50.09, -20.49] |
| interval_map | 50 | 36.25 | 39.11 | 43.31 | 46.78 | 29.58 | -17.19 [-31.89, -1.86] |
| tally_vote | 50 | 38.72 | 35.89 | 39.14 | 48.81 | 67.75 | +18.94 [3.64, 33.67] |

The first 129 contracts alone (the part before the budget stop, reported earlier) gave DeepSeek 49.71 against 46.72
for e2_ep1, +2.99 [-7.18, 13.28]. The last 65 moved the gap by 0.2 points.

### Stage F, all 84 targets

| Arm or model | kill % [95% CI] | valid % | first file passes % | mean turns |
|---|---|---|---|---|
| base, 3-seed mean | 6.13 [3.04, 9.78] | 9.1 | 0.8 | 2.94 |
| prompted, 3-seed mean | 10.48 [5.78, 15.77] | 13.5 | 3.6 | 2.88 |
| ck12, 3-seed mean | 6.45 [3.48, 9.98] | 9.5 | 2.8 | 2.92 |
| e2_ep1 (ours), 3-seed mean | 14.65 [9.70, 20.25] | 18.7 | 4.8 | 2.83 |
| DeepSeek V4 Pro, seed 0 | **24.22** [15.60, 33.23] | 27.4 | 8.3 | 2.71 |

| DeepSeek minus | vs 3-seed mean: pp [95% CI], p, W/L/T | vs seed 0: pp [95% CI], p, W/L/T |
|---|---|---|
| base | +18.09 [10.25, 26.41], p 0.0002, 21/8/55 | +18.42 [9.43, 27.64], p 0.0003, 20/3/61 |
| prompted | +13.74 [4.73, 23.25], p 0.005, 22/11/51 | +11.12 [1.24, 21.45], p 0.0329, 18/8/58 |
| ck12 | +17.77 [9.50, 26.51], p 0.0003, 21/10/53 | +17.89 [8.86, 27.39], p 0.0004, 20/5/59 |
| e2_ep1 (ours) | +9.57 [1.39, 18.13], p 0.0255, 20/18/46 | +9.98 [0.67, 19.48], p 0.0403, 17/8/59 |

### Stage F, the 75 third-party contracts

| Arm or model | kill % [95% CI] | valid % | first file passes % | mean turns |
|---|---|---|---|---|
| base, 3-seed mean | 4.88 [2.05, 8.56] | 8.0 | 0.0 | 2.96 |
| prompted, 3-seed mean | 7.28 [3.42, 11.83] | 9.8 | 0.9 | 2.94 |
| ck12, 3-seed mean | 4.35 [2.11, 6.85] | 7.1 | 2.2 | 2.94 |
| e2_ep1 (ours), 3-seed mean | 11.26 [6.74, 16.42] | 15.1 | 3.1 | 2.88 |
| DeepSeek V4 Pro, seed 0 | **20.51** [12.30, 29.82] | 24.0 | 8.0 | 2.76 |

| DeepSeek minus | vs 3-seed mean: pp [95% CI], p, W/L/T | vs seed 0: pp [95% CI], p, W/L/T |
|---|---|---|
| base | +15.63 [8.30, 23.98], p 0.0004, 16/6/53 | +16.57 [8.39, 25.67], p 0.0003, 15/2/58 |
| prompted | +13.24 [4.54, 22.72], p 0.0047, 17/9/49 | +10.34 [0.68, 20.48], p 0.0431, 14/6/55 |
| ck12 | +16.16 [8.38, 24.95], p 0.0003, 17/6/52 | +15.64 [7.20, 25.09], p 0.0011, 16/3/56 |
| e2_ep1 (ours) | +9.25 [1.29, 17.85], p 0.0349, 16/15/44 | +10.68 [1.76, 20.14], p 0.0266, 15/6/54 |

Stage F by family (kill %):

| Family | n | base | prompted | ck12 | e2_ep1 | DeepSeek | DeepSeek minus e2_ep1 (3-seed) |
|---|---|---|---|---|---|---|---|
| openzeppelin | 45 | 6.31 | 11.33 | 5.34 | 13.29 | 20.76 | +7.47 [-3.31, 18.95] |
| real_bugs | 2 | 0.00 | 12.50 | 4.17 | 0.00 | 50.00 | +50.00 [0.00, 100.00] |
| solady | 18 | 1.16 | 1.62 | 1.62 | 8.23 | 6.94 | -1.28 [-10.31, 9.81] |
| solmate | 12 | 5.09 | 0.58 | 4.75 | 8.22 | 39.93 | +31.71 [8.22, 55.79] |
| synth_b | 7 | 21.23 | 44.25 | 29.56 | 55.16 | 56.55 | +1.39 [-33.93, 34.72] |

### Tokens and cost of the main runs

| Set | episodes | calls | prompt tokens (cached) | completion tokens | reasoning tokens | calls at the 16,384 cap | retried API errors | cost | per episode |
|---|---|---|---|---|---|---|---|---|---|
| Gate 2A | 194 | 483 | 3,404,649 (1,959,552) | 2,982,310 | 0 | 36 | 12 | $14.78 | $0.076 |
| Stage F | 84 | 228 | 1,793,899 (1,052,222) | 1,263,139 | 0 | 19 | 2 | $6.37 | $0.076 |

### Pilots (Gate 2A, first contracts of the same order; descriptive only)

| Run | slug | n | kill % | e2_ep1 on the same contracts | calls | completion (reasoning) tokens | calls at the cap | cost |
|---|---|---|---|---|---|---|---|---|
| deepseek-v4-pro-0813__reasoning-default | `deepseek/deepseek-v4-pro-0813` | 6 | 81.25 | 39.58 | 13 | 156,156 (102,989) | 4 | $0.71 |
| gemini-4-hydrogen__reasoning-default | `google/gemini-4-hydrogen` | 6 | 100.00 | 39.58 | 11 | 138,470 (59,694) | 2 | $1.11 |
| gpt-6.2-astra-pro__reasoning-default | `openai/gpt-6.2-astra-pro` | 1 | 100.00 | 0.00 | 2 | 10,564 (544) | 0 | $0.59 |
| qwen4-max__reasoning-default | `qwen/qwen4-max` | 6 | 50.00 | 39.58 | 17 | 227,824 (130,872) | 9 | $1.06 |
| qwen4-max__reasoning-off | `qwen/qwen4-max` | 3 | 100.00 | 72.69 | 3 | 19,026 (0) | 0 | $0.09 |

### Caveats

- One decoding seed (0) per frontier model against three for our arms, so the frontier CIs cover contract sampling
  only. Our arms' seed-to-seed spread on all 194 Gate 2A contracts is 3.1 pp for e2_ep1 and 9.6 pp for base.
- Coverage: DeepSeek is the only model on the full sets. Its Gate 2A run came in two parts on 9 Dec, about an hour
  apart: the first 129 contracts of the fixed order (budget stop), then a resume over the other 65 with the same
  settings, seed and endpoint. Episodes are independent, so the two parts pool into one run over all 194. The gateway
  does not say which upstream host served a call, so a change of host between the parts would not show.
- Reasoning: all 711 main-run calls returned 0 reasoning tokens, as in the arms' thinking-off setup. In the
  6-contract pilot, DeepSeek with its default reasoning killed 81.25% against 65.97% for the reasoning-off run on the
  same contracts (n = 6, one seed), so DeepSeek with reasoning may well score higher than these numbers.
- Turn budget: 3 turns of at most 16,384 completion tokens, as for the arms. 36 Gate 2A and 19 Stage F calls hit the
  cap; every one of those turns failed at the guard or compile stage.
- Refusals: none. Every call returned a Solidity file (0 turns without code). Four calls (2 per set) came back with
  finish reason `error` but with a file, which was graded as returned.
- API errors: 12 on Gate 2A (two HTTP 404 "account balance is too low", eight 900 s read timeouts, two dropped
  connections) and 2 on Stage F (one 404, one 900 s read timeout) were retried; no episode failed.
- Cost is the gateway's per-call figure, labelled `openrouter_list` (424 calls) or `openrouter_cost_floor` (287
  calls); it is not an invoice.
- Pilots (1 to 6 contracts) are descriptive only. Gemini 4 Hydrogen cannot run with reasoning off on this endpoint.
  GPT-6.2 Astra Pro cost $0.59 for one episode (2 calls), which put the 278 episodes of both sets far outside the
  budget. The Qwen4 Max reasoning-off pilot stopped after 3 of its 6 contracts when the host's memory limit killed the
  job during a forge run (4.17 GB resident); its `summary.json` was rebuilt from the logged rows.

## Files

| Path | Content |
|---|---|
| `<set>/<model>/extra.jsonl` | one row per episode, the keys of `halo_eval` rows (`stages`, `kill_rate`, `code`, ...) |
| `<set>/<model>/usage.jsonl` | every API call per episode: tokens, reasoning tokens, finish reason, gateway cost, latency |
| `<set>/<model>/grades.jsonl` | every grader call: stage, kills, build/test seconds, load average |
| `<set>/<model>/summary.json` | settings, stop reason, kill rate and usage totals of the run |
| `pilot/gate2a/<model>__<mode>/` | short pilot runs (first contracts of the same order), same files (`grades.jsonl` only for the last pilot; the runner logged grades from then on) |
| `frontier_result.json` | `score_frontier.py` output: kill rates, bootstrap CIs, paired tests, usage |
| `run_frontier.py`, `launch.sh`, `resume.sh` | the runner and its launchers |
| `score_frontier.py` | the scorer (statistics as in `../stageE/score_gate2a.py` and `../stageF/score_stageF.py`) |
| `grader_parity.py`, `parity_E.json`, `parity_F.json` | the grader parity check |
| `probe/ping.py` | one-call probe used for the slug, cost and reasoning-switch checks |

## Reproduce

```bash
# full target files (with mutants), hash-checked against the lists above
export GATE2A_TARGETS=/path/to/gate2a/targets STAGEF_TARGETS=/path/to/stageF/targets
export NOUS_API_KEY=...                       # or IGYM_ENV_FILE=/path/to/.env
bash ../../invariantgym/scripts/setup_toolchain.sh   # forge 1.8.5 + solc 0.8.28, as for the arms
./resume.sh deepseek/deepseek-v4-pro-0813 deepseek-v4-pro-0813 stageF 7.0 6
./resume.sh deepseek/deepseek-v4-pro-0813 deepseek-v4-pro-0813 gate2a 9.6 8      # first 129 contracts, budget stop
./resume.sh deepseek/deepseek-v4-pro-0813 deepseek-v4-pro-0813 gate2a 15.4 8 \
    --fallback-base-url https://openrouter.ai/api/v1                              # the other 65 (OPENROUTER_API_KEY)
python3 score_frontier.py                     # writes frontier_result.json and prints the tables
```

`resume.sh MODEL LABEL SET BUDGET_USD WORKERS [run_frontier.py flags]` resumes from `rows.jsonl`; to extend a
committed run, copy its `extra.jsonl` to `rows.jsonl` first. The budget is cumulative: `usage.jsonl` carries the
spend so far, which counts against it (15.4 = the $9.42 already spent plus the $6 top-up).
