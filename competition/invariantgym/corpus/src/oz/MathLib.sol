// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";

/// Exposes a slice of OpenZeppelin Math.
contract GymMath {
    function mulDiv(uint256 x, uint256 y, uint256 d) external pure returns (uint256) { return Math.mulDiv(x, y, d); }
    function mulDivUp(uint256 x, uint256 y, uint256 d) external pure returns (uint256) { return Math.mulDiv(x, y, d, Math.Rounding.Ceil); }
    function sqrt(uint256 a) external pure returns (uint256) { return Math.sqrt(a); }
    function sqrtUp(uint256 a) external pure returns (uint256) { return Math.sqrt(a, Math.Rounding.Ceil); }
    function log2(uint256 a) external pure returns (uint256) { return Math.log2(a); }
    function log10(uint256 a) external pure returns (uint256) { return Math.log10(a); }
    function ceilDiv(uint256 a, uint256 b) external pure returns (uint256) { return Math.ceilDiv(a, b); }
    function average(uint256 a, uint256 b) external pure returns (uint256) { return Math.average(a, b); }
    function tryAdd(uint256 a, uint256 b) external pure returns (bool, uint256) { return Math.tryAdd(a, b); }
    function trySub(uint256 a, uint256 b) external pure returns (bool, uint256) { return Math.trySub(a, b); }
    function saturatingSub(uint256 a, uint256 b) external pure returns (uint256) { return Math.saturatingSub(a, b); }
}
