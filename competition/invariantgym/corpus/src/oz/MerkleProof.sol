// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {MerkleProof} from "@openzeppelin/contracts/utils/cryptography/MerkleProof.sol";

/// Exposes MerkleProof (sorted-pair commutative keccak256 hashing).
contract GymMerkle {
    function verify(bytes32[] calldata proof, bytes32 root, bytes32 leaf) external pure returns (bool) { return MerkleProof.verifyCalldata(proof, root, leaf); }
    function processProof(bytes32[] memory proof, bytes32 leaf) external pure returns (bytes32) { return MerkleProof.processProof(proof, leaf); }
    function multiProofVerify(bytes32[] memory proof, bool[] memory flags, bytes32 root, bytes32[] memory leaves) external pure returns (bool) {
        return MerkleProof.multiProofVerify(proof, flags, root, leaves);
    }
}
