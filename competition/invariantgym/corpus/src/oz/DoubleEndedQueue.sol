// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {DoubleEndedQueue} from "@openzeppelin/contracts/utils/structs/DoubleEndedQueue.sol";

/// Exposes DoubleEndedQueue.Bytes32Deque.
contract GymDeque {
    using DoubleEndedQueue for DoubleEndedQueue.Bytes32Deque;
    DoubleEndedQueue.Bytes32Deque private _q;
    function pushBack(bytes32 v) external { _q.pushBack(v); }
    function pushFront(bytes32 v) external { _q.pushFront(v); }
    function popBack() external returns (bytes32) { return _q.popBack(); }
    function popFront() external returns (bytes32) { return _q.popFront(); }
    function front() external view returns (bytes32) { return _q.front(); }
    function back() external view returns (bytes32) { return _q.back(); }
    function at(uint256 i) external view returns (bytes32) { return _q.at(i); }
    function clear() external { _q.clear(); }
    function length() external view returns (uint256) { return _q.length(); }
    function empty() external view returns (bool) { return _q.empty(); }
}
