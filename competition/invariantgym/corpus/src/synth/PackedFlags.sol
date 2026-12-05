// SPDX-License-Identifier: Apache-2.0
pragma solidity ^0.8.24;

/// Up to 32 named 8-bit fields packed into one uint256 word per owner key.
/// setField(k, i, v) writes byte i (0 = least significant) without touching other bytes; getField reads it.
/// countNonZero counts non-zero bytes; maxField returns (index, value) of the largest byte, lowest index on ties.
contract PackedFlags {
    mapping(uint256 => uint256) public word;

    function setField(uint256 k, uint8 i, uint8 v) external {
        require(i < 32, "index");
        uint256 shift = uint256(i) * 8;
        word[k] = (word[k] & ~(uint256(0xff) << shift)) | (uint256(v) << shift);
    }

    function getField(uint256 k, uint8 i) public view returns (uint8) {
        require(i < 32, "index");
        return uint8(word[k] >> (uint256(i) * 8));
    }

    function countNonZero(uint256 k) external view returns (uint256 n) {
        uint256 w = word[k];
        for (uint256 i = 0; i < 32; i++) if ((w >> (i * 8)) & 0xff != 0) n++;
    }

    function maxField(uint256 k) external view returns (uint8 idx, uint8 val) {
        uint256 w = word[k];
        for (uint256 i = 0; i < 32; i++) {
            uint8 b = uint8(w >> (i * 8));
            if (b > val) { val = b; idx = uint8(i); }
        }
    }

    function clear(uint256 k) external { delete word[k]; }
}
