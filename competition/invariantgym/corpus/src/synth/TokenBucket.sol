// SPDX-License-Identifier: Apache-2.0
pragma solidity ^0.8.24;

/// Request rate limiter per caller key: a bucket holds at most `burst` tokens and refills `perSecond` tokens per
/// second of block.timestamp, starting full. take(k, n) consumes n tokens and returns true, or returns false and
/// consumes nothing if fewer than n are available. Unrelated to any asset: tokens are just a request budget.
contract TokenBucket {
    uint128 public immutable burst;
    uint128 public immutable perSecond;
    struct B { uint128 level; uint64 stamp; bool init; }
    mapping(bytes32 => B) private _b;

    constructor(uint128 burst_, uint128 perSecond_) {
        require(burst_ > 0, "burst");
        burst = burst_;
        perSecond = perSecond_;
    }

    function available(bytes32 k) public view returns (uint256) {
        B memory b = _b[k];
        if (!b.init) return burst;
        uint256 lvl = uint256(b.level) + (block.timestamp - b.stamp) * perSecond;
        return lvl > burst ? burst : lvl;
    }

    function take(bytes32 k, uint128 n) external returns (bool) {
        uint256 lvl = available(k);
        if (lvl < n) return false;
        _b[k] = B(uint128(lvl - n), uint64(block.timestamp), true);
        return true;
    }
}
