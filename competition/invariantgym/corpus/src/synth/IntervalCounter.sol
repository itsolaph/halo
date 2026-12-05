// SPDX-License-Identifier: Apache-2.0
pragma solidity ^0.8.24;

/// Counters over positions 0..size-1 (size <= 64 fixed at construction).
/// addRange(lo, hi, d) adds d to every position in the closed range [lo, hi]; reverts "range" if lo > hi or hi >= size.
/// valueAt(p) is the sum of all d covering p; total() is the sum over all positions.
contract IntervalCounter {
    uint256 public immutable size;
    int256[65] private _diff;

    constructor(uint256 n) {
        require(n > 0 && n <= 64, "size");
        size = n;
    }

    function addRange(uint256 lo, uint256 hi, int128 d) external {
        require(lo <= hi && hi < size, "range");
        _diff[lo] += d;
        _diff[hi + 1] -= d;
    }

    function valueAt(uint256 p) public view returns (int256 acc) {
        require(p < size, "range");
        for (uint256 i = 0; i <= p; i++) acc += _diff[i];
    }

    function total() external view returns (int256 sum) {
        int256 acc;
        for (uint256 i = 0; i < size; i++) {
            acc += _diff[i];
            sum += acc;
        }
    }
}
