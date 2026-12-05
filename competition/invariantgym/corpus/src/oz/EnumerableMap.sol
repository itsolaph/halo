// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {EnumerableMap} from "@openzeppelin/contracts/utils/structs/EnumerableMap.sol";

/// Exposes EnumerableMap.UintToUintMap.
contract GymMap {
    using EnumerableMap for EnumerableMap.UintToUintMap;
    EnumerableMap.UintToUintMap private _map;
    function set(uint256 k, uint256 v) external returns (bool) { return _map.set(k, v); }
    function remove(uint256 k) external returns (bool) { return _map.remove(k); }
    function contains(uint256 k) external view returns (bool) { return _map.contains(k); }
    function length() external view returns (uint256) { return _map.length(); }
    function at(uint256 i) external view returns (uint256, uint256) { return _map.at(i); }
    function tryGet(uint256 k) external view returns (bool, uint256) { return _map.tryGet(k); }
    function get(uint256 k) external view returns (uint256) { return _map.get(k); }
    function keys() external view returns (uint256[] memory) { return _map.keys(); }
    function clear() external { _map.clear(); }
}
