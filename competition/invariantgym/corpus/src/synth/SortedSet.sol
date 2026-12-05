// SPDX-License-Identifier: Apache-2.0
pragma solidity ^0.8.24;

/// Set of distinct uint256 kept in ascending order.
/// insert: no-op (returns false) if present. remove: no-op (returns false) if absent.
/// at(i) is the i-th smallest; rank(v) = number of elements strictly less than v.
contract SortedSet {
    uint256[] private _v;

    function size() external view returns (uint256) { return _v.length; }
    function at(uint256 i) external view returns (uint256) { return _v[i]; }

    function rank(uint256 v) public view returns (uint256 lo) {
        uint256 hi = _v.length;
        while (lo < hi) {
            uint256 mid = (lo + hi) / 2;
            if (_v[mid] < v) lo = mid + 1;
            else hi = mid;
        }
    }

    function contains(uint256 v) public view returns (bool) {
        uint256 r = rank(v);
        return r < _v.length && _v[r] == v;
    }

    function insert(uint256 v) external returns (bool) {
        uint256 r = rank(v);
        if (r < _v.length && _v[r] == v) return false;
        _v.push(v);
        for (uint256 i = _v.length - 1; i > r; i--) _v[i] = _v[i - 1];
        _v[r] = v;
        return true;
    }

    function remove(uint256 v) external returns (bool) {
        uint256 r = rank(v);
        if (r >= _v.length || _v[r] != v) return false;
        for (uint256 i = r; i + 1 < _v.length; i++) _v[i] = _v[i + 1];
        _v.pop();
        return true;
    }

    function min() external view returns (uint256) { require(_v.length > 0, "empty"); return _v[0]; }
    function max() external view returns (uint256) { require(_v.length > 0, "empty"); return _v[_v.length - 1]; }
}
