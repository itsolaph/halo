"""Run a CPU integration test with the real Halo registry and Foundry.

The fixture models a display counter, with one arithmetic regression and no
financial, permission, or security behavior. No API credentials are needed.
"""

import asyncio
import json
import tempfile
from pathlib import Path

from halo.environments.registry import build_environment

SOURCE = """// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;
contract DisplayCounter {
    uint256 public value;
    function increment() external { value += 1; }
}
"""
SOLUTION = """// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;
import {Test} from "forge-std/Test.sol";
import {DisplayCounter} from "../src/DisplayCounter.sol";
contract DisplayCounterTest is Test {
    function testFuzz_countsPresses(uint8 presses) external {
        DisplayCounter counter = new DisplayCounter();
        for (uint256 i = 0; i < presses; i++) counter.increment();
        assertEq(counter.value(), presses);
    }
}
"""


async def main():
    with tempfile.TemporaryDirectory(prefix="igym_counter_") as tmp:
        target = {
            "target_id": "display_counter", "family": "synthetic",
            "file_name": "DisplayCounter.sol", "source": SOURCE,
            "mutants": [{"id": "step_two", "source": SOURCE.replace("+= 1", "+= 2")}],
        }
        (Path(tmp) / "display_counter.json").write_text(json.dumps(target))
        env = build_environment("invariant_gym", {"targets_dir": tmp, "max_turns": 3})
        context = {"target_id": "display_counter"}
        trajectory = env._reset_single(None, context)
        broken = SOLUTION.replace("counter.value()", "counter.missing()")
        first = await env._step_single_async(trajectory, broken, {"finish_reason": "stop"})
        assert not first.done and first.trajectory.info["_igym_turn_stages"] == ["compile"]
        second = await env._step_single_async(first.trajectory, SOLUTION, {"finish_reason": "stop"})
        assert second.done and second.trajectory.info["_igym_turn_stages"] == ["compile", "graded"]
        grade = env._grade_episode(second.trajectory, context)
        assert grade.objective == 1.0, grade
        metrics = env.rollout_metrics(second.trajectory)
        assert metrics["outcome/pass_rate"] == metrics["outcome/kill_rate"] == 1.0
        print(f"compile -> repaired -> graded: original passed, 1/1 mutant detected, grader {metrics['episode/grade_secs']} s")


if __name__ == "__main__":
    asyncio.run(main())
