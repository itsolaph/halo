// SPDX-License-Identifier: Apache-2.0
pragma solidity ^0.8.24;

/// Doubly linked list of uint256 ids (id 0 is reserved and rejected). Each id appears at most once.
/// pushBack/pushFront revert "dup" for an id already listed; remove(id) reverts "missing" for an absent one.
/// toArray() lists ids front to back; length tracks the count.
contract LinkedQueue {
    mapping(uint256 => uint256) public next;
    mapping(uint256 => uint256) public prev;
    mapping(uint256 => bool) public listed;
    uint256 public head;
    uint256 public tail;
    uint256 public length;

    function pushBack(uint256 id) external {
        require(id != 0 && !listed[id], "dup");
        listed[id] = true;
        prev[id] = tail;
        next[id] = 0;
        if (tail == 0) head = id; else next[tail] = id;
        tail = id;
        length += 1;
    }

    function pushFront(uint256 id) external {
        require(id != 0 && !listed[id], "dup");
        listed[id] = true;
        next[id] = head;
        prev[id] = 0;
        if (head == 0) tail = id; else prev[head] = id;
        head = id;
        length += 1;
    }

    function remove(uint256 id) public {
        require(listed[id], "missing");
        uint256 p = prev[id];
        uint256 q = next[id];
        if (p == 0) head = q; else next[p] = q;
        if (q == 0) tail = p; else prev[q] = p;
        delete next[id];
        delete prev[id];
        listed[id] = false;
        length -= 1;
    }

    function popFront() external returns (uint256 id) {
        id = head;
        remove(id);
    }

    function toArray() external view returns (uint256[] memory out) {
        out = new uint256[](length);
        uint256 i;
        for (uint256 cur = head; cur != 0; cur = next[cur]) out[i++] = cur;
    }
}
