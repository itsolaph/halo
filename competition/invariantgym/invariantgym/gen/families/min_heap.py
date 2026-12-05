"""Binary heap priority queue: min-heap or max-heap in a flat storage array."""

from __future__ import annotations

from .. import HEADER, TEST_HEADER, Family, fill, pick, register

NAMES = ["MinHeap", "PriorityQueue", "HeapQueue", "TopKHeap", "BinaryHeap", "PrioBuffer",
         "HeapStore", "MinPrioQueue"]
PUSH = ["push", "insert", "offer", "enqueue", "add"]
POP = ["pop", "extractTop", "removeTop", "takeTop", "poll"]
PEEK = ["peek", "top", "front", "best"]
AT = ["at", "slotAt", "itemAt", "elementAt"]
SIZE = ["size", "length", "count", "used"]
REPLACE = ["replaceTop", "swapTop", "substituteTop", "changeTop"]
PUSHPOP = ["pushPop", "insertThenPop", "offerThenPop", "pushAndTrim"]
PUSHES = ["pushes", "totalPushes", "insertCount", "lifetimePushes"]
TYPES = ["uint32", "uint64", "uint128", "uint256"]

ORDER_DOC = {
    "min": "min-heap: the smallest stored value sits at the top",
    "max": "max-heap: the largest stored value sits at the top",
}
CMP_DOC = {"min": "smaller than", "max": "larger than"}
CMP = {"min": "<", "max": ">"}

FULL_DOC = {
    "revert": 'Pushing into a full heap reverts with "full".',
    "reject": "Pushing into a full heap stores nothing and returns false.",
}

BODY = """/// @title $title
/// @notice $order_doc. At most CAPACITY = $cap values are stored in a flat binary heap.
/// @dev $push(v) appends v at the end of the array and sifts it up $up_doc.
/// $pop() removes and returns the top, moves the last element into slot 0 and sifts it down the same way.
/// The heap property holds for every slot i > 0: $at(i) is never $cmp_doc $at((i - 1) / 2), so $at(0) and
/// $peek() are always the extreme value and $at() lists the heap level by level, not in sorted order.
/// $at(i) reverts with "index" for i >= $size(); $pop() and $peek() revert with "empty" when empty.
/// $full_doc$push_doc$replace_doc$pushpop_doc
contract $C {
    uint256 public constant CAPACITY = $cap;
    $T[] private _heap;$pushes_state

    function $push($T v) external returns (bool) {
        if (_heap.length == CAPACITY) {
$full_branch
        }
        _heap.push(v);
        _siftUp(_heap.length - 1);$pushes_inc
        return true;
    }

    function $pop() external returns ($T top) {
        require(_heap.length > 0, "empty");
        top = _heap[0];
        $T last = _heap[_heap.length - 1];
        _heap.pop();
        if (_heap.length > 0) {
            _heap[0] = last;
            _siftDown(0);
        }
    }

    function $peek() external view returns ($T) {
        require(_heap.length > 0, "empty");
        return _heap[0];
    }

    function $at(uint256 i) external view returns ($T) {
        require(i < _heap.length, "index");
        return _heap[i];
    }

    function $size() external view returns (uint256) {
        return _heap.length;
    }

    function isFull() external view returns (bool) {
        return _heap.length == CAPACITY;
    }

    function _beats($T a, $T b) private pure returns (bool) {
        return a $cmp b;
    }

    function _siftUp(uint256 i) private {
        while (i > 0) {
            uint256 p = (i - 1) / 2;
            if (!_beats(_heap[i], _heap[p])) return;
            (_heap[i], _heap[p]) = (_heap[p], _heap[i]);
            i = p;
        }
    }

    function _siftDown(uint256 i) private {
        uint256 n = _heap.length;
        while (true) {
            uint256 l = 2 * i + 1;
            if (l >= n) return;
            uint256 c = l;
            uint256 r = l + 1;
            if (r < n && _beats(_heap[r], _heap[l])) c = r;
            if (!_beats(_heap[c], _heap[i])) return;
            (_heap[i], _heap[c]) = (_heap[c], _heap[i]);
            i = c;
        }
    }
$replace_fn$pushpop_fn}
"""

REPLACE_FN = """
    function $replaceTop($T v) external returns ($T old) {
        require(_heap.length > 0, "empty");
        old = _heap[0];
        _heap[0] = v;
        _siftDown(0);$pushes_inc
    }
"""

PUSHPOP_FN = """
    function $pushPop($T v) external returns ($T out) {
        require(_heap.length > 0, "empty");
        _heap.push(v);
        _siftUp(_heap.length - 1);$pushes_inc
        out = _heap[0];
        $T last = _heap[_heap.length - 1];
        _heap.pop();
        if (_heap.length > 0) {
            _heap[0] = last;
            _siftDown(0);
        }
    }
"""

FULL_BRANCH = {
    "revert": '            revert("full");',
    "reject": "            return false;",
}
H_FULL = {
    "revert": '        if (model.length == $cap) {\n            vm.expectRevert(bytes("full"));\n            q.$push(v);\n            return;\n        }',
    "reject": "        if (model.length == $cap) {\n            assertFalse(q.$push(v));\n            return;\n        }",
}
FULL_UNIT = {
    "revert": '        vm.expectRevert(bytes("full"));\n        q.$push($T($cap + 1));',
    "reject": "        assertFalse(q.$push($T($cap + 1)));",
}

HANDLER = """contract Handler is Test {
    $C public q;
    $T[] internal model;$h_pushes_state

    constructor() {
        q = new $C();
    }

    function push(uint256 raw) external {
        $T v = $T(bound(raw, 0, $range));
$h_full
        assertTrue(q.$push(v));
        model.push(v);$h_pushes_inc
    }

    function pop() external {
        if (model.length == 0) {
            vm.expectRevert(bytes("empty"));
            q.$pop();
            return;
        }
        $T want = extreme();
        assertEq(q.$pop(), want);
        _erase(want);
    }

    function extreme() public view returns ($T best) {
        best = model[0];
        for (uint256 i = 1; i < model.length; i++) {
            if (model[i] $cmp best) best = model[i];
        }
    }

    function extremePlus($T v) internal view returns ($T best) {
        best = v;
        for (uint256 i = 0; i < model.length; i++) {
            if (model[i] $cmp best) best = model[i];
        }
    }

    function len() external view returns (uint256) {
        return model.length;
    }

    function item(uint256 i) external view returns ($T) {
        return model[i];
    }

    function _erase($T v) internal {
        for (uint256 i = 0; i < model.length; i++) {
            if (model[i] == v) {
                for (uint256 j = i; j + 1 < model.length; j++) {
                    model[j] = model[j + 1];
                }
                model.pop();
                return;
            }
        }
    }
$extra}
"""

HANDLER_REPLACE = """
    function replaceTop(uint256 raw) external {
        $T v = $T(bound(raw, 0, $range));
        if (model.length == 0) {
            vm.expectRevert(bytes("empty"));
            q.$replaceTop(v);
            return;
        }
        $T want = extreme();
        assertEq(q.$replaceTop(v), want);
        _erase(want);
        model.push(v);$h_pushes_inc
    }
"""

HANDLER_PUSHPOP = """
    function pushPop(uint256 raw) external {
        $T v = $T(bound(raw, 0, $range));
        if (model.length == 0) {
            vm.expectRevert(bytes("empty"));
            q.$pushPop(v);
            return;
        }
        $T want = extremePlus(v);
        assertEq(q.$pushPop(v), want);
        model.push(v);
        _erase(want);$h_pushes_inc
    }
"""

GYM = """contract GymTest is Test {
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
        for (uint256 i = 1; i < n; i++) {
            uint256 p = (i - 1) / 2;
$heap_check
        }
        if (n > 0) {
            assertEq(q.$peek(), h.extreme());
            assertEq(q.$at(0), q.$peek());
        }$pushes_check
    }

    function invariant_matchesModel() public view {
        _check();
    }

    function invariant_heapProperty() public view {
        uint256 n = q.$size();
        assertLe(n, $cap);
        for (uint256 i = 1; i < n; i++) {
            uint256 p = (i - 1) / 2;
$heap_check
        }
    }

    function test_popOrderIsSorted() public {
        $T[7] memory seq = [$seq7];
        for (uint256 i = 0; i < 7; i++) {
            assertTrue(q.$push(seq[i]));
        }
        $T[7] memory want = [$want7];
        for (uint256 i = 0; i < 7; i++) {
            assertEq(q.$pop(), want[i]);
        }
        assertEq(q.$size(), 0);
    }

    function test_heapPropertyHolds() public {
        for (uint256 i = 0; i < $cap; i++) {
            assertTrue(q.$push($T(i * 2 + 1)));
        }
        assertTrue(q.isFull());
        uint256 n = q.$size();
        for (uint256 i = 1; i < n; i++) {
            uint256 p = (i - 1) / 2;
$heap_check
        }
        assertEq(q.$peek(), $T($rootv));
    }

    function test_fullPolicy() public {
        for (uint256 i = 0; i < $cap; i++) {
            assertTrue(q.$push($T(i + 1)));
        }
        assertTrue(q.isFull());
$full_unit
        assertEq(q.$size(), $cap);
    }

    function test_emptyReverts() public {
        vm.expectRevert(bytes("empty"));
        q.$pop();
        vm.expectRevert(bytes("empty"));
        q.$peek();
        vm.expectRevert(bytes("index"));
        q.$at(0);
    }

    function test_duplicatesAllowed() public {
        assertTrue(q.$push($T(7)));
        assertTrue(q.$push($T(7)));
        assertTrue(q.$push($T(7)));
        assertEq(q.$size(), 3);
        for (uint256 i = 0; i < 3; i++) {
            assertEq(q.$pop(), $T(7));
        }
        assertEq(q.$size(), 0);
    }

    function test_interleaved() public {
$interleaved
    }
$extra_tests
    function test_handlerSequenceMatchesModel() public {
        for (uint256 i = 0; i < 10; i++) {
            h.push(i * 7 + 3);
            h.push(i * 3 + 1);
            h.pop();
            h.push(i * 5 + 2);
            h.pop();
        }
        _check();
    }
}
"""

REPLACE_TEST = """
    function test_replaceTop() public {
        $T[3] memory seq = [$T(4), $T(9), $T(2)];
        for (uint256 i = 0; i < 3; i++) {
            q.$push(seq[i]);
        }
        assertEq(q.$replaceTop($T($rv)), $T($r_exp));
        assertEq(q.$peek(), $T($r_peak));
        assertEq(q.$size(), 3);
    }
"""

PUSHPOP_TEST = """
    function test_pushPop() public {
        $T[3] memory seq = [$T(4), $T(9), $T(2)];
        for (uint256 i = 0; i < 3; i++) {
            q.$push(seq[i]);
        }
        assertEq(q.$pushPop($T($small)), $T($pp1));
        assertEq(q.$pushPop($T($mid)), $T($pp2));
        assertEq(q.$size(), 3);
        assertEq(q.$peek(), $T($pp_peak));
    }
"""


def _extreme(vals, is_min):
    return min(vals) if is_min else max(vals)


def _take(vals, is_min):
    """Return (extreme, remaining) after removing one occurrence."""
    e = _extreme(vals, is_min)
    rest = list(vals)
    rest.remove(e)
    return e, rest


@register
class MinHeap(Family):
    name = "min_heap"

    def render(self, rng):
        is_min = rng.random() < 0.5
        order = "min" if is_min else "max"
        cap = rng.randint(8, 16)
        full = pick(rng, ["revert", "reject"])
        T = pick(rng, TYPES)
        replace = rng.random() < 0.45
        pushpop = rng.random() < 0.45
        pushes = rng.random() < 0.5
        frange = 40
        n = dict(C=pick(rng, NAMES), push=pick(rng, PUSH), pop=pick(rng, POP), peek=pick(rng, PEEK),
                 at=pick(rng, AT), size=pick(rng, SIZE), T=T, cap=str(cap), range=str(frange))
        if replace:
            n["replaceTop"] = pick(rng, REPLACE)
        if pushpop:
            n["pushPop"] = pick(rng, PUSHPOP)
        if pushes:
            n["pushes"] = pick(rng, PUSHES)
        acts = [n["push"]] + ([n["replaceTop"]] if replace else []) + ([n["pushPop"]] if pushpop else [])
        n.update(title=n["C"], cmp=CMP[order], cmp_doc=CMP_DOC[order], order_doc=ORDER_DOC[order],
                 full_doc=FULL_DOC[full], full_branch=FULL_BRANCH[full],
                 pushes_state="\n    uint256 public %s;" % n["pushes"] if pushes else "",
                 pushes_inc="\n        %s += 1;" % n["pushes"] if pushes else "",
                 push_doc=(" %s counts every value accepted for storage (by %s)." %
                           (n["pushes"], ", ".join(acts))) if pushes else "",
                 replace_doc=(" %s(v) overwrites the top with v, sifts it down and returns the value it "
                              "displaced; it reverts with \"empty\" when the heap is empty." % n["replaceTop"])
                 if replace else "",
                 up_doc=("while it is smaller than its parent" if is_min
                         else "while it is larger than its parent"),
                 pushpop_doc=(" %s(v) inserts v and then removes and returns the top of the resulting heap, "
                              "so %s() does not change." % (n["pushPop"], n["size"])) if pushpop else "")
        src = fill(BODY, **n,
                   replace_fn=fill(REPLACE_FN, **n) if replace else "",
                   pushpop_fn=fill(PUSHPOP_FN, **n) if pushpop else "")

        # --- reference suite -------------------------------------------------
        heap_check = fill("            assertLe(q.$at(p), q.$at(i));" if is_min
                          else "            assertGe(q.$at(p), q.$at(i));", **n)
        h_pushes_inc = "\n        pushes += 1;" if pushes else ""
        n.update(h_pushes_state="\n    uint256 public pushes;" if pushes else "",
                 h_pushes_inc=h_pushes_inc, rootv=str(1 if is_min else 2 * cap - 1))
        extra_handler = ""
        if replace:
            extra_handler += fill(HANDLER_REPLACE, **n)
        if pushpop:
            extra_handler += fill(HANDLER_PUSHPOP, **n)
        handler = fill(HANDLER, **n, h_full=fill(H_FULL[full], **n), extra=extra_handler)

        seq7 = [9, 4, 12, 1, 7, 3, 15]
        want7 = sorted(seq7, reverse=not is_min)
        cur, lines = [], []
        for op, val in [("push", 5), ("push", 3), ("push", 9), ("pop", None),
                        ("push", 8), ("push", 1), ("pop", None)]:
            if op == "push":
                cur.append(val)
                lines.append("        q.%s(%s(%d));" % (n["push"], T, val))
            else:
                e, cur = _take(cur, is_min)
                lines.append("        assertEq(q.%s(), %s(%d));" % (n["pop"], T, e))
        while cur:
            e, cur = _take(cur, is_min)
            lines.append("        assertEq(q.%s(), %s(%d));" % (n["pop"], T, e))
        lines.append("        assertEq(q.%s(), 0);" % n["size"])
        interleaved = "\n".join(lines)

        extra_tests = ""
        if replace:
            base = [4, 9, 2]
            top, rest = _take(base, is_min)
            rv = 0
            after = rest + [rv]
            n.update(rv=str(rv), r_exp=str(top), r_peak=str(_extreme(after, is_min)))
            extra_tests += fill(REPLACE_TEST, **n)
        if pushpop:
            base = [4, 9, 2]
            small, mid = 0, 6
            pp1, rest = _take(base + [small], is_min)
            pp2, rest2 = _take(rest + [mid], is_min)
            n.update(small=str(small), mid=str(mid), pp1=str(pp1), pp2=str(pp2),
                     pp_peak=str(_extreme(rest2, is_min)))
            extra_tests += fill(PUSHPOP_TEST, **n)

        gym = fill(GYM, **n, heap_check=heap_check,
                   seq7=", ".join("%s(%d)" % (T, v) for v in seq7),
                   want7=", ".join("%s(%d)" % (T, v) for v in want7),
                   interleaved=interleaved, full_unit=fill(FULL_UNIT[full], **n),
                   pushes_check="\n        assertEq(q.%s(), h.pushes());" % n["pushes"] if pushes else "",
                   extra_tests=extra_tests)
        ref = fill(TEST_HEADER, file=f"{n['C']}.sol") + handler + "\n" + gym
        spec = ""
        return n["C"], HEADER + src, ref, spec, {
            "order": order, "cap": cap, "full": full, "type": T,
            "replaceTop": replace, "pushPop": pushpop, "pushes": pushes}
