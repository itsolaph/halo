"""The pass stage and the kill stage must run a test the same way.

The grader checks a suite against the original contract under src/ and against mutants under mut/m<i>/. forge's
dynamic test linking (on by default since 1.3) rewrites `new C(...)` into a vm.deployCode cheatcode call for
contracts under src/ only; an expected revert then ends the test function, so the lines after it never run there.
A test with a wrong later expectation passed on src/ and failed on every mutant copy, which the grader counted as
kills. template/foundry.toml now sets dynamic_test_linking = false; these tests fail if that is lost.

Needs forge on PATH. usage: python tests/test_layout_parity.py
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from invariantgym.grader import Target, grade

GATE = """// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

contract Gate {
    uint256 public limit;
    uint256 public window;

    constructor(uint256 limit_, uint256 window_) {
        require(limit_ > 0, "limit");
        require(window_ > 0, "window");
        limit = limit_;
        window = window_;
    }

    function allowed(uint256 x) external view returns (bool) {
        return x <= limit;
    }
}
"""

HEAD = """// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "forge-std/Test.sol";
import "../src/Gate.sol";

contract GateTest is Test {
"""

# The second expectation is wrong: a zero window reverts with "window".
WRONG = HEAD + """    function test_constructor_reverts() public {
        vm.expectRevert(bytes("limit"));
        new Gate(0, 1);
        vm.expectRevert(bytes("limit"));
        new Gate(1, 0);
    }
}
"""

RIGHT = HEAD + """    function test_constructor_reverts() public {
        vm.expectRevert(bytes("limit"));
        new Gate(0, 1);
        vm.expectRevert(bytes("window"));
        new Gate(1, 0);
    }

    function test_allowed() public {
        Gate g = new Gate(5, 1);
        assertTrue(g.allowed(5));
        assertFalse(g.allowed(6));
    }
}
"""


def _target() -> Target:
    broken = GATE.replace("return x <= limit;", "return x < limit;")
    return Target(target_id="gate", file_name="Gate.sol", source=GATE,
                  mutants=[{"id": "null", "source": GATE, "op": "none", "line": 0},
                           {"id": "lt", "source": broken, "op": "ROR", "line": 17}])


def test_wrong_expectation_fails_on_the_original():
    res = grade(WRONG, _target())
    assert res.stage == "pass" and not res.passed_original, res.to_dict()
    assert "test_constructor_reverts" in res.feedback, res.feedback


def test_unmutated_copy_is_never_killed():
    res = grade(RIGHT, _target())
    assert res.passed_original, res.feedback
    assert res.killed == ["lt"], f"a copy of the original under mut/ must survive, a real mutant must not: {res.killed}"


if __name__ == "__main__":
    if not shutil.which("forge"):
        sys.exit("forge not on PATH")
    test_wrong_expectation_fails_on_the_original()
    test_unmutated_copy_is_never_killed()
    print("ok: src/ and mut/ layouts grade a test the same way")
