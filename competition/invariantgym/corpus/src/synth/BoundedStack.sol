// SPDX-License-Identifier: Apache-2.0
pragma solidity ^0.8.24;

/// LIFO stack with a fixed capacity set at construction (1..1000).
/// push reverts "full" at capacity; pop/top revert "empty" when empty.
/// popMany(n) pops min(n, size) items and returns their sum.
contract BoundedStack {
    uint256 public immutable capacity;
    uint256[] private _items;
    uint256 public pushes;

    constructor(uint256 cap) {
        require(cap > 0 && cap <= 1000, "cap");
        capacity = cap;
    }

    function size() external view returns (uint256) { return _items.length; }

    function push(uint256 v) external {
        require(_items.length < capacity, "full");
        _items.push(v);
        pushes += 1;
    }

    function top() external view returns (uint256) {
        require(_items.length > 0, "empty");
        return _items[_items.length - 1];
    }

    function pop() public returns (uint256 v) {
        require(_items.length > 0, "empty");
        v = _items[_items.length - 1];
        _items.pop();
    }

    function popMany(uint256 n) external returns (uint256 sum) {
        uint256 k = n < _items.length ? n : _items.length;
        for (uint256 i = 0; i < k; i++) sum += pop();
    }
}
