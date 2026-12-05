"""Set of unique values kept sorted inside a single storage array."""

from __future__ import annotations

from .. import HEADER, TEST_HEADER, Family, fill, pick, register

NAMES = ["SortedSet", "OrderedSet", "RankTable", "SequencedSet", "OrderedUintSet",
         "TierList", "RankedSet", "SortedBucket"]
INSERT = ["insert", "add", "put", "include", "record"]
REMOVE = ["remove", "drop", "evict", "erase", "discard"]
CONTAINS = ["contains", "has", "includes", "member"]
AT = ["at", "get", "itemAt", "valueAt"]
INDEXOF = ["indexOf", "positionOf", "slotOf", "locate"]
SIZE = ["size", "length", "count", "cardinality"]
MIN = ["min", "minimum", "least"]
MAX = ["max", "maximum", "greatest"]
RANK = ["rank", "countBelow", "lessThan", "below"]
TYPES = ["uint32", "uint64", "uint128", "uint256"]

ORDER_DOC = {
    "asc": "in ascending order (smallest first)",
    "desc": "in descending order (largest first)",
}

DUP_DOC = {
    "revert": 'Inserting a value that is already present reverts with "exists".',
    "noop": "Inserting a value that is already present stores nothing and returns false.",
}

FULL_DOC = {
    "revert": 'Inserting a value that is not present into a full set reverts with "full".',
    "false": "Inserting a value that is not present into a full set stores nothing and returns false.",
}

MISS_DOC = {
    "revert": 'Removing a value that is absent reverts with "missing".',
    "false": "Removing a value that is absent stores nothing and returns false.",
}

BODY = """/// @title $title
/// @notice Unique set of at most CAPACITY = $cap values kept $order_doc inside one storage array.
/// @dev $insert(v) finds the first slot whose value is not $ltc than v and stores v there, shifting the
/// rest along, so the array is always sorted and has no gaps. $dup_doc $full_doc
/// $remove(v) shifts the tail left and shrinks the array by one. $miss_doc $at(i) reverts with "index"
/// for i >= $size(); $indexOf(v) reverts with "missing" when v is absent; $min() and $max() revert with
/// "empty" when the set is empty.$rank_doc
contract $C {
    uint256 public constant CAPACITY = $cap;
    $T[] private _items;

    function $insert($T v) external returns (bool) {
        uint256 n = _items.length;
        uint256 i = 0;
        while (i < n && _items[i] $lt v) {
            i += 1;
        }
        if (i < n && _items[i] == v) {
$dup_branch
        }
        if (n == CAPACITY) {
$full_branch
        }
        _items.push(v);
        for (uint256 j = n; j > i; j--) {
            _items[j] = _items[j - 1];
        }
        _items[i] = v;
        return true;
    }

    function $remove($T v) external returns (bool) {
        uint256 n = _items.length;
        uint256 i = 0;
        while (i < n && _items[i] != v) {
            i += 1;
        }
        if (i == n) {
$miss_branch
        }
        for (uint256 j = i; j + 1 < n; j++) {
            _items[j] = _items[j + 1];
        }
        _items.pop();
        return true;
    }

    function $contains($T v) external view returns (bool) {
        uint256 n = _items.length;
        for (uint256 i = 0; i < n; i++) {
            if (_items[i] == v) return true;
        }
        return false;
    }

    function $at(uint256 i) external view returns ($T) {
        require(i < _items.length, "index");
        return _items[i];
    }

    function $indexOf($T v) external view returns (uint256) {
        uint256 n = _items.length;
        for (uint256 i = 0; i < n; i++) {
            if (_items[i] == v) return i;
        }
        revert("missing");
    }

    function $min() external view returns ($T) {
        require(_items.length > 0, "empty");
        return _items[$min_pos];
    }

    function $max() external view returns ($T) {
        require(_items.length > 0, "empty");
        return _items[$max_pos];
    }
$rank_fn
    function $size() external view returns (uint256) {
        return _items.length;
    }

    function isFull() external view returns (bool) {
        return _items.length == CAPACITY;
    }
}
"""

RANK_FN = """
    function $rank($T v) external view returns (uint256 c) {
        uint256 n = _items.length;
        for (uint256 i = 0; i < n; i++) {
            if (_items[i] < v) c += 1;
        }
    }
"""

DUP_BRANCH = {
    "revert": '            revert("exists");',
    "noop": "            return false;",
}
FULL_BRANCH = {
    "revert": '            revert("full");',
    "false": "            return false;",
}
MISS_BRANCH = {
    "revert": '            revert("missing");',
    "false": "            return false;",
}

HANDLER = """contract Handler is Test {
    $C public q;
    $T[] internal model;

    constructor() {
        q = new $C();
    }

    function insert(uint256 raw) external {
        $T v = $T(bound(raw, 0, $range));
        bool dup = _find(v);
        bool full = model.length == $cap;
        if (dup) {
$h_dup
        }
        if (full) {
$h_full
        }
        assertTrue(q.$insert(v));
        model.push(v);
    }

    function remove(uint256 raw) external {
        $T v = $T(bound(raw, 0, $range));
        if (!_find(v)) {
$h_miss
        }
        assertTrue(q.$remove(v));
        _erase(v);
    }

    function removeAt(uint256 raw) external {
        if (model.length == 0) return;
        $T v = model[bound(raw, 0, model.length - 1)];
        assertTrue(q.$remove(v));
        _erase(v);
    }

    function len() external view returns (uint256) {
        return model.length;
    }

    function item(uint256 i) external view returns ($T) {
        return model[i];
    }

    function _find($T v) internal view returns (bool) {
        for (uint256 i = 0; i < model.length; i++) {
            if (model[i] == v) return true;
        }
        return false;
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
}
"""

H_DUP = {
    "revert": '            vm.expectRevert(bytes("exists"));\n            q.$insert(v);\n            return;',
    "noop": "            assertFalse(q.$insert(v));\n            return;",
}
H_FULL = {
    "revert": '            vm.expectRevert(bytes("full"));\n            q.$insert(v);\n            return;',
    "false": "            assertFalse(q.$insert(v));\n            return;",
}
H_MISS = {
    "revert": '            vm.expectRevert(bytes("missing"));\n            q.$remove(v);\n            return;',
    "false": "            assertFalse(q.$remove(v));\n            return;",
}

GYM = """contract GymTest is Test {
    Handler h;
    $C q;

    function setUp() public {
        h = new Handler();
        q = h.q();
        targetContract(address(h));
    }

    function _sort($T[] memory a) internal pure {
        for (uint256 i = 1; i < a.length; i++) {
            $T x = a[i];
            uint256 j = i;
            while (j > 0 && a[j - 1] $gt x) {
                a[j] = a[j - 1];
                j -= 1;
            }
            a[j] = x;
        }
    }

    function _check() internal view {
        uint256 n = h.len();
        assertEq(q.$size(), n);
        assertEq(q.isFull(), n == $cap);
        $T[] memory vals = new $T[](n);
        for (uint256 i = 0; i < n; i++) {
            vals[i] = h.item(i);
        }
        _sort(vals);
        for (uint256 i = 0; i < n; i++) {
            assertEq(q.$at(i), vals[i]);
            assertTrue(q.$contains(vals[i]));
            assertEq(q.$indexOf(vals[i]), i);
        }$rank_check
        assertFalse(q.$contains($T($range + 3)));
        if (n > 0) {
$minmax_check
        }
    }

    function invariant_matchesModel() public view {
        _check();
    }

    function invariant_bounds() public view {
        uint256 n = q.$size();
        assertLe(n, $cap);
        try q.$at(n) returns ($T) {
            revert("at past the end");
        } catch {}
    }

    function test_keepsOrder() public {
        $T[5] memory seq = [$seq_in];
        for (uint256 i = 0; i < 5; i++) {
            assertTrue(q.$insert(seq[i]));
        }
        $T[5] memory want = [$seq_want];
        for (uint256 i = 0; i < 5; i++) {
            assertEq(q.$at(i), want[i]);
        }
        assertEq(q.$size(), 5);
    }

    function test_removeKeepsOrder() public {
        $T[5] memory seq = [$seq_in];
        for (uint256 i = 0; i < 5; i++) {
            q.$insert(seq[i]);
        }
        assertTrue(q.$remove($rm_val));
        $T[4] memory want = [$rm_want];
        for (uint256 i = 0; i < 4; i++) {
            assertEq(q.$at(i), want[i]);
        }
        assertEq(q.$size(), 4);
    }

    function test_duplicatePolicy() public {
        assertTrue(q.$insert($T($dup_val)));
        $dup_unit
    }

    function test_fullPolicy() public {
        for (uint256 i = 0; i < $cap; i++) {
            assertTrue(q.$insert($T(i + 1)));
        }
        assertTrue(q.isFull());
        for (uint256 i = 0; i < 2; i++) {
$full_unit
        }
        assertEq(q.$size(), $cap);
    }

    function test_missingRemove() public {
        assertTrue(q.$insert($T(2)));
        $miss_unit
        assertEq(q.$size(), 1);
    }

    function test_indexBounds() public {
        vm.expectRevert(bytes("index"));
        q.$at(0);
        q.$insert($T(4));
        vm.expectRevert(bytes("index"));
        q.$at(1);
        vm.expectRevert(bytes("missing"));
        q.$indexOf($T(5));
    }

    function test_emptyExtremes() public {
        vm.expectRevert(bytes("empty"));
        q.$min();
        vm.expectRevert(bytes("empty"));
        q.$max();
    }

    function test_containsAndIndex() public {
        $T[4] memory seq = [$seq_in4];
        for (uint256 i = 0; i < 4; i++) {
            q.$insert(seq[i]);
        }
        $T[4] memory want = [$seq_want4];
        for (uint256 i = 0; i < 4; i++) {
            assertTrue(q.$contains(want[i]));
            assertEq(q.$indexOf(want[i]), i);
        }
        assertFalse(q.$contains($T($range + 3)));
    }

    function test_handlerSequenceMatchesModel() public {
        for (uint256 i = 0; i < 12; i++) {
            h.insert(i * 3 + 1);
            h.insert(i * 5 + 2);
            if (i % 3 == 0) h.remove(i * 4);
            h.removeAt(i);
        }
        _check();
    }
}
"""

FULL_UNIT = {
    "revert": '            vm.expectRevert(bytes("full"));\n            q.$insert($T($cap + i + 1));',
    "false": "            assertFalse(q.$insert($T($cap + i + 1)));",
}
DUP_UNIT = {
    "revert": '        vm.expectRevert(bytes("exists"));\n        q.$insert($T($dup_val));\n        assertEq(q.$size(), 1);',
    "noop": "        assertFalse(q.$insert($T($dup_val)));\n        assertEq(q.$size(), 1);",
}
MISS_UNIT = {
    "revert": '        vm.expectRevert(bytes("missing"));\n        q.$remove($T($range + 3));',
    "false": "        assertFalse(q.$remove($T($range + 3)));",
}


@register
class SortedSet(Family):
    name = "sorted_set"

    def render(self, rng):
        asc = rng.random() < 0.5
        cap = rng.randint(5, 12)
        full = pick(rng, ["revert", "false"])
        dup = pick(rng, ["revert", "noop"])
        miss = pick(rng, ["revert", "false"])
        rank = rng.random() < 0.5
        T = pick(rng, TYPES)
        frange = 20
        n = dict(C=pick(rng, NAMES), insert=pick(rng, INSERT), remove=pick(rng, REMOVE),
                 contains=pick(rng, CONTAINS), at=pick(rng, AT),
                 **{"indexOf": pick(rng, INDEXOF)},
                 size=pick(rng, SIZE), min=pick(rng, MIN), max=pick(rng, MAX), rank=pick(rng, RANK),
                 T=T, cap=str(cap), range=str(frange))
        n.update(title=n["C"], lt="<" if asc else ">", ltc="smaller" if asc else "larger",
                 gt=">" if asc else "<", order_doc=ORDER_DOC["asc" if asc else "desc"],
                 dup_doc=DUP_DOC[dup], full_doc=FULL_DOC[full], miss_doc=MISS_DOC[miss],
                 min_pos="0" if asc else "_items.length - 1",
                 max_pos="_items.length - 1" if asc else "0",
                 rank_fn=fill(RANK_FN, **n) if rank else "",
                 rank_doc=(" %s(x) counts the stored values strictly smaller than x." % n["rank"]) if rank else "")
        src = fill(BODY, **n, dup_branch=DUP_BRANCH[dup], full_branch=FULL_BRANCH[full],
                   miss_branch=MISS_BRANCH[miss])

        seq = [3, 17, 8, 1, 12]
        want = sorted(seq, reverse=not asc)
        seq4 = [6, 2, 15, 9]
        want4 = sorted(seq4, reverse=not asc)
        rm_val = 8
        rm_want = sorted([v for v in seq if v != 8], reverse=not asc)
        dup_val = 5
        n["dup_val"] = str(dup_val)
        minmax = ("            assertEq(q.%s(), vals[0]);\n            assertEq(q.%s(), vals[n - 1]);"
                  % (n["min"], n["max"])) if asc else \
                 ("            assertEq(q.%s(), vals[n - 1]);\n            assertEq(q.%s(), vals[0]);"
                  % (n["min"], n["max"]))
        rank_check = ""
        if rank:
            rank_check = (
                "\n        $T[3] memory probes = [$T(0), $T(%d), $T(%d)];"
                "\n        for (uint256 p = 0; p < 3; p++) {"
                "\n            uint256 c = 0;"
                "\n            for (uint256 i = 0; i < n; i++) {"
                "\n                if (vals[i] < probes[p]) c += 1;"
                "\n            }"
                "\n            assertEq(q.$rank(probes[p]), c);"
                "\n        }" % (frange // 2, frange + 1))
            rank_check = fill(rank_check, **n)
        handler = fill(HANDLER, **n, h_dup=fill(H_DUP[dup], **n), h_full=fill(H_FULL[full], **n),
                       h_miss=fill(H_MISS[miss], **n))
        gym = fill(GYM, **n, rank_check=rank_check, minmax_check=minmax,
                   seq_in=", ".join("%s(%d)" % (T, v) for v in seq),
                   seq_want=", ".join("%s(%d)" % (T, v) for v in want),
                   seq_in4=", ".join("%s(%d)" % (T, v) for v in seq4),
                   seq_want4=", ".join("%s(%d)" % (T, v) for v in want4),
                   rm_val="%s(%d)" % (T, rm_val),
                   rm_want=", ".join("%s(%d)" % (T, v) for v in rm_want),
                   dup_unit=fill(DUP_UNIT[dup], **n), full_unit=fill(FULL_UNIT[full], **n),
                   miss_unit=fill(MISS_UNIT[miss], **n))
        ref = fill(TEST_HEADER, file=f"{n['C']}.sol") + handler + "\n" + gym
        spec = ""
        return n["C"], HEADER + src, ref, spec, {
            "order": "asc" if asc else "desc", "cap": cap, "full": full, "dup": dup,
            "missing": miss, "rank": rank, "type": T}
