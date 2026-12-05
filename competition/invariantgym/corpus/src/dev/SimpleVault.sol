// SPDX-License-Identifier: Apache-2.0
pragma solidity ^0.8.24;

/// @title SimpleVault
/// @notice Share-based vault for a single ERC20-like token held internally.
/// Users deposit tokens and receive shares; shares redeem pro-rata for assets.
/// The owner can skim a fee (in basis points, max 10%) on withdrawals.
contract SimpleVault {
    mapping(address => uint256) public balanceOf; // underlying token balances (mock token)
    mapping(address => uint256) public shares;
    uint256 public totalShares;
    uint256 public totalAssets;
    uint256 public feeBps;
    uint256 public collectedFees;
    address public owner;

    uint256 public constant MAX_FEE_BPS = 1000;

    constructor() {
        owner = msg.sender;
    }

    /// @notice Mint mock tokens to the caller (test helper token faucet).
    function faucet(uint256 amount) external {
        require(amount <= 1e30, "too much");
        balanceOf[msg.sender] += amount;
    }

    function setFee(uint256 bps) external {
        require(msg.sender == owner, "not owner");
        require(bps <= MAX_FEE_BPS, "fee too high");
        feeBps = bps;
    }

    function previewDeposit(uint256 assets) public view returns (uint256) {
        if (totalShares == 0 || totalAssets == 0) return assets;
        return (assets * totalShares) / totalAssets;
    }

    function previewRedeem(uint256 s) public view returns (uint256) {
        if (totalShares == 0) return 0;
        return (s * totalAssets) / totalShares;
    }

    function deposit(uint256 assets) external returns (uint256 s) {
        require(assets > 0, "zero");
        require(balanceOf[msg.sender] >= assets, "balance");
        s = previewDeposit(assets);
        require(s > 0, "zero shares");
        balanceOf[msg.sender] -= assets;
        totalAssets += assets;
        shares[msg.sender] += s;
        totalShares += s;
    }

    function redeem(uint256 s) external returns (uint256 out) {
        require(s > 0 && shares[msg.sender] >= s, "shares");
        uint256 assets = previewRedeem(s);
        uint256 fee = (assets * feeBps) / 10_000;
        out = assets - fee;
        shares[msg.sender] -= s;
        totalShares -= s;
        totalAssets -= assets;
        collectedFees += fee;
        balanceOf[msg.sender] += out;
    }

    function claimFees() external {
        require(msg.sender == owner, "not owner");
        uint256 f = collectedFees;
        collectedFees = 0;
        balanceOf[owner] += f;
    }
}
