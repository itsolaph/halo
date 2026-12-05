"""Prompts and the episode protocol shared by the Halo environment and the standalone eval script.

Protocol: the model answers with one fenced Solidity test file. The environment grades it; on a guard, compile
or pass failure it sends the error back and the model may repair (up to ``max_turns`` total). The episode ends
when a file passes on the original contract (then it is mutation-graded) or the turns run out.
"""

from __future__ import annotations

import random

from .grader import GradeResult, Target

SYSTEM_PROMPT = """You are a smart-contract security engineer who writes Foundry test suites that catch real bugs.

You will get one Solidity contract. Write ONE Foundry test file for it. The file is graded like this:
1. It must compile, and every test and invariant must PASS on the contract as given (it is correct).
2. It is then run against many slightly broken copies of the contract (flipped operators, removed checks,
   wrong assignments, deleted statements). Each broken copy your tests catch (some test fails) scores a point.

So write tests that pin down the contract's real behaviour: stateful invariants with a handler (size and count bookkeeping,
ordering, round-trips, conservation, bounds, monotonicity), plus targeted unit and fuzz tests for exact
results, revert conditions and edge cases. Bound fuzz inputs with bound(); keep handler loops short (each call has a 30M gas cap).
For revert reasons use vm.expectRevert(bytes("reason")); a bare string literal is ambiguous in forge-std.

Rules (a violation rejects the file):
- import only "forge-std/..." and the contract's own path given below; do not redefine the contract.
- no vm.ffi, vm.etch, vm.store, vm.load, vm.mockCall, file or env cheatcodes, gas measurement,
  code/codehash/creationCode inspection, inline assembly, assert(true), vm.assume(false).

Reply with the complete file in a single ```solidity block. You may think first; only the last block counts."""

USER_TEMPLATE = """Contract file: `src/{file_name}` (import it as "{import_path}").
{spec}
```solidity
{source}
```

Write the test file `test/Gym.t.sol`. Start from:

```solidity
// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import {{Test}} from "forge-std/Test.sol";
import "{import_path}";
```"""

REPAIR_TEMPLATE = """{feedback}

Reply with the full corrected file in a single ```solidity block."""

NO_CODE_FEEDBACK = "No ```solidity block found in your reply. Reply with the complete test file in a single ```solidity block."


BUNDLE_TEMPLATE = """`src/{file_name}` is a flattened bundle: it defines every contract below and all their dependencies, so
import everything from "{import_path}" (not from the original paths). The contracts under test are
{under_test}. Their original sources:
{files}{spec}
Write the test file `test/Gym.t.sol`. Start from:

```solidity
// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import {{Test}} from "forge-std/Test.sol";
import "{import_path}";
```"""


def _strip_license(src: str) -> str:
    return "\n".join(l for l in src.strip().splitlines() if "SPDX-License-Identifier" not in l)


def user_prompt(target: Target) -> str:
    spec = f"\nSpecification:\n{target.spec}\n" if target.spec else ""
    if not target.prompt_files:
        return USER_TEMPLATE.format(file_name=target.file_name, import_path=target.import_path,
                                    source=target.source.strip(), spec=spec)
    files = "".join(f"\n`{f['path']}`:\n```solidity\n{_strip_license(f['source'])}\n```\n" for f in target.prompt_files)
    return BUNDLE_TEMPLATE.format(file_name=target.file_name, import_path=target.import_path, files=files, spec=spec,
                                  under_test=", ".join(f"`{c}`" for c in target.mutate) or "the ones shown")


def repair_prompt(res: GradeResult | None) -> str:
    if res is None:
        return NO_CODE_FEEDBACK
    fb = res.feedback.strip()
    if len(fb) > 3500:
        fb = fb[:3500] + "\n... (truncated)"
    return REPAIR_TEMPLATE.format(feedback=fb)


def sample_mutants(target: Target, k: int | None, seed: int, killable: list[str] | None = None) -> list[str]:
    pool = [m["id"] for m in target.mutants if killable is None or m["id"] in set(killable)]
    if k is None or k >= len(pool):
        return pool
    return sorted(random.Random(seed).sample(pool, k))


# Reward shaping (on top of objective = kill rate in [0, 1]). Small so it bootstraps format/compilation on a
# base model that starts at ~0% compile rate, but cannot out-earn real kills.
COMPILE_BONUS = 0.05
PASS_BONUS = 0.10          # only paid when the suite kills at least one mutant (a vacuous passing suite earns 0.05)
REPAIR_COST = 0.03         # per extra turn used


def shaped_reward(res: GradeResult | None, turns_used: int) -> tuple[float, dict]:
    if res is None:
        return 0.0, {"compile": 0.0, "pass": 0.0, "repair": 0.0}
    comp = COMPILE_BONUS if res.compiled and not res.guard_violations else 0.0
    pas = PASS_BONUS if res.passed_original and res.killed else 0.0
    rep = -REPAIR_COST * max(0, turns_used - 1)
    objective = res.kill_rate if res.passed_original else 0.0
    return objective, {"compile": comp, "pass": pas, "repair": rep}
