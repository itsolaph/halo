// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Heap} from "@openzeppelin/contracts/utils/structs/Heap.sol";

/// Exposes Heap.Uint256Heap (min-heap by default comparator).
contract GymHeap {
    using Heap for Heap.Uint256Heap;
    Heap.Uint256Heap private _h;
    function insert(uint256 v) external { _h.insert(v); }
    function pop() external returns (uint256) { return _h.pop(); }
    function peek() external view returns (uint256) { return _h.peek(); }
    function replace(uint256 v) external returns (uint256) { return _h.replace(v); }
    function length() external view returns (uint256) { return _h.length(); }
    function clear() external { _h.clear(); }
}
