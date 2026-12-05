// SPDX-License-Identifier: Apache-2.0
pragma solidity ^0.8.24;

/// Fixed-width histogram: `buckets` bins (1..64) of width `width` (> 0) starting at `lo`.
/// record(x) puts x in bin (x - lo) / width; values below lo count as underflow, values at or past the last bin as
/// overflow. count() is the number of records; quantileBin(p) is the first bin where the cumulative in-range count
/// reaches ceil(p * inRange / 100) for p in 1..100 (reverts "empty" when no value is in range).
contract Histogram {
    uint256 public immutable lo;
    uint256 public immutable width;
    uint256 public immutable buckets;
    uint256[64] public bin;
    uint256 public underflow;
    uint256 public overflow;
    uint256 public count;

    constructor(uint256 lo_, uint256 width_, uint256 buckets_) {
        require(width_ > 0 && buckets_ > 0 && buckets_ <= 64, "shape");
        lo = lo_;
        width = width_;
        buckets = buckets_;
    }

    function record(uint256 x) external {
        count += 1;
        if (x < lo) { underflow += 1; return; }
        uint256 b = (x - lo) / width;
        if (b >= buckets) { overflow += 1; return; }
        bin[b] += 1;
    }

    function inRange() public view returns (uint256) { return count - underflow - overflow; }

    function quantileBin(uint256 p) external view returns (uint256) {
        require(p >= 1 && p <= 100, "p");
        uint256 n = inRange();
        require(n > 0, "empty");
        uint256 need = (p * n + 99) / 100;
        uint256 acc;
        for (uint256 b = 0; b < buckets; b++) {
            acc += bin[b];
            if (acc >= need) return b;
        }
        return buckets - 1;
    }
}
