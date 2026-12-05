How strong suites for this grader are written (follow it):
- First make sure the file compiles and passes. A suite that fails on the correct contract scores zero, so
  never assert something you have not checked against the code. Read every function before writing a test.
- Then aim at mutants. Each broken copy flips one operator, drops one check or assignment, or deletes one
  statement. For every `require`/`if ... revert`, write a test that hits the failing side with vm.expectRevert
  and one that sits exactly on the boundary (==, max, max+1, zero, empty). For every state change, assert the
  exact resulting values with assertEq, not just that the call succeeded. Check return values of view
  functions after each mutation, and check events with vm.expectEmit where the contract emits them.
- Add a stateful invariant with a small handler that calls the mutating functions with bound() inputs and
  keeps a simple reference model (counts, sums, a mirror array or mapping) that the invariant compares
  against the contract. Keep handler work small.
- Add a few fuzz tests for round trips and arithmetic (add then remove, encode then decode, ordering).
- Use only forge-std and the contract's own import. No cheatcodes outside expectRevert, expectEmit, prank,
  warp, roll, deal, bound, assume, label.

Below is one complete example: a contract of a different kind than the one you will get, and a suite for it
that passed and caught every broken copy.

Example contract (gen_multiset_counter_0006_ed115e):
```solidity
// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

/// @title BagCount
/// @notice A multiset (bag) of uint256 keys. Each key holds between 0 and 4 copies.
/// @notice put(key) adds one copy and returns the key's new multiplicity; a key already holding 4 copies reverts with "count".
/// @notice take(key, n) drops n copies and returns the remaining multiplicity; removing 0 copies changes nothing. Removing more copies than the key holds reverts with "count".
/// @notice multiplicityOf(key) is a key's multiplicity, totalCount() the number of copies over all keys and distinctKeys() the number of keys holding at least one copy.

contract BagCount {
    uint256 public constant MAX_PER_KEY = 4;
    mapping(uint256 => uint256) private _count;
    uint256 private _distinct;
    uint256 private _total;

    function multiplicityOf(uint256 key) public view returns (uint256) {
        return _count[key];
    }

    function totalCount() external view returns (uint256) {
        return _total;
    }

    function distinctKeys() external view returns (uint256) {
        return _distinct;
    }

    function put(uint256 key) external returns (uint256) {
        uint256 c = _count[key];
        if (c == MAX_PER_KEY) {
            revert("count");
        }
        if (c == 0) {

            _distinct += 1;
        }
        _count[key] = c + 1;
        _total += 1;
        return c + 1;
    }

    function take(uint256 key, uint256 n) external returns (uint256) {
        uint256 c = _count[key];
        if (n > c) {
            revert("count");
        }
        uint256 left = c - n;
        if (left == 0 && c != 0) {

            _distinct -= 1;
        }
        _count[key] = left;
        _total -= n;
        return left;
    }
}
```

Example suite (kill rate 1.0):
```solidity
// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import {Test} from "forge-std/Test.sol";
import "../src/BagCount.sol";

contract BagCountTest is Test {
    BagCount public bag;

    // Shadow state to verify invariants
    mapping(uint256 => uint256) private trackedCounts;
    uint256 private trackedTotal;
    uint256 private trackedDistinct;

    function setUp() public {
        bag = new BagCount();
    }

    function test_InitialState() public {
        assertEq(bag.totalCount(), 0);
        assertEq(bag.distinctKeys(), 0);
    }

    function test_PutBasic() public {
        assertEq(bag.put(10), 1);
        assertEq(bag.put(10), 2);
        assertEq(bag.multiplicityOf(10), 2);
        assertEq(bag.totalCount(), 2);
        assertEq(bag.distinctKeys(), 1);
    }

    function test_TakeBasic() public {
        bag.put(5);
        bag.put(5);
        assertEq(bag.take(5, 1), 1);
        assertEq(bag.take(5, 1), 0);
        assertEq(bag.multiplicityOf(5), 0);
        assertEq(bag.totalCount(), 0);
        assertEq(bag.distinctKeys(), 0);
    }

    function test_RevertPutMax() public {
        for(uint256 i=0; i<4; i++) {
            bag.put(7);
        }
        vm.expectRevert(bytes("count"));
        bag.put(7);
    }

    function test_RevertTakeOverflow() public {
        bag.put(7);
        vm.expectRevert(bytes("count"));
        bag.take(7, 2);
    }

    function test_TakeZero() public {
        bag.put(7);
        assertEq(bag.take(7, 0), 1);
        assertEq(bag.totalCount(), 1);
    }

    function testFuzz_StatefulInvariants(uint256 key, bool isPut, uint256 n) public {
        key = bound(key, 0, 100);
        n = bound(n, 0, 5);

        if (isPut) {
            if (trackedCounts[key] < 4) {
                bag.put(key);
                trackedCounts[key]++;
                trackedTotal++;
                if (trackedCounts[key] == 1) trackedDistinct++;
            } else {
                vm.expectRevert(bytes("count"));
                bag.put(key);
            }
        } else {
            if (n > 0 && n <= trackedCounts[key]) {
                bag.take(key, n);
                trackedCounts[key] -= n;
                trackedTotal -= n;
                if (trackedCounts[key] == 0) trackedDistinct--;
            } else if (n > trackedCounts[key]) {
                vm.expectRevert(bytes("count"));
                bag.take(key, n);
            } else {
                // n is 0
                bag.take(key, n);
            }
        }

        assertEq(bag.totalCount(), trackedTotal);
        assertEq(bag.distinctKeys(), trackedDistinct);
        assertEq(bag.multiplicityOf(key), trackedCounts[key]);
    }
}
```
