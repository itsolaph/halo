// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {CircularBuffer} from "@openzeppelin/contracts/utils/structs/CircularBuffer.sol";

/// Exposes CircularBuffer.Bytes32CircularBuffer (call setup first).
contract GymRing {
    using CircularBuffer for CircularBuffer.Bytes32CircularBuffer;
    CircularBuffer.Bytes32CircularBuffer private _buf;
    function setup(uint256 size) external { _buf.setup(size); }
    function clear() external { _buf.clear(); }
    function push(bytes32 v) external { _buf.push(v); }
    function count() external view returns (uint256) { return _buf.count(); }
    function length() external view returns (uint256) { return _buf.length(); }
    function last(uint256 i) external view returns (bytes32) { return _buf.last(i); }
    function includes(bytes32 v) external view returns (bool) { return _buf.includes(v); }
}
