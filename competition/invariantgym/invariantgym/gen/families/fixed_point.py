"""Fixed-point arithmetic on uint256 with a fixed scale and a rounding mode."""

from __future__ import annotations

from .. import HEADER, TEST_HEADER, Family, fill, pick, register

NAMES = ["FixedScale", "ScaledMath", "FixedPoint", "ScaleMath", "PreciseMath", "FixedOps"]
MUL = ["mul", "scale", "times"]
DIV = ["div", "divide", "ratio"]
MULDIV = ["mulDiv", "crossMul", "mulDivRaw"]
SQRT = ["sqrt", "root"]
POW = ["pow", "power"]

CONTRACT = """/// @title $title
/// @notice Fixed-point arithmetic over uint256 values with a fixed scale $scale_lit: a stored value x stands for
/// the real number x / SCALE. No value here is ever a token amount; the contract is pure bookkeeping.
/// @dev Each product and each quotient is rescaled by SCALE and $round_doc, and a result is never more than one
/// unit away from the exact value. Multiplication that would overflow uint256 reverts with "overflow"; division
/// by zero reverts with "div0".$sqrt_doc$pow_doc
contract $C {
    uint256 public constant SCALE = $scale_lit;$pow_const

    uint256 public total;
    uint256 public ops;

    event Accumulated(uint256 value, uint256 running);

    function $mul(uint256 a, uint256 b) external pure returns (uint256) {
        return _mul(a, b);
    }

    function $div(uint256 a, uint256 b) external pure returns (uint256) {
        return _div(a, b);
    }

    /// @notice a * b / c with no scaling and no rounding: the plain floor quotient.
    function $muldiv(uint256 a, uint256 b, uint256 c) external pure returns (uint256) {
        require(c != 0, "div0");
        require(b == 0 || a <= type(uint256).max / b, "overflow");
        return (a * b) / c;
    }
$sqrt_fn$pow_fn
    /// @notice Drops the fractional part: the whole part of x.
    function toWhole(uint256 x) external pure returns (uint256) {
        return x / SCALE;
    }

    /// @notice Lifts a whole number into fixed point.
    function fromWhole(uint256 w) external pure returns (uint256) {
        require(w <= type(uint256).max / SCALE, "overflow");
        return w * SCALE;
    }

    function accumulate(uint256 a, uint256 b) external returns (uint256) {
        uint256 value = _mul(a, b);
        total += value;
        ops += 1;
        emit Accumulated(value, total);
        return value;
    }

    function _mul(uint256 a, uint256 b) internal pure returns (uint256) {
        require(b == 0 || a <= type(uint256).max / b, "overflow");
        uint256 p = a * b;$mul_round
    }

    function _div(uint256 a, uint256 b) internal pure returns (uint256) {
        require(b != 0, "div0");
        require(a <= type(uint256).max / SCALE, "overflow");
        uint256 p = a * SCALE;$div_round
    }
}
"""

SQRT_FN = """
    /// @notice Square root of the fixed-point number a, itself in fixed point: root(a * SCALE).
    function $sqrtf(uint256 a) external pure returns (uint256) {
        require(a <= type(uint256).max / SCALE / 2, "overflow");
        uint256 x = a * SCALE;
        if (x == 0) return 0;
        uint256 z = (x + 1) / 2;
        uint256 y = x;
        while (z < y) {
            y = z;
            z = (x / z + z) / 2;
        }
        return y;
    }
"""

POW_FN = """
    /// @notice base raised to a small integer exponent, rounded at every multiplication.
    function $powf(uint256 base, uint256 exponent) external pure returns (uint256) {
        require(exponent <= MAX_POW, "exponent");
        uint256 result = SCALE;
        for (uint256 i = 0; i < exponent; i++) {
            result = _mul(result, base);
        }
        return result;
    }
"""

ROUND = {
    "down": ("        return p / SCALE;", "        return p / b;",
             "truncated towards zero", "rounds down"),
    "up": ("        require(p <= type(uint256).max - (SCALE - 1), \"overflow\");\n"
           "        return (p + (SCALE - 1)) / SCALE;",
           "        require(p <= type(uint256).max - (b - 1), \"overflow\");\n"
           "        return (p + (b - 1)) / b;",
           "rounded away from zero whenever the exact value is not a whole unit", "rounds up"),
    "nearest": ("        require(p <= type(uint256).max - SCALE / 2, \"overflow\");\n"
                "        return (p + SCALE / 2) / SCALE;",
                "        require(p <= type(uint256).max - b / 2, \"overflow\");\n"
                "        return (p + b / 2) / b;",
                "rounded to the nearest unit with halves going up", "rounds to nearest"),
}

HANDLER = """contract Handler is Test {
    $C public e;
    uint256 public total;
    uint256 public ops;

    constructor() {
        e = new $C();
    }

    function accumulate(uint256 a, uint256 k) external {
        a = bound(a, 0, $amax);
        k = bound(k, 0, 9);
        uint256 r = e.accumulate(a, k * e.SCALE());
        assertEq(r, a * k);
        total += a * k;
        ops += 1;
    }

    function mulExact(uint256 a, uint256 k) external {
        a = bound(a, 0, $amax);
        k = bound(k, 0, 9);
        assertEq(e.$mul(a, k * e.SCALE()), a * k);
    }

    function divExact(uint256 a, uint256 k) external {
        a = bound(a, 1, 1000000);
        k = bound(k, 1, 9);
        assertEq(e.$div(a * k * e.SCALE(), k * e.SCALE()), a * e.SCALE());
    }$sqrt_h$pow_h
}
"""

SQRT_H = """
    function sqrtBounds(uint256 a) external {
        a = bound(a, 0, $amax);
        uint256 r = e.$sqrtf(a);
        uint256 sq = a * e.SCALE();
        assertLe(r * r, sq);
        assertGt((r + 1) * (r + 1), sq);
    }
"""

POW_H = """
    function powExact(uint256 k, uint256 n) external {
        k = bound(k, 0, 4);
        n = bound(n, 0, e.MAX_POW());
        uint256 expected = e.SCALE();
        for (uint256 i = 0; i < n; i++) {
            expected = expected * k;
        }
        assertEq(e.$powf(k * e.SCALE(), n), expected);
    }
"""

GYM = """contract GymTest is Test {
    Handler h;
    $C e;

    function setUp() public {
        h = new Handler();
        e = h.e();
        targetContract(address(h));
    }

    function invariant_ledgerMatches() public view {
        assertEq(e.total(), h.total());
        assertEq(e.ops(), h.ops());
        assertEq(e.$mul(0, 123456), 0);
        assertEq(e.$mul(e.SCALE(), e.SCALE()), e.SCALE());
        assertEq(e.toWhole(e.fromWhole(7)), 7);
        assertEq(e.fromWhole(0), 0);
        assertEq(e.$div(0, 7), 0);
        assertEq(e.$muldiv(0, 12345, 7), 0);
    }

    function invariant_pureMathIsStable() public view {
        uint256 s = e.SCALE();
        assertEq(e.$mul(1, s), 1);
        assertEq(e.$div(s, s), s);
        assertEq(e.$muldiv(12, 10, 4), 30);
        $sqrt_inv
    }

    function test_scale() public {
        assertEq(e.SCALE(), $scale_lit);
        assertEq(e.total(), 0);
        assertEq(e.ops(), 0);
    }

    function test_roundingAtHalfUnit() public {
        uint256 s = e.SCALE();
        assertEq(e.$mul(s / 2, 1), $half_unit);
        assertEq(e.$mul(1, 1), $one_unit);
        assertEq(e.$div(1, 3), $div_three);
        assertEq(e.$div(1, 1), s);
    }

    function test_exactProducts() public {
        uint256 s = e.SCALE();
        assertEq(e.$mul(2 * s, 3 * s), 6 * s);
        assertEq(e.$mul(s / 2, s / 2), s / 4);
        assertEq(e.$mul(1, s), 1);
        assertEq(e.$div(6 * s, 3 * s), 2 * s);
        assertEq(e.$div(s, s), s);
        assertEq(e.$muldiv(7, 5, 3), 11);
        assertEq(e.$muldiv(100, 100, 100), 100);
        assertEq(e.fromWhole(3), 3 * s);
        assertEq(e.toWhole(3 * s), 3);
        assertEq(e.toWhole(3 * s + 1), 3);
        assertEq(e.toWhole(s - 1), 0);
    }

    function test_overflowAndZero() public {
        vm.expectRevert(bytes("overflow"));
        e.$mul(type(uint256).max, 2);
        vm.expectRevert(bytes("overflow"));
        e.$div(type(uint256).max, 1);
        vm.expectRevert(bytes("div0"));
        e.$div(1, 0);
        vm.expectRevert(bytes("div0"));
        e.$muldiv(1, 1, 0);
        vm.expectRevert(bytes("overflow"));
        e.$muldiv(type(uint256).max, 2, 1);
        vm.expectRevert(bytes("overflow"));
        e.fromWhole(type(uint256).max);
        assertEq(e.$mul(type(uint256).max, 0), 0);
    }

    function test_accumulateLedger() public {
        uint256 s = e.SCALE();
        assertEq(e.accumulate(3, 2 * s), 6);
        assertEq(e.accumulate(5, 4 * s), 20);
        assertEq(e.total(), 26);
        assertEq(e.ops(), 2);
    }
$sqrt_test$pow_test$fuzz_tests}
"""

SQRT_TEST = """
    function test_sqrtExact() public {
        uint256 s = e.SCALE();
        assertEq(e.$sqrtf(0), 0);
        assertEq(e.$sqrtf(s), s);
        assertEq(e.$sqrtf(4 * s), 2 * s);
        assertEq(e.$sqrtf((9 * s) / 4), (3 * s) / 2);
        uint256 r = e.$sqrtf(2 * s);
        assertLe(r * r, 2 * s * s);
        assertGt((r + 1) * (r + 1), 2 * s * s);
    }
"""

POW_TEST = """
    function test_powExact() public {
        uint256 s = e.SCALE();
        assertEq(e.$powf(2 * s, 3), 8 * s);
        assertEq(e.$powf(3 * s, 1), 3 * s);
        assertEq(e.$powf(s, 5), s);
        assertEq(e.$powf(7 * s, 0), s);
        uint256 cap = e.MAX_POW();
        vm.expectRevert(bytes("exponent"));
        e.$powf(2 * s, cap + 1);
    }
"""

FUZZ = """
    function testFuzz_mulExactInWholeUnits(uint256 a, uint256 k) public {
        a = bound(a, 0, $amax);
        k = bound(k, 0, 9);
        assertEq(e.$mul(a, k * e.SCALE()), a * k);
        assertEq(e.$mul(k * e.SCALE(), a), a * k);
    }

    function testFuzz_mulRoundsWithinOneUnit(uint256 a, uint256 b) public {
        a = bound(a, 1, $amax);
        b = bound(b, 1, $amax);
        uint256 p = a * b;
        uint256 lo = p / e.SCALE();
        uint256 r = e.$mul(a, b);
        assertLe(lo, r);
        assertLe(r, lo + 1);
        $mul_fuzz_assert
    }

    function testFuzz_divRoundsWithinOneUnit(uint256 a, uint256 b) public {
        a = bound(a, 1, 1000000);
        b = bound(b, 1, 1000000);
        uint256 p = a * e.SCALE();
        uint256 lo = p / b;
        uint256 r = e.$div(a, b);
        assertLe(lo, r);
        assertLe(r, lo + 1);
        $div_fuzz_assert
    }

    function testFuzz_mulDivFloor(uint256 a, uint256 b, uint256 c) public {
        a = bound(a, 0, 1000000);
        b = bound(b, 0, 1000000);
        c = bound(c, 1, 1000000);
        assertEq(e.$muldiv(a, b, c), (a * b) / c);
    }
"""


@register
class FixedPoint(Family):
    name = "fixed_point"

    def render(self, rng):
        scale = pick(rng, [10**6, 10**8, 10**18, 2**64])
        mode = pick(rng, ["down", "up", "nearest"])
        has_sqrt = rng.random() < 0.6
        has_pow = rng.random() < 0.55
        if not has_sqrt and not has_pow:
            has_sqrt = True
        max_pow = rng.randint(3, 8)
        amax = 10**9
        mul_round, div_round, round_doc, round_word = ROUND[mode]
        # literal expectations for the rounding probes
        half_unit = {"down": 0, "up": 1, "nearest": 1}[mode]
        one_unit = {"down": 0, "up": 1, "nearest": 0}[mode]
        div3 = {"down": scale // 3, "up": (scale + 2) // 3, "nearest": (scale + 1) // 3}[mode]
        if mode == "down":
            mul_fuzz = "assertEq(r, lo);"
            div_fuzz = "assertEq(r, lo);"
        elif mode == "up":
            mul_fuzz = "if (p % e.SCALE() != 0) assertEq(r, lo + 1); else assertEq(r, lo);"
            div_fuzz = "if (p % b != 0) assertEq(r, lo + 1); else assertEq(r, lo);"
        else:
            mul_fuzz = ("if (p % e.SCALE() >= e.SCALE() - e.SCALE() / 2) assertEq(r, lo + 1); "
                        "else assertEq(r, lo);")
            div_fuzz = "if (p % b >= b - b / 2) assertEq(r, lo + 1); else assertEq(r, lo);"
        n = dict(C=pick(rng, NAMES), mul=pick(rng, MUL), div=pick(rng, DIV), muldiv=pick(rng, MULDIV),
                 sqrtf=pick(rng, SQRT), powf=pick(rng, POW), scale_lit=str(scale),
                 amax=str(amax), half_unit=str(half_unit), one_unit=str(one_unit), div_three=str(div3))
        src = fill(CONTRACT, **n,
                   title=n["C"], round_doc=round_doc,
                   sqrt_doc=(" The square root of a fixed-point value is itself fixed point, so root(a) is the "
                             "largest integer r with r * r <= a * SCALE.") if has_sqrt else "",
                   pow_doc=(" Exponentiation multiplies with the same scaling and rounding at every step, up to "
                            "the exponent cap MAX_POW (%d)." % max_pow) if has_pow else "",
                   pow_const=("\n    uint256 public constant MAX_POW = %d;" % max_pow) if has_pow else "",
                   sqrt_fn=fill(SQRT_FN, **n) if has_sqrt else "",
                   pow_fn=fill(POW_FN, **n) if has_pow else "",
                   mul_round=mul_round, div_round=div_round)
        handler = fill(HANDLER, **n,
                       sqrt_h=fill(SQRT_H, **n) if has_sqrt else "",
                       pow_h=fill(POW_H, **n) if has_pow else "")
        gym = fill(GYM, **n,
                   sqrt_inv="assertEq(e.%s(0), 0);" % n["sqrtf"] if has_sqrt else "",
                   sqrt_test=fill(SQRT_TEST, **n) if has_sqrt else "",
                   pow_test=fill(POW_TEST, **n) if has_pow else "",
                   fuzz_tests=fill(FUZZ, mul_fuzz_assert=mul_fuzz, div_fuzz_assert=div_fuzz, **n))
        ref = fill(TEST_HEADER, file=f"{n['C']}.sol") + gym + handler
        spec = ("Fixed-point helpers on uint256 with scale %d, multiplication and division %s, %s square root, "
                "%s exponentiation." % (scale, round_word,
                                        "with" if has_sqrt else "without",
                                        "with" if has_pow else "without"))
        return n["C"], HEADER + src, ref, spec, {
            "scale": scale, "rounding": mode, "sqrt": has_sqrt, "pow": has_pow,
            "max_pow": max_pow if has_pow else None,
        }
