// SPDX-License-Identifier: Apache-2.0
pragma solidity ^0.8.24;

/// Keeps every value ever written for a key, with the block number of each write.
/// set appends a version (version numbers start at 1). latest returns 0 for a key never set.
/// valueAt(key, blockNo) returns the last value written at or before blockNo, or 0 if none.
contract VersionedRegistry {
    struct Entry { uint64 blockNo; uint192 value; }
    mapping(bytes32 => Entry[]) private _h;

    function set(bytes32 key, uint192 value) external returns (uint256 n) {
        _h[key].push(Entry(uint64(block.number), value));
        return _h[key].length;
    }

    function versions(bytes32 key) external view returns (uint256) { return _h[key].length; }

    function latest(bytes32 key) external view returns (uint192) {
        Entry[] storage e = _h[key];
        return e.length == 0 ? 0 : e[e.length - 1].value;
    }

    function version(bytes32 key, uint256 v) external view returns (uint192) {
        require(v >= 1 && v <= _h[key].length, "version");
        return _h[key][v - 1].value;
    }

    function valueAt(bytes32 key, uint256 blockNo) external view returns (uint192) {
        Entry[] storage e = _h[key];
        uint256 lo = 0;
        uint256 hi = e.length;
        while (lo < hi) {
            uint256 mid = (lo + hi) / 2;
            if (e[mid].blockNo <= blockNo) lo = mid + 1;
            else hi = mid;
        }
        return lo == 0 ? 0 : e[lo - 1].value;
    }
}
