// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {BitMaps} from "@openzeppelin/contracts/utils/structs/BitMaps.sol";

/// Exposes BitMaps.BitMap.
contract GymBits {
    using BitMaps for BitMaps.BitMap;
    BitMaps.BitMap private _bits;
    function get(uint256 i) external view returns (bool) { return _bits.get(i); }
    function setTo(uint256 i, bool v) external { _bits.setTo(i, v); }
    function set(uint256 i) external { _bits.set(i); }
    function unset(uint256 i) external { _bits.unset(i); }
}
