// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {EnumerableSet} from "@openzeppelin/contracts/utils/structs/EnumerableSet.sol";

/// Exposes EnumerableSet.AddressSet and EnumerableSet.UintSet.
contract GymSets {
    using EnumerableSet for EnumerableSet.AddressSet;
    using EnumerableSet for EnumerableSet.UintSet;
    EnumerableSet.AddressSet private _addrs;
    EnumerableSet.UintSet private _uints;
    function addAddr(address a) external returns (bool) { return _addrs.add(a); }
    function removeAddr(address a) external returns (bool) { return _addrs.remove(a); }
    function containsAddr(address a) external view returns (bool) { return _addrs.contains(a); }
    function lengthAddr() external view returns (uint256) { return _addrs.length(); }
    function atAddr(uint256 i) external view returns (address) { return _addrs.at(i); }
    function valuesAddr() external view returns (address[] memory) { return _addrs.values(); }
    function clearAddr() external { _addrs.clear(); }
    function addUint(uint256 v) external returns (bool) { return _uints.add(v); }
    function removeUint(uint256 v) external returns (bool) { return _uints.remove(v); }
    function containsUint(uint256 v) external view returns (bool) { return _uints.contains(v); }
    function lengthUint() external view returns (uint256) { return _uints.length(); }
    function atUint(uint256 i) external view returns (uint256) { return _uints.at(i); }
    function valuesUint(uint256 start, uint256 end) external view returns (uint256[] memory) { return _uints.values(start, end); }
}
