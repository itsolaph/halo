// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Checkpoints} from "@openzeppelin/contracts/utils/structs/Checkpoints.sol";

/// Exposes Checkpoints.Trace208 (keys must be pushed in non-decreasing order).
contract GymCheckpoints {
    using Checkpoints for Checkpoints.Trace208;
    Checkpoints.Trace208 private _trace;
    function push(uint48 key, uint208 value) external returns (uint208, uint208) { return _trace.push(key, value); }
    function lowerLookup(uint48 key) external view returns (uint208) { return _trace.lowerLookup(key); }
    function upperLookup(uint48 key) external view returns (uint208) { return _trace.upperLookup(key); }
    function upperLookupRecent(uint48 key) external view returns (uint208) { return _trace.upperLookupRecent(key); }
    function latest() external view returns (uint208) { return _trace.latest(); }
    function latestCheckpoint() external view returns (bool, uint48, uint208) { return _trace.latestCheckpoint(); }
    function length() external view returns (uint256) { return _trace.length(); }
    function at(uint32 pos) external view returns (uint48, uint208) {
        Checkpoints.Checkpoint208 memory c = _trace.at(pos);
        return (c._key, c._value);
    }
}
