// SPDX-License-Identifier: Apache-2.0
pragma solidity ^0.8.24;

/// Binary indexed tree over positions 0..n-1 (n <= 64) of int256 values, all starting at 0.
/// add(i, d) adds d at i; prefix(i) = sum of positions 0..i-1 (prefix(0) = 0, prefix(n) = total);
/// rangeSum(lo, hi) = sum of positions lo..hi-1 (half-open, lo <= hi <= n); get(i) = value at i.
contract FenwickTree {
    uint256 public immutable n;
    int256[] private _t;

    constructor(uint256 n_) {
        require(n_ > 0 && n_ <= 64, "n");
        n = n_;
        for (uint256 i = 0; i <= n_; i++) _t.push(0);
    }

    function add(uint256 i, int128 d) external {
        require(i < n, "range");
        for (uint256 j = i + 1; j <= n; j += j & (~j + 1)) _t[j] += d;
    }

    function prefix(uint256 i) public view returns (int256 s) {
        require(i <= n, "range");
        for (uint256 j = i; j > 0; j -= j & (~j + 1)) s += _t[j];
    }

    function rangeSum(uint256 lo, uint256 hi) external view returns (int256) {
        require(lo <= hi, "range");
        return prefix(hi) - prefix(lo);
    }

    function get(uint256 i) external view returns (int256) {
        require(i < n, "range");
        return prefix(i + 1) - prefix(i);
    }
}
