"""Set of boolean flags packed into one or two uint256 words."""

from __future__ import annotations

from .. import HEADER, TEST_HEADER, Family, fill, pick, register

NAMES = ["FlagSet", "BitBoard", "PackedFlags", "BitMask", "SignalBank", "ToggleMap", "BitmapSet", "WordBits"]
GET = ["get", "has", "isSet", "bitOf", "holds"]
SET = ["set", "mark", "enable", "raise"]
CLEAR = ["clear", "unset", "reset", "drop"]
TOGGLE = ["toggle", "flip", "invert"]
SETTO = ["setTo", "assign", "write"]
COUNT = ["count", "popcount", "setCount", "total"]
MASK = ["mask", "word", "rawWord", "bits"]
FIRST = ["firstSet", "first", "lowest"]
NEXT = ["nextSet", "next", "nextFrom"]
SPAN = ["setRange", "fill", "setSpan"]

CONTRACT = """/// @title $title
$docs
contract $C {
    uint256 public constant CAP = $cap;
    uint256 public constant WORDS = $words;
$span_const$state

    function $get(uint256 i) public view returns (bool) {
        require(i < CAP, "range");
        return (_words[i >> 8] & (uint256(1) << (i & 255))) != 0;
    }

    function $mask(uint256 w) external view returns (uint256) {
        require(w < WORDS, "range");
        return _words[w];
    }

    function $set(uint256 i) external {
        _write(i, true);
    }

    function $clear(uint256 i) external {
        _write(i, false);
    }

    function $toggle(uint256 i) external {
        _write(i, !$get(i));
    }

    function $setTo(uint256 i, bool v) external {
        _write(i, v);
    }

$count_fn
    function _write(uint256 i, bool v) private {
        require(i < CAP, "range");
        uint256 w = i >> 8;
        uint256 m = uint256(1) << (i & 255);
        uint256 cur = _words[w];
$was
        if (v) {
            _words[w] = cur | m;
        } else {
            _words[w] = cur & ~m;
        }
$count_update
    }
$scan_fns$span_fn}
"""

COUNT_FN = {
    "counter": """    function $count() external view returns (uint256) {
        return _count;
    }
""",
    "computed": """    function $count() external view returns (uint256 n) {
        for (uint256 w = 0; w < WORDS; w++) {
            uint256 x = _words[w];
            for (uint256 b = 0; b < 256; b++) {
                n += (x >> b) & 1;
            }
        }
    }
""",
}

COUNT_UPDATE = """
        if (v != was) {
            if (v) {
                _count += 1;
            } else {
                _count -= 1;
            }
        }
"""

SCAN_FNS = """
    function $first() external view returns (uint256) {
        for (uint256 i = 0; i < CAP; i++) {
            if ($get(i)) {
                return i;
            }
        }
        revert("none");
    }

    function $next(uint256 from) external view returns (uint256) {
        require(from < CAP, "range");
        for (uint256 i = from; i < CAP; i++) {
            if ($get(i)) {
                return i;
            }
        }
        revert("none");
    }
"""

SPAN_FN = """
    function $span(uint256 from, uint256 len) external {
        require(len <= MAX_SPAN, "len");
        require(from <= CAP && len <= CAP - from, "range");
        for (uint256 i = 0; i < len; i++) {
            _write(from + i, true);
        }
    }
"""

REF = """contract Handler is Test {
    $C public s;
    bool[] internal model;
    uint256[] internal mwords;
    uint256 public modelCount;
    uint256 internal ops;

    constructor() {
        s = new $C();
        for (uint256 i = 0; i < $cap; i++) {
            model.push(false);
        }
        for (uint256 w = 0; w < $words; w++) {
            mwords.push(0);
        }
    }

    function _put(uint256 i, bool v) internal {
        if (model[i] == v) {
            return;
        }
        model[i] = v;
        uint256 w = i / 256;
        uint256 m = uint256(1) << (i % 256);
        if (v) {
            mwords[w] = mwords[w] | m;
            modelCount += 1;
        } else {
            mwords[w] = mwords[w] & ~m;
            modelCount -= 1;
        }
    }

    function wordAt(uint256 w) external view returns (uint256) {
        return mwords[w];
    }

    function bitAt(uint256 i) external view returns (bool) {
        return model[i];
    }
$scan_model
    function _audit() internal {
        assertEq(s.$count(), modelCount);
        for (uint256 w = 0; w < $words; w++) {
            assertEq(s.$mask(w), mwords[w]);
        }$scan_audit
    }

    function setFlag(uint256 i) external {
        i = i % ($cap + 4);
        if (i >= $cap) {
            vm.expectRevert(bytes("range"));
            s.$set(i);
            return;
        }
        s.$set(i);
        _put(i, true);
        _audit();
    }

    function clearFlag(uint256 i) external {
        i = i % ($cap + 4);
        if (i >= $cap) {
            vm.expectRevert(bytes("range"));
            s.$clear(i);
            return;
        }
        s.$clear(i);
        _put(i, false);
        _audit();
    }

    function toggleFlag(uint256 i) external {
        i = i % ($cap + 4);
        if (i >= $cap) {
            vm.expectRevert(bytes("range"));
            s.$toggle(i);
            return;
        }
        s.$toggle(i);
        _put(i, !model[i]);
        _audit();
    }

    function setToFlag(uint256 i, bool v) external {
        i = i % ($cap + 4);
        if (i >= $cap) {
            vm.expectRevert(bytes("range"));
            s.$setTo(i, v);
            return;
        }
        s.$setTo(i, v);
        _put(i, v);
        _audit();
    }
$span_handler}

contract GymTest is Test {
    Handler h;
    $C s;

    function setUp() public {
        h = new Handler();
        s = h.s();
        targetContract(address(h));
    }

    function invariant_matchesModel() public view {
        assertEq(s.$count(), h.modelCount());
        for (uint256 w = 0; w < $words; w++) {
            assertEq(s.$mask(w), h.wordAt(w));
        }
    }

    function invariant_bitReadsMatch() public view {
        uint256 n = h.modelCount();
        for (uint256 t = 0; t < 8; t++) {
            uint256 i = (t * 37 + n) % $cap;
            assertEq(s.$get(i), h.bitAt(i));
        }
        assertEq(s.$get(0), h.bitAt(0));
        assertEq(s.$get($capm1), h.bitAt($capm1));
    }

    function invariant_pastTheEndReverts() public {
        try s.$set($cap) {
            revert("set past the last flag");
        } catch {}
        try s.$clear($cap + 1) {
            revert("clear past the last flag");
        } catch {}
        try s.$toggle($cap + 2) {
            revert("toggle past the last flag");
        } catch {}
        try s.$get($cap) returns (bool) {
            revert("get past the last flag");
        } catch {}
    }

    function test_setClearToggle() public {
        h.setFlag(0);
        h.setFlag(3);
        h.setFlag($capm1);
        assertTrue(s.$get(0));
        assertTrue(s.$get(3));
        assertTrue(s.$get($capm1));
        assertEq(s.$count(), 3);
        h.clearFlag(3);
        assertFalse(s.$get(3));
        assertEq(s.$count(), 2);
        h.toggleFlag($capm1);
        assertFalse(s.$get($capm1));
        h.toggleFlag(1);
        assertTrue(s.$get(1));
        assertEq(s.$count(), 2);
    }

    function test_setToIsIdempotent() public {
        h.setToFlag(7, true);
        h.setToFlag(7, true);
        assertEq(s.$count(), 1);
        h.setToFlag(7, false);
        h.setToFlag(7, false);
        assertEq(s.$count(), 0);
        h.setToFlag(9, false);
        assertEq(s.$count(), 0);
    }

    function test_everyBit() public {
        uint256 step = $step;
        uint256 n = 0;
        for (uint256 i = 0; i < $cap; i += step) {
            h.setFlag(i);
            assertTrue(s.$get(i));
            n += 1;
        }
        assertEq(s.$count(), n);
        for (uint256 w = 0; w < $words; w++) {
            assertEq(s.$mask(w), h.wordAt(w));
        }
        for (uint256 i = 0; i < $cap; i += 2 * step) {
            h.clearFlag(i);
            n -= 1;
        }
        assertEq(s.$count(), n);
    }

    function test_boundsRevert() public {
        vm.expectRevert(bytes("range"));
        s.$set($cap);
        vm.expectRevert(bytes("range"));
        s.$clear($cap + 1);
        vm.expectRevert(bytes("range"));
        s.$toggle($cap + 2);
        vm.expectRevert(bytes("range"));
        s.$get($cap);
        vm.expectRevert(bytes("range"));
        s.$mask($words);
    }
$scan_test$span_test}
"""

SCAN_MODEL = """
    function _firstModel() internal view returns (bool, uint256) {
        for (uint256 i = 0; i < $cap; i++) {
            if (model[i]) {
                return (true, i);
            }
        }
        return (false, 0);
    }

    function _nextModel(uint256 from) internal view returns (bool, uint256) {
        for (uint256 i = from; i < $cap; i++) {
            if (model[i]) {
                return (true, i);
            }
        }
        return (false, 0);
    }
"""

SCAN_AUDIT = """
        ops += 1;
        if (ops % 8 == 0) {
            (bool f1, uint256 a1) = _firstModel();
            if (!f1) {
                try s.$first() returns (uint256) {
                    revert("first on an empty set");
                } catch {}
            } else {
                assertEq(s.$first(), a1);
            }
            uint256 from = (ops / 8) % $cap;
            (bool f2, uint256 a2) = _nextModel(from);
            if (!f2) {
                try s.$next(from) returns (uint256) {
                    revert("next past the last flag");
                } catch {}
            } else {
                assertEq(s.$next(from), a2);
            }
        }
"""

SCAN_TEST = """
    function test_scan() public {
        h.setFlag(2);
        h.setFlag(9);
        assertEq(s.$first(), 2);
        assertEq(s.$next(2), 2);
        assertEq(s.$next(3), 9);
        vm.expectRevert(bytes("none"));
        s.$next(10);
        h.clearFlag(2);
        h.clearFlag(9);
        vm.expectRevert(bytes("none"));
        s.$first();
        vm.expectRevert(bytes("range"));
        s.$next($cap);
    }
"""

SPAN_HANDLER = """
    function setSpan(uint256 from, uint256 len) external {
        from = from % ($cap + 3);
        len = len % ($bound + 3);
        if (len > $bound) {
            vm.expectRevert(bytes("len"));
            s.$span(from, len);
            return;
        }
        if (from > $cap || len > $cap - from) {
            vm.expectRevert(bytes("range"));
            s.$span(from, len);
            return;
        }
        s.$span(from, len);
        for (uint256 i = 0; i < len; i++) {
            _put(from + i, true);
        }
        _audit();
    }
"""

SPAN_TEST = """
    function test_span() public {
        h.setSpan(3, $slen);
        for (uint256 i = 3; i < 3 + $slen; i++) {
            assertTrue(s.$get(i));
        }
        assertEq(s.$count(), $slen);
        vm.expectRevert(bytes("len"));
        s.$span(0, $boundp1);
        vm.expectRevert(bytes("range"));
        s.$span($capm1, 2);
        h.setSpan($cap, 0);
        assertEq(s.$count(), $slen);
    }
"""


@register
class BitsetFlags(Family):
    name = "bitset_flags"

    def render(self, rng):
        scan = rng.random() < 0.5
        span = rng.random() < 0.5
        rep = pick(rng, ["array", "map"])
        count = pick(rng, ["counter", "computed"])
        if scan:
            cap = pick(rng, [32, 40, 48, 64, 80, 96])
        else:
            cap = pick(rng, [64, 96, 128, 160, 192, 256, 288, 384])
        words = (cap + 255) // 256
        bound = rng.randint(4, 12)
        n = dict(C=pick(rng, NAMES), get=pick(rng, GET), set=pick(rng, SET), clear=pick(rng, CLEAR),
                 toggle=pick(rng, TOGGLE), setTo=pick(rng, SETTO), count=pick(rng, COUNT), mask=pick(rng, MASK),
                 first=pick(rng, FIRST), next=pick(rng, NEXT), span=pick(rng, SPAN),
                 cap=str(cap), words=str(words), bound=str(bound), capm1=str(cap - 1),
                 boundp1=str(bound + 1), step=str(max(1, cap // 48)),
                 slen=str(min(5, bound)))
        state = ("    mapping(uint256 => uint256) private _words;"
                 if rep == "map" else f"    uint256[{words}] private _words;")
        if count == "counter":
            state += "\n    uint256 private _count;"
        docs = [
            f"/// @notice A set of {cap} boolean flags with indices 0..{cap - 1}, packed into {words} uint256 word(s).",
            "/// @notice Flag i lives in word i / 256 at bit i % 256, so $mask(w) exposes raw word w.",
            f"/// @notice $set(i) sets flag i, $clear(i) clears it, $toggle(i) flips it and "
            f"$setTo(i, v) writes v (a write of a value the flag already holds changes nothing).",
            ("/// @notice $count() returns the number of set flags." if count == "counter"
             else "/// @notice $count() returns the number of set flags, counted bit by bit from the words."),
            f'/// @notice Any index i >= {cap} reverts with "range"; $mask(w) with w >= {words} reverts with "range".',
        ]
        if span:
            docs.append(f'/// @notice $span(from, len) sets len consecutive flags from index from; a len above {bound} '
                        f'reverts with "len" and a span past the last flag reverts with "range".')
        if scan:
            docs.append('/// @notice $first() returns the lowest set index, reverting with "none" when the set is empty; '
                        '$next(from) returns the lowest set index at or above from, also reverting with "none".')
        src = fill(CONTRACT, **n, title=n["C"], docs=fill("\n".join(docs + [""]), **n),
                   span_const="    uint256 public constant MAX_SPAN = %d;\n" % bound if span else "",
                   state=state,
                   count_fn=fill(COUNT_FN[count], **n), count_update=COUNT_UPDATE if count == "counter" else "",
                   was="        bool was = (cur & m) != 0;" if count == "counter" else "",
                   scan_fns=fill(SCAN_FNS, **n) if scan else "", span_fn=fill(SPAN_FN, **n) if span else "")
        ref = fill(TEST_HEADER, file=f"{n['C']}.sol") + fill(
            REF, **n,
            scan_model=fill(SCAN_MODEL, **n) if scan else "",
            scan_audit=fill(SCAN_AUDIT, **n) if scan else "",
            span_handler=fill(SPAN_HANDLER, **n) if span else "",
            scan_test=fill(SCAN_TEST, **n) if scan else "",
            span_test=fill(SPAN_TEST, **n) if span else "")
        spec = ""
        return n["C"], HEADER + src, ref, spec, {"cap": cap, "words": words, "rep": rep, "count": count,
                                                 "scan": scan, "span": span, "span_bound": bound}
