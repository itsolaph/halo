// SPDX-License-Identifier: MIT
// What the grader's EVM does with block hashes. Two Stage F contracts (OpenZeppelin Blockhash, Solady BlockHashLib)
// read old blocks from the EIP-2935 history contract, and the hand verdicts in equivalence_labels.json depend on
// whether that contract exists in the sandbox. To rerun: put this file in test/ of a fresh grader workspace
// (invariantgym/template: foundry.toml plus lib/) and run `forge test -vv --offline`. Output: probe_history.txt.
pragma solidity ^0.8.24;
import "forge-std/Test.sol";

contract ProbeHistory is Test {
    address constant H = 0x0000F90827F1C53a10cb7A02335B175320002935;

    function hist(uint256 n) internal view returns (bool ok, bytes32 r) {
        bytes memory out;
        (ok, out) = H.staticcall(abi.encode(n));
        if (out.length == 32) r = abi.decode(out, (bytes32));
    }

    function show(string memory k, uint256 n) internal {
        (bool ok, bytes32 r) = hist(n);
        emit log_named_bytes32(string.concat(k, " history"), r);
        emit log_named_uint(string.concat(k, " history call ok"), ok ? 1 : 0);
        emit log_named_bytes32(string.concat(k, " blockhash"), blockhash(n));
    }

    function test_probe() public {
        uint256 size;
        assembly { size := extcodesize(H) }
        emit log_named_uint("history contract code size", size);
        emit log_named_uint("starting block.number", block.number);
        vm.roll(300);
        vm.setBlockhash(299, bytes32(uint256(0xabc)));
        show("n=299 at 300, after setBlockhash", 299);
        show("n=300 (current) at 300", 300);
        show("n=500 (future) at 300", 500);
        vm.roll(5000);
        show("n=4999 at 5000 (recent)", 4999);
        show("n=4000 at 5000 (old)", 4000);
        show("n=100 at 5000 (old)", 100);
    }
}
