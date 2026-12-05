"""Build and verify the `targets/real_bugs/` historical bug-class evaluation split.

Focuses on two classic Solidity specification bug classes:
1. `real_share_vault`: ERC-4626-style share/asset rounding direction & virtual-offset invariants.
2. `real_access_registry`: 2-step ownership, operator role, fee cap, and pause-state invariants.

Usage:
    python scripts/build_real_bugs_eval.py --verify
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PKG_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PKG_ROOT))

from invariantgym.grader import Target, grade


SHARE_VAULT_SRC = """\
// SPDX-License-Identifier: Apache-2.0
pragma solidity ^0.8.24;

/// @notice Minimal ERC-4626-style share vault with virtual offset and protocol-favorable rounding.
contract ShareVault {
    uint256 public constant VIRTUAL_SHARES = 1e3;
    uint256 public constant VIRTUAL_ASSETS = 1e3;

    uint256 public totalAssets;
    uint256 public totalShares;
    mapping(address => uint256) public shareOf;
    mapping(address => uint256) public assetBalance;

    error ZeroAmount();
    error InsufficientShares();
    error InsufficientAssets();

    function fund(address user, uint256 assets) external {
        assetBalance[user] += assets;
    }

    function donateYield(uint256 assets) external {
        totalAssets += assets;
    }

    function _mulDivFloor(uint256 x, uint256 y, uint256 d) internal pure returns (uint256) {
        return (x * y) / d;
    }

    function _mulDivCeil(uint256 x, uint256 y, uint256 d) internal pure returns (uint256) {
        return (x * y + d - 1) / d;
    }

    function convertToShares(uint256 assets) public view returns (uint256) {
        return _mulDivFloor(assets, totalShares + VIRTUAL_SHARES, totalAssets + VIRTUAL_ASSETS);
    }

    function convertToAssets(uint256 shares) public view returns (uint256) {
        return _mulDivFloor(shares, totalAssets + VIRTUAL_ASSETS, totalShares + VIRTUAL_SHARES);
    }

    function previewDeposit(uint256 assets) public view returns (uint256) {
        return _mulDivFloor(assets, totalShares + VIRTUAL_SHARES, totalAssets + VIRTUAL_ASSETS);
    }

    function previewMint(uint256 shares) public view returns (uint256) {
        return _mulDivCeil(shares, totalAssets + VIRTUAL_ASSETS, totalShares + VIRTUAL_SHARES);
    }

    function previewWithdraw(uint256 assets) public view returns (uint256) {
        return _mulDivCeil(assets, totalShares + VIRTUAL_SHARES, totalAssets + VIRTUAL_ASSETS);
    }

    function previewRedeem(uint256 shares) public view returns (uint256) {
        return _mulDivFloor(shares, totalAssets + VIRTUAL_ASSETS, totalShares + VIRTUAL_SHARES);
    }

    function deposit(uint256 assets) external returns (uint256 shares) {
        if (assets == 0) revert ZeroAmount();
        if (assetBalance[msg.sender] < assets) revert InsufficientAssets();
        shares = previewDeposit(assets);
        assetBalance[msg.sender] -= assets;
        totalAssets += assets;
        totalShares += shares;
        shareOf[msg.sender] += shares;
    }

    function mint(uint256 shares) external returns (uint256 assets) {
        if (shares == 0) revert ZeroAmount();
        assets = previewMint(shares);
        if (assetBalance[msg.sender] < assets) revert InsufficientAssets();
        assetBalance[msg.sender] -= assets;
        totalAssets += assets;
        totalShares += shares;
        shareOf[msg.sender] += shares;
    }

    function withdraw(uint256 assets) external returns (uint256 shares) {
        if (assets == 0) revert ZeroAmount();
        if (assets > totalAssets) revert InsufficientAssets();
        shares = previewWithdraw(assets);
        if (shareOf[msg.sender] < shares) revert InsufficientShares();
        shareOf[msg.sender] -= shares;
        totalShares -= shares;
        totalAssets -= assets;
        assetBalance[msg.sender] += assets;
    }

    function redeem(uint256 shares) external returns (uint256 assets) {
        if (shares == 0) revert ZeroAmount();
        if (shareOf[msg.sender] < shares) revert InsufficientShares();
        assets = previewRedeem(shares);
        if (assets > totalAssets) revert InsufficientAssets();
        shareOf[msg.sender] -= shares;
        totalShares -= shares;
        totalAssets -= assets;
        assetBalance[msg.sender] += assets;
    }
}
"""


SHARE_VAULT_MUTANTS = [
    (
        "rounding_deposit_ceil",
        "WrongRoundingDirection",
        47,
        "    function previewDeposit(uint256 assets) public view returns (uint256) {\n        return _mulDivFloor(assets, totalShares + VIRTUAL_SHARES, totalAssets + VIRTUAL_ASSETS);\n    }",
        "    function previewDeposit(uint256 assets) public view returns (uint256) {\n        return _mulDivCeil(assets, totalShares + VIRTUAL_SHARES, totalAssets + VIRTUAL_ASSETS);\n    }",
    ),
    (
        "rounding_mint_floor",
        "WrongRoundingDirection",
        51,
        "    function previewMint(uint256 shares) public view returns (uint256) {\n        return _mulDivCeil(shares, totalAssets + VIRTUAL_ASSETS, totalShares + VIRTUAL_SHARES);\n    }",
        "    function previewMint(uint256 shares) public view returns (uint256) {\n        return _mulDivFloor(shares, totalAssets + VIRTUAL_ASSETS, totalShares + VIRTUAL_SHARES);\n    }",
    ),
    (
        "rounding_withdraw_floor",
        "WrongRoundingDirection",
        55,
        "    function previewWithdraw(uint256 assets) public view returns (uint256) {\n        return _mulDivCeil(assets, totalShares + VIRTUAL_SHARES, totalAssets + VIRTUAL_ASSETS);\n    }",
        "    function previewWithdraw(uint256 assets) public view returns (uint256) {\n        return _mulDivFloor(assets, totalShares + VIRTUAL_SHARES, totalAssets + VIRTUAL_ASSETS);\n    }",
    ),
    (
        "rounding_redeem_ceil",
        "WrongRoundingDirection",
        59,
        "    function previewRedeem(uint256 shares) public view returns (uint256) {\n        return _mulDivFloor(shares, totalAssets + VIRTUAL_ASSETS, totalShares + VIRTUAL_SHARES);\n    }",
        "    function previewRedeem(uint256 shares) public view returns (uint256) {\n        return _mulDivCeil(shares, totalAssets + VIRTUAL_ASSETS, totalShares + VIRTUAL_SHARES);\n    }",
    ),
    (
        "rounding_convert_shares_ceil",
        "WrongRoundingDirection",
        39,
        "    function convertToShares(uint256 assets) public view returns (uint256) {\n        return _mulDivFloor(assets, totalShares + VIRTUAL_SHARES, totalAssets + VIRTUAL_ASSETS);\n    }",
        "    function convertToShares(uint256 assets) public view returns (uint256) {\n        return _mulDivCeil(assets, totalShares + VIRTUAL_SHARES, totalAssets + VIRTUAL_ASSETS);\n    }",
    ),
    (
        "rounding_convert_assets_ceil",
        "WrongRoundingDirection",
        43,
        "    function convertToAssets(uint256 shares) public view returns (uint256) {\n        return _mulDivFloor(shares, totalAssets + VIRTUAL_ASSETS, totalShares + VIRTUAL_SHARES);\n    }",
        "    function convertToAssets(uint256 shares) public view returns (uint256) {\n        return _mulDivCeil(shares, totalAssets + VIRTUAL_ASSETS, totalShares + VIRTUAL_SHARES);\n    }",
    ),
    (
        "accounting_withdraw_no_burn",
        "MissingStateUpdate",
        89,
        "        shares = previewWithdraw(assets);\n        if (shareOf[msg.sender] < shares) revert InsufficientShares();\n        shareOf[msg.sender] -= shares;\n        totalShares -= shares;",
        "        shares = previewWithdraw(assets);\n        if (shareOf[msg.sender] < shares) revert InsufficientShares();\n        shareOf[msg.sender] -= shares;",
    ),
    (
        "accounting_deposit_no_total_assets",
        "MissingStateUpdate",
        69,
        "        shares = previewDeposit(assets);\n        assetBalance[msg.sender] -= assets;\n        totalAssets += assets;",
        "        shares = previewDeposit(assets);\n        assetBalance[msg.sender] -= assets;",
    ),
]


SHARE_VAULT_TEST = """\
// SPDX-License-Identifier: Apache-2.0
pragma solidity ^0.8.24;

import "forge-std/Test.sol";
import "../src/ShareVault.sol";

contract ShareVaultHandler is Test {
    ShareVault public vault;
    address[3] public actors;
    uint256 public ghostDeposited;
    uint256 public ghostWithdrawn;
    uint256 public ghostDonated;

    constructor(ShareVault _vault) {
        vault = _vault;
        actors = [address(0xA1), address(0xB2), address(0xC3)];
    }

    function actDeposit(uint8 who, uint96 rawAssets) external {
        address a = actors[who % actors.length];
        uint256 assets = bound(uint256(rawAssets), 1, 1e12);
        vault.fund(a, assets);
        vm.prank(a);
        vault.deposit(assets);
        ghostDeposited += assets;
    }

    function actMint(uint8 who, uint96 rawShares) external {
        address a = actors[who % actors.length];
        uint256 shares = bound(uint256(rawShares), 1, 1e12);
        uint256 needed = vault.previewMint(shares);
        vault.fund(a, needed);
        vm.prank(a);
        uint256 paid = vault.mint(shares);
        ghostDeposited += paid;
    }

    function actWithdraw(uint8 who, uint96 rawAssets) external {
        address a = actors[who % actors.length];
        uint256 maxOut = vault.totalAssets();
        if (maxOut == 0) return;
        uint256 assets = bound(uint256(rawAssets), 1, maxOut);
        uint256 needShares = vault.previewWithdraw(assets);
        if (vault.shareOf(a) < needShares) return;
        vm.prank(a);
        vault.withdraw(assets);
        ghostWithdrawn += assets;
    }

    function actRedeem(uint8 who, uint96 rawShares) external {
        address a = actors[who % actors.length];
        uint256 bal = vault.shareOf(a);
        if (bal == 0) return;
        uint256 shares = bound(uint256(rawShares), 1, bal);
        uint256 outAssets = vault.previewRedeem(shares);
        if (outAssets > vault.totalAssets()) return;
        vm.prank(a);
        uint256 got = vault.redeem(shares);
        ghostWithdrawn += got;
    }

    function actDonate(uint96 rawAssets) external {
        uint256 assets = bound(uint256(rawAssets), 1, 1e9);
        vault.donateYield(assets);
        ghostDonated += assets;
    }
}

contract GymTest is Test {
    ShareVault vault;
    ShareVaultHandler handler;

    function setUp() public {
        vault = new ShareVault();
        handler = new ShareVaultHandler(vault);
        targetContract(address(handler));
    }

    function invariant_shareSumAndAssetConservation() public view {
        uint256 sumShares = vault.shareOf(address(0xA1))
            + vault.shareOf(address(0xB2))
            + vault.shareOf(address(0xC3));
        assertEq(sumShares, vault.totalShares(), "share conservation");
        assertEq(
            vault.totalAssets() + handler.ghostWithdrawn(),
            handler.ghostDeposited() + handler.ghostDonated(),
            "asset conservation"
        );
    }

    function invariant_protocolFavorableRounding() public view {
        uint256 ta = vault.totalAssets();
        uint256 ts = vault.totalShares();
        uint256 va = vault.VIRTUAL_ASSETS();
        uint256 vs = vault.VIRTUAL_SHARES();
        uint256 sampleAssets = 137;
        uint256 sampleShares = 137;

        uint256 depShares = vault.previewDeposit(sampleAssets);
        assertEq(depShares, (sampleAssets * (ts + vs)) / (ta + va), "deposit floor");
        assertEq(vault.convertToShares(sampleAssets), depShares, "convertToShares floor");

        uint256 mintAssets = vault.previewMint(sampleShares);
        uint256 expectedMint = (sampleShares * (ta + va) + (ts + vs) - 1) / (ts + vs);
        assertEq(mintAssets, expectedMint, "mint ceil");

        uint256 withdrawShares = vault.previewWithdraw(sampleAssets);
        uint256 expectedWithdraw = (sampleAssets * (ts + vs) + (ta + va) - 1) / (ta + va);
        assertEq(withdrawShares, expectedWithdraw, "withdraw ceil");

        uint256 redeemAssets = vault.previewRedeem(sampleShares);
        assertEq(redeemAssets, (sampleShares * (ta + va)) / (ts + vs), "redeem floor");
        assertEq(vault.convertToAssets(sampleShares), redeemAssets, "convertToAssets floor");
    }

    function test_roundingRoundTripNeverProfitsUser() public {
        vault.fund(address(0xA1), 1000);
        vm.prank(address(0xA1));
        vault.deposit(1000);
        vault.donateYield(333);

        uint256 s = vault.previewDeposit(77);
        assertLe(vault.previewRedeem(s), 77);
        uint256 a = vault.previewMint(77);
        assertGe(a, vault.previewRedeem(77));
    }
}
"""


ACCESS_REGISTRY_SRC = """\
// SPDX-License-Identifier: Apache-2.0
pragma solidity ^0.8.24;

/// @notice 2-step ownable parameter and epoch registry with role-gated pause and bounded fee.
contract AccessRegistry {
    uint256 public constant MAX_FEE_BPS = 1000;

    address public owner;
    address public pendingOwner;
    uint256 public feeBps;
    uint256 public epochCount;
    bool public paused;
    mapping(address => bool) public operators;
    mapping(uint256 => bytes32) public epochRoot;

    error Unauthorized();
    error FeeTooHigh();
    error Paused();
    error ZeroAddress();

    constructor(address initialOwner, uint256 initialFeeBps) {
        if (initialOwner == address(0)) revert ZeroAddress();
        if (initialFeeBps > MAX_FEE_BPS) revert FeeTooHigh();
        owner = initialOwner;
        feeBps = initialFeeBps;
    }

    modifier onlyOwner() {
        if (msg.sender != owner) revert Unauthorized();
        _;
    }

    modifier onlyOperatorOrOwner() {
        if (msg.sender != owner && !operators[msg.sender]) revert Unauthorized();
        _;
    }

    modifier whenNotPaused() {
        if (paused) revert Paused();
        _;
    }

    function proposeOwner(address nextOwner) external onlyOwner {
        if (nextOwner == address(0)) revert ZeroAddress();
        pendingOwner = nextOwner;
    }

    function acceptOwnership() external {
        if (msg.sender != pendingOwner) revert Unauthorized();
        owner = pendingOwner;
        pendingOwner = address(0);
    }

    function setOperator(address op, bool enabled) external onlyOwner {
        if (op == address(0)) revert ZeroAddress();
        operators[op] = enabled;
    }

    function setFeeBps(uint256 newFeeBps) external onlyOwner {
        if (newFeeBps > MAX_FEE_BPS) revert FeeTooHigh();
        feeBps = newFeeBps;
    }

    function pause() external onlyOperatorOrOwner {
        paused = true;
    }

    function unpause() external onlyOwner {
        paused = false;
    }

    function recordEpoch(bytes32 root) external onlyOperatorOrOwner whenNotPaused returns (uint256 id) {
        id = ++epochCount;
        epochRoot[id] = root;
    }
}
"""


ACCESS_REGISTRY_MUTANTS = [
    (
        "access_propose_owner_unprotected",
        "MissingAccessControl",
        "    function proposeOwner(address nextOwner) external onlyOwner {",
        "    function proposeOwner(address nextOwner) external {",
    ),
    (
        "access_accept_ownership_anyone",
        "MissingAccessControl",
        "        if (msg.sender != pendingOwner) revert Unauthorized();\n        owner = pendingOwner;",
        "        owner = msg.sender;",
    ),
    (
        "access_set_operator_unprotected",
        "MissingAccessControl",
        "    function setOperator(address op, bool enabled) external onlyOwner {",
        "    function setOperator(address op, bool enabled) external {",
    ),
    (
        "access_set_fee_unprotected",
        "MissingAccessControl",
        "    function setFeeBps(uint256 newFeeBps) external onlyOwner {",
        "    function setFeeBps(uint256 newFeeBps) external {",
    ),
    (
        "access_fee_cap_bypassed",
        "MissingBoundsCheck",
        "    function setFeeBps(uint256 newFeeBps) external onlyOwner {\n        if (newFeeBps > MAX_FEE_BPS) revert FeeTooHigh();",
        "    function setFeeBps(uint256 newFeeBps) external onlyOwner {",
    ),
    (
        "access_pause_unprotected",
        "MissingAccessControl",
        "    function pause() external onlyOperatorOrOwner {",
        "    function pause() external {",
    ),
    (
        "access_unpause_unprotected",
        "MissingAccessControl",
        "    function unpause() external onlyOwner {",
        "    function unpause() external {",
    ),
    (
        "access_record_epoch_ignores_pause",
        "MissingPauseGuard",
        "    function recordEpoch(bytes32 root) external onlyOperatorOrOwner whenNotPaused returns (uint256 id) {",
        "    function recordEpoch(bytes32 root) external onlyOperatorOrOwner returns (uint256 id) {",
    ),
]


ACCESS_REGISTRY_TEST = """\
// SPDX-License-Identifier: Apache-2.0
pragma solidity ^0.8.24;

import "forge-std/Test.sol";
import "../src/AccessRegistry.sol";

contract AccessRegistryHandler is Test {
    AccessRegistry public reg;
    address public ownerAddr;
    address public opAddr;
    address public attacker;
    uint256 public ghostEpochs;
    bool public ghostPaused;

    constructor(AccessRegistry _reg, address _owner, address _op, address _attacker) {
        reg = _reg;
        ownerAddr = _owner;
        opAddr = _op;
        attacker = _attacker;
    }

    function actRecordAsOp(bytes32 root) external {
        if (reg.paused()) return;
        vm.prank(opAddr);
        reg.recordEpoch(root);
        ghostEpochs += 1;
    }

    function actSetFeeValid(uint16 rawFee) external {
        uint256 fee = bound(uint256(rawFee), 0, reg.MAX_FEE_BPS());
        vm.prank(ownerAddr);
        reg.setFeeBps(fee);
    }

    function actTogglePause(bool doPause) external {
        if (doPause) {
            vm.prank(opAddr);
            reg.pause();
            ghostPaused = true;
        } else {
            vm.prank(ownerAddr);
            reg.unpause();
            ghostPaused = false;
        }
    }
}

contract GymTest is Test {
    AccessRegistry reg;
    AccessRegistryHandler handler;
    address ownerAddr = address(0x1111);
    address opAddr = address(0x2222);
    address attacker = address(0xBAD);

    function setUp() public {
        reg = new AccessRegistry(ownerAddr, 100);
        vm.prank(ownerAddr);
        reg.setOperator(opAddr, true);
        handler = new AccessRegistryHandler(reg, ownerAddr, opAddr, attacker);
        targetContract(address(handler));
    }

    function invariant_roleAndBoundsHold() public view {
        assertEq(reg.owner(), ownerAddr, "owner must not change");
        assertLe(reg.feeBps(), reg.MAX_FEE_BPS(), "fee cap");
        assertEq(reg.epochCount(), handler.ghostEpochs(), "epoch count");
        assertEq(reg.paused(), handler.ghostPaused(), "pause state");
    }

    function test_unauthorizedCallsMustRevert() public {
        vm.prank(attacker);
        vm.expectRevert(AccessRegistry.Unauthorized.selector);
        reg.proposeOwner(attacker);

        vm.prank(attacker);
        vm.expectRevert(AccessRegistry.Unauthorized.selector);
        reg.acceptOwnership();

        vm.prank(attacker);
        vm.expectRevert(AccessRegistry.Unauthorized.selector);
        reg.setOperator(attacker, true);

        vm.prank(attacker);
        vm.expectRevert(AccessRegistry.Unauthorized.selector);
        reg.setFeeBps(50);

        vm.prank(attacker);
        vm.expectRevert(AccessRegistry.Unauthorized.selector);
        reg.pause();

        vm.prank(opAddr);
        reg.pause();

        vm.prank(attacker);
        vm.expectRevert(AccessRegistry.Unauthorized.selector);
        reg.unpause();

        vm.prank(opAddr);
        vm.expectRevert(AccessRegistry.Paused.selector);
        reg.recordEpoch(bytes32(uint256(1)));

        uint256 tooHigh = reg.MAX_FEE_BPS() + 1;
        vm.prank(ownerAddr);
        vm.expectRevert(AccessRegistry.FeeTooHigh.selector);
        reg.setFeeBps(tooHigh);
    }
}
"""


def _line_of(src: str, needle: str) -> int:
    idx = src.find(needle)
    if idx < 0:
        raise ValueError(f"mutant target snippet not found: {needle!r}")
    return src[:idx].count("\n") + 1


def make_mutants(src: str, specs: list[tuple]) -> list[dict]:
    mutants = []
    for item in specs:
        if len(item) == 5:
            mid, op, line, old, new = item
        else:
            mid, op, old, new = item
            line = _line_of(src, old)
        if src.count(old) != 1:
            raise ValueError(f"expected unique match for {mid}, got {src.count(old)}")
        mutants.append({"id": mid, "op": op, "line": line, "source": src.replace(old, new, 1)})
    return mutants


def build_targets(verify: bool) -> None:
    out_dir = PKG_ROOT / "targets" / "real_bugs"
    out_dir.mkdir(parents=True, exist_ok=True)

    specs = [
        (
            "real_share_vault",
            "ShareVault.sol",
            ["ShareVault"],
            SHARE_VAULT_SRC,
            make_mutants(SHARE_VAULT_SRC, SHARE_VAULT_MUTANTS),
            SHARE_VAULT_TEST,
        ),
        (
            "real_access_registry",
            "AccessRegistry.sol",
            ["AccessRegistry"],
            ACCESS_REGISTRY_SRC,
            make_mutants(ACCESS_REGISTRY_SRC, ACCESS_REGISTRY_MUTANTS),
            ACCESS_REGISTRY_TEST,
        ),
    ]

    for tid, fname, mutate, src, mutants, ref_test in specs:
        target_dict = {
            "target_id": tid,
            "family": "real_bugs",
            "split": "real_bugs",
            "file_name": fname,
            "source": src,
            "prompt_files": [],
            "spec": "",
            "mutate": mutate,
            "solc": "0.8.28",
            "origin": "InvariantGym historical bug-class eval",
            "license": "Apache-2.0",
            "n_gambit": len(mutants),
            "mutants": mutants,
            "killable": [m["id"] for m in mutants],
            "calibration": {
                "reference_suites": 1,
                "killable": len(mutants),
                "total": len(mutants),
            },
        }
        if verify:
            t = Target.from_json(target_dict)
            res = grade(ref_test, t, [m["id"] for m in mutants])
            print(
                f"{tid}: stage={res.stage} passed={res.passed_original} "
                f"killed={len(res.killed)}/{len(mutants)} secs={res.secs}"
            )
            if not res.passed_original or len(res.killed) != len(mutants):
                raise RuntimeError(
                    f"verification failed for {tid}: stage={res.stage} "
                    f"killed={res.killed} feedback={res.feedback}"
                )
        (out_dir / f"{tid}.json").write_text(json.dumps(target_dict, indent=1), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true", help="grade reference suites with forge")
    args = ap.parse_args()
    build_targets(verify=args.verify)


if __name__ == "__main__":
    main()
