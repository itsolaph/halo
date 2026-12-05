// SPDX-License-Identifier: Apache-2.0
pragma solidity ^0.8.24;

/// Positional numeral codec for bases 2..36 using digits 0-9 then lowercase a-z.
/// encode(0, b) = "0". decode accepts lowercase digits only, reverts "digit" on a character invalid for the base,
/// "empty" on an empty string, and reverts on uint256 overflow. decode(encode(x, b), b) == x.
contract BaseCodec {
    bytes private constant DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz";

    function encode(uint256 x, uint8 base) external pure returns (string memory) {
        require(base >= 2 && base <= 36, "base");
        if (x == 0) return "0";
        uint256 n;
        for (uint256 t = x; t > 0; t /= base) n++;
        bytes memory out = new bytes(n);
        for (uint256 i = n; i > 0; i--) {
            out[i - 1] = DIGITS[x % base];
            x /= base;
        }
        return string(out);
    }

    function decode(string calldata s, uint8 base) external pure returns (uint256 x) {
        require(base >= 2 && base <= 36, "base");
        bytes calldata b = bytes(s);
        require(b.length > 0, "empty");
        for (uint256 i = 0; i < b.length; i++) {
            uint8 ch = uint8(b[i]);
            uint256 v;
            if (ch >= 48 && ch <= 57) v = ch - 48;
            else if (ch >= 97 && ch <= 122) v = ch - 87;
            else revert("digit");
            require(v < base, "digit");
            x = x * base + v;
        }
    }

    function digitCount(uint256 x, uint8 base) external pure returns (uint256 n) {
        require(base >= 2 && base <= 36, "base");
        if (x == 0) return 1;
        for (; x > 0; x /= base) n++;
    }
}
