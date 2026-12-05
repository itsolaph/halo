"""Piecewise-constant map over half-open integer ranges."""

from __future__ import annotations

from .. import HEADER, TEST_HEADER, Family, fill, pick, register

NAMES = ["IntervalMap", "RangeBook", "SpanStore", "RangeIndex", "CoverMap", "BandLedger", "SliceTable"]
STRUCTS = ["Span", "Range", "Band", "Segment"]
INSERT = ["insert", "setRange", "cover", "assign"]
REMOVE = ["remove", "erase", "clearRange", "dropRange"]
LOOKUP = ["valueAt", "lookup", "valueOf", "at"]
METADATA = ["spanCount", "rangeCount", "bandCount"]

CONTRACT = """/// @title $title
/// @notice Piecewise-constant map over the half-open integer ranges of [0, $limit). Ranges never overlap and are
/// kept in ascending order; a point is either uncovered or mapped to a positive value.
/// @dev $insert_doc$miss_doc$merge_doc Values must be positive, so 0 always means "not covered".
///
/// Every check runs in this order: range ("range"), bounds ("bounds"), value ("value")$overlap_doc.
contract $C {
    struct $S {
        $coord start;
        $coord end;
        uint256 value;
    }

    $coord public constant LIMIT = $limit;
    $S[] private _spans;

    event Assigned($coord start, $coord end, uint256 value);
    event Erased($coord start, $coord end);

    function $insert($coord start, $coord end, uint256 value) external {
        require(start < end, "range");
        require(end <= LIMIT, "bounds");
        require(value > 0, "value");$overlap_require
        _write(start, end, value);
        emit Assigned(start, end, value);
    }
$clash_fn
    function $remove($coord start, $coord end) external {
        require(start < end, "range");
        require(end <= LIMIT, "bounds");
        require(_covered(start, end), "empty");
        _clear(start, end);
        emit Erased(start, end);
    }

    function $lookup($coord point) external view returns (uint256) {
        (bool found, uint256 value) = _find(point);
        if (!found) {$miss_body
        }
        return value;
    }

    function $count() external view returns (uint256) {
        return _spans.length;
    }

    function spanAt(uint256 index) external view returns ($coord, $coord, uint256) {
        require(index < _spans.length, "index");
        $S memory sp = _spans[index];
        return (sp.start, sp.end, sp.value);
    }

    function coveredLength() external view returns (uint256) {
        uint256 total;
        for (uint256 i = 0; i < _spans.length; i++) {
            total += _spans[i].end - _spans[i].start;
        }
        return total;
    }

    function _find($coord point) internal view returns (bool, uint256) {
        for (uint256 i = 0; i < _spans.length; i++) {
            $S memory sp = _spans[i];
            if (point >= sp.start && point < sp.end) {
                return (true, sp.value);
            }
        }
        return (false, 0);
    }

    function _covered($coord start, $coord end) internal view returns (bool) {
        for ($coord p = start; p < end; p++) {
            (bool found, ) = _find(p);
            if (!found) return false;
        }
        return true;
    }

    function _write($coord start, $coord end, uint256 value) internal {
        $S[] memory out = new $S[](2 * _spans.length + 1);
        uint256 n;
        for (uint256 i = 0; i < _spans.length; i++) {
            $S memory sp = _spans[i];
            if (sp.end <= start) out[n++] = sp;
            else if (sp.start < start) out[n++] = $S(sp.start, start, sp.value);
        }
        out[n++] = $S(start, end, value);
        for (uint256 i = 0; i < _spans.length; i++) {
            $S memory sp = _spans[i];
            if (sp.start >= end) out[n++] = sp;
            else if (sp.end > end) out[n++] = $S(end, sp.end, sp.value);
        }
        _reload(out, n);
    }

    function _clear($coord start, $coord end) internal {
        $S[] memory out = new $S[](2 * _spans.length + 1);
        uint256 n;
        for (uint256 i = 0; i < _spans.length; i++) {
            $S memory sp = _spans[i];
            if (sp.end <= start) out[n++] = sp;
            else if (sp.start < start) out[n++] = $S(sp.start, start, sp.value);
        }
        for (uint256 i = 0; i < _spans.length; i++) {
            $S memory sp = _spans[i];
            if (sp.start >= end) out[n++] = sp;
            else if (sp.end > end) out[n++] = $S(end, sp.end, sp.value);
        }
        _reload(out, n);
    }

    function _reload($S[] memory out, uint256 n) internal {
        delete _spans;
        for (uint256 i = 0; i < n; i++) {
            _push(out[i]);
        }
    }

    function _push($S memory sp) internal {
$push_body
    }
}
"""

CLASH_FN = """
    function _clash($coord start, $coord end) internal view returns (bool) {
        for (uint256 i = 0; i < _spans.length; i++) {
            $S memory sp = _spans[i];
            if (sp.start < end && start < sp.end) {
                return true;
            }
        }
        return false;
    }
"""

PUSH_MERGE = """        if (_spans.length > 0) {
            $S storage last = _spans[_spans.length - 1];
            if (last.end == sp.start && last.value == sp.value) {
                last.end = sp.end;
                return;
            }
        }
        _spans.push(sp);"""

PUSH_PLAIN = "        _spans.push(sp);"

HANDLER = """contract Handler is Test {
    $C public e;
    $coord public constant LIMIT = $limit;
    uint256[$limit] internal vals;
    uint256 public coveredCount;

    constructor() {
        e = new $C();
    }

    function modelAt($coord p) external view returns (uint256) {
        return vals[p];
    }

    function spanCountOf() external view returns (uint256) {
        return e.$count();
    }

    function $insert($coord a, $coord b, uint256 v) external {
        $coord start = $coord(bound(a, 0, LIMIT));
        $coord end = $coord(bound(b, 0, LIMIT + 1));
        uint256 value = bound(v, 0, 3);
        if (!(start < end)) {
            vm.expectRevert(bytes("range"));
            e.$insert(start, end, value);
            return;
        }
        if (end > LIMIT) {
            vm.expectRevert(bytes("bounds"));
            e.$insert(start, end, value);
            return;
        }
        if (value == 0) {
            vm.expectRevert(bytes("value"));
            e.$insert(start, end, value);
            return;
        }$clash_branch
        e.$insert(start, end, value);
        for ($coord p = start; p < end; p++) {
            if (vals[p] == 0) coveredCount += 1;
            vals[p] = value;
        }
    }

    function $remove($coord a, $coord b) external {
        $coord start = $coord(bound(a, 0, LIMIT));
        $coord end = $coord(bound(b, 0, LIMIT + 1));
        if (!(start < end)) {
            vm.expectRevert(bytes("range"));
            e.$remove(start, end);
            return;
        }
        if (end > LIMIT) {
            vm.expectRevert(bytes("bounds"));
            e.$remove(start, end);
            return;
        }
        for ($coord p = start; p < end; p++) {
            if (vals[p] == 0) {
                vm.expectRevert(bytes("empty"));
                e.$remove(start, end);
                return;
            }
        }
        e.$remove(start, end);
        for ($coord p = start; p < end; p++) {
            vals[p] = 0;
            coveredCount -= 1;
        }
    }

    function $lookup($coord p) external view returns (uint256) {
        return e.$lookup(p);
    }
}
"""

CLASH_BRANCH = """
        bool clash;
        for ($coord p = start; p < end; p++) {
            if (vals[p] != 0) clash = true;
        }
        if (clash) {
            vm.expectRevert(bytes("overlap"));
            e.$insert(start, end, value);
            return;
        }"""

GYM = """contract GymTest is Test {
    Handler h;
    $C e;

    function setUp() public {
        h = new Handler();
        e = h.e();
        targetContract(address(h));
    }

    function _expectMiss($coord p) internal {
        $miss_check
    }

    function _checkSpans() internal view {
        uint256 n = e.$count();
        $coord prevEnd;
        uint256 prevValue;
        for (uint256 i = 0; i < n; i++) {
            ($coord s, $coord en, uint256 v) = e.spanAt(i);
            assertLt(s, en);
            assertGe(s, prevEnd);
            assertLe(en, $limit);
            assertGt(v, 0);
            for ($coord p = s; p < en; p++) {
                assertEq(h.modelAt(p), v);
            }$merge_assert
            prevEnd = en;
            prevValue = v;
        }
    }

    function _check() internal {
        assertEq(uint256(e.LIMIT()), uint256($limit));
        assertEq(e.coveredLength(), h.coveredCount());
        for ($coord p = 0; p < $limit; p++) {
            uint256 m = h.modelAt(p);
            if (m == 0) {
                _expectMiss(p);
            } else {
                assertEq(e.$lookup(p), m);
            }
        }
        _checkSpans();
    }

    function invariant_matchesModel() public {
        _check();
    }

    function invariant_spansAreOrdered() public view {
        uint256 n = e.$count();
        $coord prevEnd;
        for (uint256 i = 0; i < n; i++) {
            ($coord s, $coord en, ) = e.spanAt(i);
            assertGe(s, prevEnd);
            prevEnd = en;
        }
    }

    function test_insertAndLookup() public {
        e.$insert(2, 5, 7);
        e.$insert(5, 9, 8);
        assertEq(e.coveredLength(), 7);
        assertEq(e.$lookup(2), 7);
        assertEq(e.$lookup(4), 7);
        assertEq(e.$lookup(5), 8);
        assertEq(e.$lookup(8), 8);
        _expectMiss(1);
        _expectMiss(9);
        assertEq(e.$count(), 2);
        ($coord s0, $coord e0, uint256 v0) = e.spanAt(0);
        assertEq(uint256(s0), 2);
        assertEq(uint256(e0), 5);
        assertEq(v0, 7);
    }

    function test_badArguments() public {
        vm.expectRevert(bytes("range"));
        e.$insert(4, 4, 1);
        vm.expectRevert(bytes("range"));
        e.$insert(5, 3, 1);
        vm.expectRevert(bytes("bounds"));
        e.$insert(1, $limit + 1, 1);
        vm.expectRevert(bytes("value"));
        e.$insert(1, 3, 0);
        vm.expectRevert(bytes("range"));
        e.$remove(3, 3);
        vm.expectRevert(bytes("bounds"));
        e.$remove(0, $limit + 1);
        vm.expectRevert(bytes("index"));
        e.spanAt(0);
    }

    function test_removeRequiresCover() public {
        vm.expectRevert(bytes("empty"));
        e.$remove(0, 2);
        e.$insert(3, 6, 4);
        vm.expectRevert(bytes("empty"));
        e.$remove(2, 4);
        vm.expectRevert(bytes("empty"));
        e.$remove(5, 8);
        e.$remove(3, 6);
        assertEq(e.coveredLength(), 0);
        assertEq(e.$count(), 0);
        _expectMiss(3);
        _expectMiss(5);
    }

    function test_removeSplitsRange() public {
        e.$insert(0, 6, 3);
        e.$remove(2, 4);
        assertEq(e.coveredLength(), 4);
        assertEq(e.$count(), 2);
        ($coord s0, $coord e0, uint256 v0) = e.spanAt(0);
        assertEq(uint256(s0), 0);
        assertEq(uint256(e0), 2);
        assertEq(v0, 3);
        ($coord s1, $coord e1, uint256 v1) = e.spanAt(1);
        assertEq(uint256(s1), 4);
        assertEq(uint256(e1), 6);
        assertEq(v1, 3);
        assertEq(e.$lookup(1), 3);
        assertEq(e.$lookup(4), 3);
        _expectMiss(2);
        _expectMiss(3);
    }
$overlap_test$merge_test$fuzz_tests}
"""

OVERLAP_STRICT_TEST = """
    function test_overlapReverts() public {
        e.$insert(1, 5, 2);
        vm.expectRevert(bytes("overlap"));
        e.$insert(4, 6, 3);
        vm.expectRevert(bytes("overlap"));
        e.$insert(0, 2, 3);
        vm.expectRevert(bytes("overlap"));
        e.$insert(1, 5, 2);
        assertEq(e.coveredLength(), 4);
        assertEq(e.$count(), 1);
    }
"""

OVERLAP_CARVE_TEST = """
    function test_overlapOverwrites() public {
        e.$insert($limit - 6, $limit - 2, 2);
        e.$insert($limit - 5, $limit - 4, 3);
        assertEq(e.coveredLength(), 4);
        assertEq(e.$lookup($limit - 6), 2);
        assertEq(e.$lookup($limit - 5), 3);
        assertEq(e.$lookup($limit - 4), 2);
        assertEq(e.$lookup($limit - 3), 2);
        assertEq(e.$count(), 3);
    }

    function test_overlapEdgeExtends() public {
        e.$insert(10, 20, 5);
        e.$insert(8, 12, 6);
        assertEq(e.coveredLength(), 12);
        assertEq(e.$lookup(8), 6);
        assertEq(e.$lookup(11), 6);
        assertEq(e.$lookup(12), 5);
        assertEq(e.$lookup(19), 5);
        _expectMiss(20);
    }
"""

MERGE_TEST = """
    function test_adjacentMerge() public {
        e.$insert(0, 2, 4);
        e.$insert(2, 4, 4);
        assertEq(e.coveredLength(), 4);
        assertEq(e.$count(), $merge_count);
        e.$insert(4, 7, 5);
        assertEq(e.$count(), $merge_count + 1);
    }
"""

FUZZ_BASE = """
    function testFuzz_singleInsert(uint32 a, uint32 b, uint256 v) public {
        $coord s = $coord(bound(a, 0, $limit - 1));
        $coord en = $coord(bound(b, s + 1, $limit));
        uint256 value = bound(v, 1, 3);
        e.$insert(s, en, value);
        assertEq(e.coveredLength(), uint256(en - s));
        assertEq(e.$count(), 1);
        for ($coord p = 0; p < $limit; p++) {
            if (p >= s && p < en) assertEq(e.$lookup(p), value);
            else _expectMiss(p);
        }
    }
"""

FUZZ_CARVE = """
    function testFuzz_lastWriteWins(uint32 a, uint32 b, uint32 c, uint32 d, uint256 v1, uint256 v2) public {
        $coord s1 = $coord(bound(a, 0, $limit - 1));
        $coord e1 = $coord(bound(b, s1 + 1, $limit));
        $coord s2 = $coord(bound(c, 0, $limit - 1));
        $coord e2 = $coord(bound(d, s2 + 1, $limit));
        uint256 w1 = bound(v1, 1, 2);
        uint256 w2 = 2 + bound(v2, 0, 1);
        e.$insert(s1, e1, w1);
        e.$insert(s2, e2, w2);
        for ($coord p = 0; p < $limit; p++) {
            if (p >= s2 && p < e2) assertEq(e.$lookup(p), w2);
            else if (p >= s1 && p < e1) assertEq(e.$lookup(p), w1);
            else _expectMiss(p);
        }
        uint256 unionLen;
        for ($coord p = 0; p < $limit; p++) {
            if ((p >= s1 && p < e1) || (p >= s2 && p < e2)) unionLen += 1;
        }
        assertEq(e.coveredLength(), unionLen);
    }
"""


@register
class IntervalMap(Family):
    name = "interval_map"

    def render(self, rng):
        limit = pick(rng, [24, 32, 40, 48, 64])
        coord = pick(rng, ["uint32", "uint64"])
        strict = rng.random() < 0.45
        merge = rng.random() < 0.5
        zero_miss = rng.random() < 0.5
        n = dict(C=pick(rng, NAMES), S=pick(rng, STRUCTS), insert=pick(rng, INSERT),
                 remove=pick(rng, REMOVE), lookup=pick(rng, LOOKUP), count=pick(rng, METADATA),
                 coord=coord, limit=str(limit))
        miss_check = ("assertEq(e.%s(p), 0);" % n["lookup"] if zero_miss
                      else "try e.%s(p) returns (uint256) { fail(\"expected a revert\"); } catch {}" % n["lookup"])
        insert_doc = ("An insert that overlaps a covered point reverts with \"overlap\"."
                      if strict else
                      "An insert overwrites every covered point in its range; uncovered points outside the "
                      "written range keep their values.")
        src = fill(CONTRACT, **n,
                   title=n["C"],
                   insert_doc=insert_doc + " ",
                   miss_doc=("Reading an uncovered point returns 0." if zero_miss
                             else "Reading an uncovered point reverts with \"empty\"."),
                   merge_doc=(" Adjacent ranges that end up with the same value are merged into one."
                              if merge else " Adjacent ranges are kept apart even when their values match."),
                   overlap_doc=" and clash (\"overlap\")" if strict else "",
                   overlap_require='\n        require(!_clash(start, end), "overlap");' if strict else "",
                   clash_fn=fill(CLASH_FN, **n) if strict else "",
                   miss_body="return 0;" if zero_miss else '\n            revert("empty");',
                   push_body=PUSH_MERGE.replace("$S", n["S"]) if merge else PUSH_PLAIN)
        handler = fill(HANDLER, **n, clash_branch=fill(CLASH_BRANCH, **n) if strict else "")
        merge_assert = "\n            assertTrue(s != prevEnd || v != prevValue);" if merge else ""
        merge_count = 1 if merge else 2
        gym = fill(GYM, **n,
                   miss_check=miss_check, merge_assert=merge_assert,
                   merge_count=str(merge_count),
                   overlap_test=fill(OVERLAP_STRICT_TEST, **n) if strict else fill(OVERLAP_CARVE_TEST, **n),
                   merge_test=fill(MERGE_TEST, merge_count=str(merge_count), **n),
                   fuzz_tests=fill(FUZZ_BASE, **n) + ("" if strict else fill(FUZZ_CARVE, **n)))
        ref = fill(TEST_HEADER, file=f"{n['C']}.sol") + gym + handler
        spec = ("Piecewise-constant interval map over [0,%d) with %s coordinates, %s overlap policy, "
                "%s merging and %s misses."
                % (limit, coord, "reverting" if strict else "overwriting", "adjacent" if merge else "no",
                   "zero" if zero_miss else "reverting"))
        return n["C"], HEADER + src, ref, spec, {
            "limit": limit, "coord": coord, "strict_overlap": strict, "merge_adjacent": merge,
            "zero_on_miss": zero_miss,
        }
