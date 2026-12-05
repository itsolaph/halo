// SPDX-License-Identifier: Apache-2.0
pragma solidity ^0.8.24;

/// Unbalanced binary search tree of distinct uint256 keys (node 0 is the null sentinel).
/// insert returns false on a duplicate. floor(x) = largest key <= x and ceil(x) = smallest key >= x, each returning
/// (false, 0) when no such key exists. inorder() lists all keys ascending. height() of an empty tree is 0.
contract SearchTree {
    struct Node { uint256 key; uint256 left; uint256 right; }
    Node[] private _n;
    uint256 public root;
    uint256 public size;

    constructor() { _n.push(Node(0, 0, 0)); }

    function insert(uint256 key) external returns (bool) {
        if (root == 0) { _n.push(Node(key, 0, 0)); root = _n.length - 1; size = 1; return true; }
        uint256 cur = root;
        while (true) {
            Node storage c = _n[cur];
            if (key == c.key) return false;
            uint256 nxt = key < c.key ? c.left : c.right;
            if (nxt == 0) {
                _n.push(Node(key, 0, 0));
                if (key < c.key) c.left = _n.length - 1; else c.right = _n.length - 1;
                size += 1;
                return true;
            }
            cur = nxt;
        }
    }

    function contains(uint256 key) external view returns (bool) {
        for (uint256 cur = root; cur != 0; cur = key < _n[cur].key ? _n[cur].left : _n[cur].right)
            if (_n[cur].key == key) return true;
        return false;
    }

    function floor(uint256 x) external view returns (bool found, uint256 key) {
        for (uint256 cur = root; cur != 0;) {
            if (_n[cur].key == x) return (true, x);
            if (_n[cur].key < x) { (found, key) = (true, _n[cur].key); cur = _n[cur].right; }
            else cur = _n[cur].left;
        }
    }

    function ceil(uint256 x) external view returns (bool found, uint256 key) {
        for (uint256 cur = root; cur != 0;) {
            if (_n[cur].key == x) return (true, x);
            if (_n[cur].key > x) { (found, key) = (true, _n[cur].key); cur = _n[cur].left; }
            else cur = _n[cur].right;
        }
    }

    function inorder() external view returns (uint256[] memory out) {
        out = new uint256[](size);
        uint256[] memory stack = new uint256[](size);
        uint256 sp;
        uint256 k;
        uint256 cur = root;
        while (cur != 0 || sp > 0) {
            while (cur != 0) { stack[sp++] = cur; cur = _n[cur].left; }
            cur = stack[--sp];
            out[k++] = _n[cur].key;
            cur = _n[cur].right;
        }
    }

    function height() external view returns (uint256) { return _height(root); }

    function _height(uint256 v) private view returns (uint256) {
        if (v == 0) return 0;
        uint256 l = _height(_n[v].left);
        uint256 r = _height(_n[v].right);
        return 1 + (l > r ? l : r);
    }
}
