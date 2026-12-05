// SPDX-License-Identifier: Apache-2.0
pragma solidity ^0.8.24;

/// 2x2 integer matrices [a b; c d] stored as int64 fields; results are int256.
/// mul is the standard product, det = a*d - b*c, pow(m, k) = m multiplied by itself k times (pow(m,0) = identity, k <= 64).
contract Matrix2 {
    struct M { int256 a; int256 b; int256 c; int256 d; }

    function identity() public pure returns (M memory) { return M(1, 0, 0, 1); }

    function mul(M memory x, M memory y) public pure returns (M memory) {
        return M(x.a * y.a + x.b * y.c, x.a * y.b + x.b * y.d, x.c * y.a + x.d * y.c, x.c * y.b + x.d * y.d);
    }

    function det(M memory x) public pure returns (int256) { return x.a * x.d - x.b * x.c; }

    function trace(M memory x) public pure returns (int256) { return x.a + x.d; }

    function transpose(M memory x) public pure returns (M memory) { return M(x.a, x.c, x.b, x.d); }

    function pow(M memory x, uint256 k) public pure returns (M memory r) {
        require(k <= 64, "k");
        r = identity();
        M memory base = x;
        while (k > 0) {
            if (k & 1 == 1) r = mul(r, base);
            base = mul(base, base);
            k >>= 1;
        }
    }

    function make(int64 a, int64 b, int64 c, int64 d) external pure returns (M memory) { return M(a, b, c, d); }
}
