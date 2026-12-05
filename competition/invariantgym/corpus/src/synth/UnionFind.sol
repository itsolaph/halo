// SPDX-License-Identifier: Apache-2.0
pragma solidity ^0.8.24;

/// Disjoint sets over elements 0..n-1 (n <= 512 fixed at construction), union by size with path compression.
/// unite(a, b) returns false if already connected. components() starts at n and drops by one per successful unite.
/// setSize(a) is the size of a's component.
contract UnionFind {
    uint256 public immutable n;
    uint256 public components;
    uint256[] private _parent;
    uint256[] private _size;

    constructor(uint256 n_) {
        require(n_ > 0 && n_ <= 512, "n");
        n = n_;
        components = n_;
        for (uint256 i = 0; i < n_; i++) { _parent.push(i); _size.push(1); }
    }

    function find(uint256 a) public returns (uint256 r) {
        require(a < n, "range");
        r = a;
        while (_parent[r] != r) r = _parent[r];
        while (_parent[a] != r) { uint256 next = _parent[a]; _parent[a] = r; a = next; }
    }

    function unite(uint256 a, uint256 b) external returns (bool) {
        uint256 ra = find(a);
        uint256 rb = find(b);
        if (ra == rb) return false;
        if (_size[ra] < _size[rb]) (ra, rb) = (rb, ra);
        _parent[rb] = ra;
        _size[ra] += _size[rb];
        components -= 1;
        return true;
    }

    function connected(uint256 a, uint256 b) external returns (bool) { return find(a) == find(b); }

    function setSize(uint256 a) external returns (uint256) { return _size[find(a)]; }
}
