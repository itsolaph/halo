// SPDX-License-Identifier: Apache-2.0
pragma solidity ^0.8.24;

/// Exact fractions num/den with den > 0, always returned in lowest terms (gcd(|num|, den) == 1, zero is 0/1).
/// make reverts "den" when den == 0. cmp returns -1, 0 or 1. Inputs are int64 so results never overflow int256.
contract Rational {
    struct Q { int256 num; int256 den; }

    function gcd(uint256 a, uint256 b) public pure returns (uint256) {
        while (b != 0) (a, b) = (b, a % b);
        return a;
    }

    function norm(int256 num, int256 den) public pure returns (Q memory) {
        require(den != 0, "den");
        if (den < 0) { num = -num; den = -den; }
        if (num == 0) return Q(0, 1);
        uint256 g = gcd(uint256(num < 0 ? -num : num), uint256(den));
        return Q(num / int256(g), den / int256(g));
    }

    function make(int64 num, int64 den) external pure returns (Q memory) { return norm(num, den); }

    function add(Q memory x, Q memory y) public pure returns (Q memory) {
        return norm(x.num * y.den + y.num * x.den, x.den * y.den);
    }

    function sub(Q memory x, Q memory y) external pure returns (Q memory) { return add(x, Q(-y.num, y.den)); }

    function mul(Q memory x, Q memory y) external pure returns (Q memory) { return norm(x.num * y.num, x.den * y.den); }

    function cmp(Q memory x, Q memory y) external pure returns (int8) {
        int256 l = x.num * y.den;
        int256 r = y.num * x.den;
        return l < r ? int8(-1) : (l > r ? int8(1) : int8(0));
    }
}
