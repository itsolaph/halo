"""Bounded FIFO queue over a fixed ring of slots."""

from __future__ import annotations

from .. import HEADER, TEST_HEADER, Family, fill, pick, register

NAMES = ["RingQueue", "BoundedFifo", "SlotRing", "CircularQueue", "JobRing", "TicketQueue", "EventRing", "FifoBuffer"]
PUSH = ["push", "enqueue", "put", "append", "offer"]
POP = ["pop", "dequeue", "take", "shift", "poll"]
PEEK = ["front", "peek", "head", "oldest"]
LAST = ["back", "newest", "tail", "latest"]
AT = ["at", "get", "itemAt", "valueAt"]
SIZE = ["size", "length", "count", "used"]
TYPES = ["uint32", "uint64", "uint128", "uint256"]

POLICY_DOC = {
    "revert": "Pushing into a full queue reverts with \"full\".",
    "overwrite": "Pushing into a full queue drops the oldest item to make room and returns false; otherwise push returns true.",
    "reject": "Pushing into a full queue stores nothing and returns false; otherwise push returns true.",
}

CONTRACT = """/// @title $title
/// @notice FIFO queue of at most $cap values in a fixed ring of slots. $policy_doc
/// Popping or reading from an empty queue reverts with "empty"; $at(i) with i >= $size() reverts with "index".
/// $at(0) is the oldest item.$owner_doc$total_doc
contract $C {
    uint256 public constant CAPACITY = $cap;
    $T[$cap] private _slots;
    uint256 private _head;
    uint256 private _count;$owner_state$total_state

    $ctor
    function $push($T value) external$only returns (bool) {
        if (_count == CAPACITY) {
$full_branch
        }
        _slots[(_head + _count) % CAPACITY] = value;
        _count += 1;$total_inc
        return true;
    }

    function $pop() external$only returns ($T value) {
        require(_count > 0, "empty");
        value = _slots[_head];
        delete _slots[_head];
        _head = (_head + 1) % CAPACITY;
        _count -= 1;
    }

    function $peek() external view returns ($T) {
        require(_count > 0, "empty");
        return _slots[_head];
    }

    function $last() external view returns ($T) {
        require(_count > 0, "empty");
        return _slots[(_head + _count - 1) % CAPACITY];
    }

    function $at(uint256 i) external view returns ($T) {
        require(i < _count, "index");
        return _slots[(_head + i) % CAPACITY];
    }

    function $size() external view returns (uint256) {
        return _count;
    }

    function isFull() external view returns (bool) {
        return _count == CAPACITY;
    }
}
"""

FULL = {
    "revert": '            revert("full");',
    "overwrite": "            _slots[_head] = value;\n            _head = (_head + 1) % CAPACITY;$total_inc_full\n            return false;",
    "reject": "            return false;",
}

REF = """contract Handler is Test {
    $C public q;
    $T[] internal model;
    uint256 public stored;

    constructor() {
        q = new $C();
    }

    function push($T v) external {
        bool full = model.length == $cap;
$h_push_full
        bool ok = q.$push(v);
        assertTrue(ok);
        model.push(v);
        stored += 1;
    }

    function pop() external {
        if (model.length == 0) {
            vm.expectRevert(bytes("empty"));
            q.$pop();
            return;
        }
        $T v = q.$pop();
        assertEq(v, model[0]);
        _dropFront();
    }

    function _dropFront() internal {
        for (uint256 i = 1; i < model.length; i++) model[i - 1] = model[i];
        model.pop();
    }

    function len() external view returns (uint256) {
        return model.length;
    }

    function item(uint256 i) external view returns ($T) {
        return model[i];
    }
}

contract GymTest is Test {
    Handler h;
    $C q;

    function setUp() public {
        h = new Handler();
        q = h.q();
        targetContract(address(h));
    }

    function _check() internal view {
        uint256 n = h.len();
        assertEq(q.$size(), n);
        assertEq(q.isFull(), n == $cap);
        for (uint256 i = 0; i < n; i++) assertEq(q.$at(i), h.item(i));
        if (n > 0) {
            assertEq(q.$peek(), h.item(0));
            assertEq(q.$last(), h.item(n - 1));
        }$total_check
    }

    function invariant_matchesModel() public view {
        _check();
    }

    function invariant_emptyReadsRevert() public view {
        uint256 n = h.len();
        try q.$at(n) returns ($T) {
            revert("at past the end");
        } catch {}
        if (n == 0) {
            try q.$peek() returns ($T) {
                revert("peek on empty");
            } catch {}
            try q.$last() returns ($T) {
                revert("last on empty");
            } catch {}
        }
    }

    function test_wrapsAroundInOrder() public {
        for (uint256 r = 0; r < 3; r++) {
            for (uint256 i = 0; i < $cap; i++) h.push($T(r * 1000 + i + 1));
            _check();
            h.pop();
            h.pop();
            h.push($T(r * 1000 + 999));
            _check();
            for (uint256 i = 0; i < $cap; i++) h.pop();
            _check();
        }
    }

    function test_fullPolicy() public {
        for (uint256 i = 0; i < $cap + 3; i++) h.push($T(i + 7));
        _check();
    }

    function test_emptyReverts() public {
        vm.expectRevert(bytes("empty"));
        q.$peek();
        vm.expectRevert(bytes("empty"));
        q.$last();
        vm.expectRevert(bytes("index"));
        q.$at(0);
    }
$owner_test}
"""

H_FULL = {
    "revert": "        if (full) {\n            vm.expectRevert(bytes(\"full\"));\n            q.$push(v);\n            return;\n        }",
    "overwrite": "        if (full) {\n            assertFalse(q.$push(v));\n            _dropFront();\n            model.push(v);\n            stored += 1;\n            return;\n        }",
    "reject": "        if (full) {\n            assertFalse(q.$push(v));\n            return;\n        }",
}


@register
class RingQueue(Family):
    name = "ring_queue"

    def render(self, rng):
        cap = rng.randint(3, 12)
        policy = pick(rng, ["revert", "overwrite", "reject"])
        owner = rng.random() < 0.4
        total = rng.random() < 0.5
        n = dict(C=pick(rng, NAMES), push=pick(rng, PUSH), pop=pick(rng, POP), peek=pick(rng, PEEK),
                 last=pick(rng, LAST), at=pick(rng, AT), size=pick(rng, SIZE), T=pick(rng, TYPES), cap=str(cap))
        total_inc = "\n        totalStored += 1;" if total else ""
        full = FULL[policy].replace("$total_inc_full", "\n            totalStored += 1;" if total else "")
        src = fill(CONTRACT, **n, title=n["C"], policy_doc=POLICY_DOC[policy],
                   owner_doc=" Only the deployer may push or pop." if owner else "",
                   total_doc=" totalStored counts every value ever stored, including ones that overwrote another." if total else "",
                   owner_state="\n    address public immutable owner;" if owner else "",
                   total_state="\n    uint256 public totalStored;" if total else "",
                   ctor=("constructor() {\n        owner = msg.sender;\n    }\n\n    modifier onlyOwner() {\n"
                         "        require(msg.sender == owner, \"owner\");\n        _;\n    }\n") if owner else "",
                   only=" onlyOwner" if owner else "",
                   full_branch=full.replace("$total_inc", total_inc), total_inc=total_inc)
        owner_test = ""
        if owner:
            owner_test = fill("""
    function test_onlyOwner(address who) public {
        vm.assume(who != address(h));
        vm.startPrank(who);
        vm.expectRevert(bytes("owner"));
        q.$push(1);
        vm.expectRevert(bytes("owner"));
        q.$pop();
        vm.stopPrank();
    }
""", **n)
        ref = fill(TEST_HEADER, file=f"{n['C']}.sol") + fill(
            REF, **n, h_push_full=fill(H_FULL[policy], **n),
            total_check="\n        assertEq(q.totalStored(), h.stored());" if total else "",
            owner_test=owner_test)
        spec = ""
        return n["C"], HEADER + src, ref, spec, {"cap": cap, "policy": policy, "owner": owner, "total": total,
                                                 "type": n["T"]}
