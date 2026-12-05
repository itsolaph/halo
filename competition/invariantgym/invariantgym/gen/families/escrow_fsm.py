"""Escrow deal record with an explicit phase machine and timestamp deadlines."""

from __future__ import annotations

from .. import HEADER, TEST_HEADER, Family, fill, pick, register

NAMES = ["EscrowFlow", "DealBook", "TradeEscrow", "SettlementFSM", "EscrowState", "DealMachine", "PactLedger"]
HOUR = 3600
FUND = ["fund", "deposit", "lockFunds", "payIn"]
DELIVER = ["deliver", "markDelivered", "confirmShipment", "handOver"]
RELEASE = ["release", "approve", "settleToSeller", "payout"]
DISPUTE = ["dispute", "raiseDispute", "contest", "openCase"]
RESOLVE = ["resolve", "rule", "closeCase", "arbitrate"]
CANCEL = ["cancel", "abort", "voidDeal", "revoke"]
REFUND = ["claimRefund", "reclaim", "refundAfterTimeout", "recoverFunds"]

CONTRACT = """/// @title $title
/// @notice Bookkeeping record for an off-chain escrow deal. No funds move through this contract: it only
/// records the agreed amount, the three parties and the phase of the deal.
/// @dev Phases: Created(0) -> Funded(1) -> Delivered(2) -> Released(3), Funded|Delivered -> Disputed(4) ->
/// Resolved(5), and Created -> Cancelled(6). Checks run phase first ("state"), then caller ("role"), then
/// clock ("time"). Amounts are never transferred.$cancel_doc$refund_doc$late_doc
contract $C {
    enum Phase { Created, Funded, Delivered, Released, Disputed, Resolved, Cancelled }

    address public immutable buyer;
    address public immutable seller;
    address public immutable arbiter;
    uint256 public immutable amount;
    uint256 public immutable deadline;

    Phase public phase;
    uint256 public fundedAt;
    uint256 public deliveredAt;

    event Funded(address indexed by, uint256 amount);
    event Delivered(address indexed by);
    event Released(address indexed by);
    event Disputed(address indexed by);
    event Resolved(address indexed by);
    event Cancelled(address indexed by);

    constructor(address buyer_, address seller_, address arbiter_, uint256 value, uint256 window) {
        require(buyer_ != address(0) && seller_ != address(0) && arbiter_ != address(0), "party");
        require(value > 0, "amount");
        require(window > 0, "window");
        buyer = buyer_;
        seller = seller_;
        arbiter = arbiter_;
        amount = value;
        deadline = block.timestamp + window;
    }

    function $fund() external {
        require(phase == Phase.Created, "state");
        require(msg.sender == buyer, "role");
        require(block.timestamp <= deadline, "time");
        phase = Phase.Funded;
        fundedAt = block.timestamp;
        emit Funded(msg.sender, amount);
    }

    function $deliver() external {
        require(phase == Phase.Funded, "state");
        require(msg.sender == seller, "role");$deliver_time
        phase = Phase.Delivered;
        deliveredAt = block.timestamp;
        emit Delivered(msg.sender);
    }

    function $release() external {
        require(phase == Phase.Delivered, "state");
        require(msg.sender == buyer, "role");
        phase = Phase.Released;
        emit Released(msg.sender);
    }

    function $dispute() external {
        require(phase == Phase.Funded || phase == Phase.Delivered, "state");
        require(msg.sender == buyer || msg.sender == seller$arbiter_or, "role");
        phase = Phase.Disputed;
        emit Disputed(msg.sender);
    }

    function $resolve() external {
        require(phase == Phase.Disputed, "state");
        require(msg.sender == arbiter, "role");
        phase = Phase.Resolved;
        emit Resolved(msg.sender);
    }

    function $cancel() external {
        require(phase == Phase.Created, "state");$cancel_check
        phase = Phase.Cancelled;
        emit Cancelled(msg.sender);
    }
$refund_fn
    function isOpen() external view returns (bool) {
        Phase p = phase;
        return p == Phase.Created || p == Phase.Funded || p == Phase.Delivered || p == Phase.Disputed;
    }

    function isPastDeadline() external view returns (bool) {
        return block.timestamp > deadline;
    }
}
"""

REFUND_FN = """
    function $refund() external {
        require(phase == Phase.Funded, "state");
        require(msg.sender == buyer, "role");
        require(block.timestamp > deadline, "time");
        phase = Phase.Cancelled;
        emit Cancelled(msg.sender);
    }
"""

HANDLER = """contract Handler is Test {
    uint8 internal constant CREATED = 0;
    uint8 internal constant FUNDED = 1;
    uint8 internal constant DELIVERED = 2;
    uint8 internal constant RELEASED = 3;
    uint8 internal constant DISPUTED = 4;
    uint8 internal constant RESOLVED = 5;
    uint8 internal constant CANCELLED = 6;

    address public constant BUYER = address(0xB0B1);
    address public constant SELLER = address(0xB0B2);
    address public constant ARBITER = address(0xB0B3);
    address public constant OUTSIDER = address(0xB0B4);
    uint256 public constant AMOUNT = $amount;
    uint256 public constant WINDOW = $window;

    $C public e;
    uint8 public phaseIdx;
    uint256 public fundedAt;
    uint256 public deliveredAt;
    uint256 public stamp;

    constructor() {
        stamp = block.timestamp + WINDOW;
        e = new $C(BUYER, SELLER, ARBITER, AMOUNT, WINDOW);
    }

    function _role(uint256 who) internal pure returns (address) {
        uint256 k = who % 4;
        if (k == 0) return BUYER;
        if (k == 1) return SELLER;
        if (k == 2) return ARBITER;
        return OUTSIDER;
    }

    function $fund(uint256 who) external {
        address a = _role(who);
        if (phaseIdx != CREATED) {
            vm.expectRevert(bytes("state"));
        } else if (a != BUYER) {
            vm.expectRevert(bytes("role"));
        } else if (block.timestamp > stamp) {
            vm.expectRevert(bytes("time"));
        } else {
            vm.prank(a);
            e.$fund();
            phaseIdx = FUNDED;
            fundedAt = block.timestamp;
            return;
        }
        vm.prank(a);
        e.$fund();
    }

    function $deliver(uint256 who) external {
        address a = _role(who);
        if (phaseIdx != FUNDED) {
            vm.expectRevert(bytes("state"));
        } else if (a != SELLER) {
            vm.expectRevert(bytes("role"));
        }$deliver_time_py else {
            vm.prank(a);
            e.$deliver();
            phaseIdx = DELIVERED;
            deliveredAt = block.timestamp;
            return;
        }
        vm.prank(a);
        e.$deliver();
    }

    function $release(uint256 who) external {
        address a = _role(who);
        if (phaseIdx != DELIVERED) {
            vm.expectRevert(bytes("state"));
        } else if (a != BUYER) {
            vm.expectRevert(bytes("role"));
        } else {
            vm.prank(a);
            e.$release();
            phaseIdx = RELEASED;
            return;
        }
        vm.prank(a);
        e.$release();
    }

    function $dispute(uint256 who) external {
        address a = _role(who);
        if (phaseIdx != FUNDED && phaseIdx != DELIVERED) {
            vm.expectRevert(bytes("state"));
        } else if ($dispute_deny) {
            vm.expectRevert(bytes("role"));
        } else {
            vm.prank(a);
            e.$dispute();
            phaseIdx = DISPUTED;
            return;
        }
        vm.prank(a);
        e.$dispute();
    }

    function $resolve(uint256 who) external {
        address a = _role(who);
        if (phaseIdx != DISPUTED) {
            vm.expectRevert(bytes("state"));
        } else if (a != ARBITER) {
            vm.expectRevert(bytes("role"));
        } else {
            vm.prank(a);
            e.$resolve();
            phaseIdx = RESOLVED;
            return;
        }
        vm.prank(a);
        e.$resolve();
    }

    function $cancel(uint256 who) external {
        address a = _role(who);
        if (phaseIdx != CREATED) {
            vm.expectRevert(bytes("state"));
        } else if ($cancel_deny) {
            vm.expectRevert(bytes("$cancel_reason"));
        } else {
            vm.prank(a);
            e.$cancel();
            phaseIdx = CANCELLED;
            return;
        }
        vm.prank(a);
        e.$cancel();
    }
$refund_handler
    function advance(uint256 dt) external {
        vm.warp(block.timestamp + bound(dt, 0, 1 days));
    }
}
"""

REFUND_HANDLER = """
    function $refund(uint256 who) external {
        address a = _role(who);
        if (phaseIdx != FUNDED) {
            vm.expectRevert(bytes("state"));
        } else if (a != BUYER) {
            vm.expectRevert(bytes("role"));
        } else if (block.timestamp <= stamp) {
            vm.expectRevert(bytes("time"));
        } else {
            vm.prank(a);
            e.$refund();
            phaseIdx = CANCELLED;
            return;
        }
        vm.prank(a);
        e.$refund();
    }
"""

GYM = """contract GymTest is Test {
    Handler h;
    $C e;

    event Funded(address indexed by, uint256 amount);

    function setUp() public {
        h = new Handler();
        e = h.e();
        targetContract(address(h));
    }

    function _check() internal view {
        uint8 p = h.phaseIdx();
        assertEq(uint8(e.phase()), p);
        assertEq(e.fundedAt(), h.fundedAt());
        assertEq(e.deliveredAt(), h.deliveredAt());
        assertEq(e.deadline(), h.stamp());
        assertEq(e.amount(), h.AMOUNT());
        assertEq(e.buyer(), h.BUYER());
        assertEq(e.seller(), h.SELLER());
        assertEq(e.arbiter(), h.ARBITER());
        assertEq(e.isPastDeadline(), block.timestamp > h.stamp());
        assertEq(e.isOpen(), p == 0 || p == 1 || p == 2 || p == 4);
    }

    function invariant_matchesModel() public view {
        _check();
    }

    function invariant_terminalPhasesClosed() public view {
        uint8 p = h.phaseIdx();
        if (p == 3 || p == 5 || p == 6) assertFalse(e.isOpen());
        if (p == 1 || p == 2 || p == 3) assertTrue(e.fundedAt() > 0);
        if (p == 2 || p == 3) assertGe(e.deliveredAt(), e.fundedAt());
        if (p == 0 || p == 6) assertEq(e.deliveredAt(), 0);
    }

    function test_happyPath() public {
        vm.expectEmit(true, false, false, true, address(e));
        emit Funded(h.BUYER(), h.AMOUNT());
        vm.prank(h.BUYER());
        e.$fund();
        assertEq(uint8(e.phase()), 1);
        assertEq(e.fundedAt(), 1);
        vm.warp(h.stamp() - 10);
        vm.prank(h.SELLER());
        e.$deliver();
        assertEq(uint8(e.phase()), 2);
        assertEq(e.deliveredAt(), h.stamp() - 10);
        vm.prank(h.BUYER());
        e.$release();
        assertEq(uint8(e.phase()), 3);
        assertFalse(e.isOpen());
    }

    function test_doubleFundReverts() public {
        vm.prank(h.SELLER());
        vm.expectRevert(bytes("state"));
        e.$deliver();
        vm.prank(h.BUYER());
        e.$fund();
        vm.prank(h.BUYER());
        vm.expectRevert(bytes("state"));
        e.$fund();
        vm.prank(h.SELLER());
        e.$deliver();
        vm.prank(h.SELLER());
        vm.expectRevert(bytes("state"));
        e.$deliver();
    }

    function test_roleChecks() public {
        vm.prank(h.SELLER());
        vm.expectRevert(bytes("role"));
        e.$fund();
        vm.prank(h.OUTSIDER());
        vm.expectRevert(bytes("role"));
        e.$fund();
        vm.prank(h.BUYER());
        e.$fund();
        vm.prank(h.BUYER());
        vm.expectRevert(bytes("role"));
        e.$deliver();
        vm.prank(h.SELLER());
        e.$deliver();
        vm.prank(h.SELLER());
        vm.expectRevert(bytes("role"));
        e.$release();
        vm.prank(h.BUYER());
        e.$release();
        vm.prank(h.OUTSIDER());
        vm.expectRevert(bytes("state"));
        e.$release();
    }

    function test_deadlineAllowsFundingOnTheLastSecond() public {
        vm.warp(h.stamp());
        vm.prank(h.BUYER());
        e.$fund();
        assertEq(uint8(e.phase()), 1);
        assertFalse(e.isPastDeadline());
    }

    function test_deadlineBlocksFundingAfter() public {
        vm.warp(h.stamp() + 1);
        assertTrue(e.isPastDeadline());
        vm.prank(h.BUYER());
        vm.expectRevert(bytes("time"));
        e.$fund();
        assertEq(uint8(e.phase()), 0);
    }

    function test_disputeAndResolve() public {
        vm.prank(h.BUYER());
        e.$fund();
        vm.prank(h.OUTSIDER());
        vm.expectRevert(bytes("role"));
        e.$dispute();
        vm.prank(h.SELLER());
        e.$dispute();
        assertEq(uint8(e.phase()), 4);
        vm.prank(h.BUYER());
        vm.expectRevert(bytes("role"));
        e.$resolve();
        vm.prank(h.ARBITER());
        e.$resolve();
        assertEq(uint8(e.phase()), 5);
        assertFalse(e.isOpen());
    }

    function test_disputeNeedsFundedOrDelivered() public {
        vm.prank(h.BUYER());
        vm.expectRevert(bytes("state"));
        e.$dispute();
        vm.prank(h.ARBITER());
        vm.expectRevert(bytes("state"));
        e.$resolve();
    }
    function test_constructorChecks() public {
        address b = h.BUYER();
        address s = h.SELLER();
        address ar = h.ARBITER();
        vm.expectRevert(bytes("party"));
        new $C(address(0), s, ar, 1, 1);
        vm.expectRevert(bytes("party"));
        new $C(b, address(0), ar, 1, 1);
        vm.expectRevert(bytes("party"));
        new $C(b, s, address(0), 1, 1);
        vm.expectRevert(bytes("amount"));
        new $C(b, s, ar, 0, 1);
        vm.expectRevert(bytes("window"));
        new $C(b, s, ar, 1, 0);
        $C fresh = new $C(b, s, ar, 7, 2500);
        assertEq(fresh.deadline(), block.timestamp + 2500);
        assertEq(fresh.amount(), 7);
        assertEq(uint8(fresh.phase()), 0);
        assertTrue(fresh.isOpen());
    }
$cancel_test$refund_test}
"""

CANCEL_DOC = {
    "auto": " Cancelling is open to anyone, but only strictly after the deadline.",
    "buyer": " Only the buyer may cancel, at any time.",
    "both": " The buyer or the seller may cancel, at any time.",
}

REFUND_DOC = " After the deadline, the buyer may reclaim a funded deal with $refundName, which ends it as Cancelled."
LATE_DOC = " Delivery must happen no later than the deadline."

CANCEL_TEST = {
    "auto": """
    function test_cancelOnlyAfterDeadline() public {
        vm.warp(h.stamp());
        vm.prank(h.OUTSIDER());
        vm.expectRevert(bytes("time"));
        e.$cancel();
        vm.warp(h.stamp() + 1);
        vm.prank(h.OUTSIDER());
        e.$cancel();
        assertEq(uint8(e.phase()), 6);
        assertFalse(e.isOpen());
    }
""",
    "buyer": """
    function test_cancelBuyerOnly() public {
        vm.prank(h.SELLER());
        vm.expectRevert(bytes("role"));
        e.$cancel();
        vm.prank(h.OUTSIDER());
        vm.expectRevert(bytes("role"));
        e.$cancel();
        vm.warp(h.stamp() + 1);
        vm.prank(h.BUYER());
        e.$cancel();
        assertEq(uint8(e.phase()), 6);
        assertFalse(e.isOpen());
    }
""",
    "both": """
    function test_cancelBuyerOrSeller() public {
        vm.prank(h.OUTSIDER());
        vm.expectRevert(bytes("role"));
        e.$cancel();
        vm.warp(h.stamp() + 3 days);
        vm.prank(h.SELLER());
        e.$cancel();
        assertEq(uint8(e.phase()), 6);
        assertFalse(e.isOpen());
    }
""",
}

REFUND_TEST = """
    function test_refundOnlyAfterDeadline() public {
        vm.prank(h.BUYER());
        e.$fund();
        vm.prank(h.BUYER());
        vm.expectRevert(bytes("time"));
        e.$refund();
        vm.warp(h.stamp() + 1);
        vm.prank(h.SELLER());
        vm.expectRevert(bytes("role"));
        e.$refund();
        vm.prank(h.BUYER());
        e.$refund();
        assertEq(uint8(e.phase()), 6);
        assertEq(e.fundedAt(), 1);
        assertFalse(e.isOpen());
    }
"""

RELEASE_AFTER_DEADLINE_TEST = """
    function test_releaseStillAllowedAfterDeadline() public {
        vm.prank(h.BUYER());
        e.$fund();
        vm.prank(h.SELLER());
        e.$deliver();
        vm.warp(h.stamp() + 2 days);
        vm.prank(h.BUYER());
        e.$release();
        assertEq(uint8(e.phase()), 3);
    }
"""


@register
class EscrowFsm(Family):
    name = "escrow_fsm"

    def render(self, rng):
        auto_cancel = rng.random() < 0.35
        seller_cancel = (not auto_cancel) and rng.random() < 0.4
        arbiter_disputes = rng.random() < 0.35
        timeout_refund = rng.random() < 0.45
        late_ok = rng.random() < 0.5
        amount = rng.choice([7, 15, 100, 1250, 3000])
        window = rng.choice([HOUR, 6 * HOUR, 12 * HOUR, 86400, 2 * 86400])
        n = dict(C=pick(rng, NAMES), fund=pick(rng, FUND), deliver=pick(rng, DELIVER),
                 release=pick(rng, RELEASE), dispute=pick(rng, DISPUTE), resolve=pick(rng, RESOLVE),
                 cancel=pick(rng, CANCEL), refund=pick(rng, REFUND), amount=str(amount), window=str(window))
        cancel_mode = "auto" if auto_cancel else ("both" if seller_cancel else "buyer")
        if auto_cancel:
            cancel_check = '\n        require(block.timestamp > deadline, "time");'
            cancel_deny = "block.timestamp <= stamp"
            cancel_reason = "time"
        else:
            who = "msg.sender == buyer || msg.sender == seller" if seller_cancel else "msg.sender == buyer"
            cancel_check = '\n        require(%s, "role");' % who
            cancel_deny = "a != BUYER && a != SELLER" if seller_cancel else "a != BUYER"
            cancel_reason = "role"
        src = fill(
            CONTRACT, **n,
            title=n["C"],
            cancel_doc=CANCEL_DOC[cancel_mode],
            refund_doc=REFUND_DOC.replace("$refundName", n["refund"]) if timeout_refund else "",
            late_doc="" if late_ok else LATE_DOC,
            deliver_time='\n        require(block.timestamp <= deadline, "time");' if not late_ok else "",
            arbiter_or=" || msg.sender == arbiter" if arbiter_disputes else "",
            cancel_check=cancel_check,
            refund_fn=fill(REFUND_FN, **n) if timeout_refund else "")
        deny = "a != BUYER && a != SELLER && a != ARBITER" if arbiter_disputes else "a != BUYER && a != SELLER"
        handler = fill(HANDLER, **n,
                       deliver_time_py=' else if (block.timestamp > stamp) { vm.expectRevert(bytes("time")); }'
                       if not late_ok else "",
                       dispute_deny=deny, cancel_deny=cancel_deny, cancel_reason=cancel_reason,
                       refund_handler=fill(REFUND_HANDLER, **n) if timeout_refund else "")
        tail = fill(REFUND_TEST, **n) if timeout_refund else fill(RELEASE_AFTER_DEADLINE_TEST, **n)
        gym = fill(GYM, **n, cancel_test=fill(CANCEL_TEST[cancel_mode], **n), refund_test=tail)
        ref = fill(TEST_HEADER, file=f"{n['C']}.sol") + gym + handler
        spec = ("Escrow phase machine over Created/Funded/Delivered/Released/Disputed/Resolved/Cancelled with "
                "buyer, seller and arbiter roles, a deadline and a %s cancel rule." % cancel_mode)
        return n["C"], HEADER + src, ref, spec, {
            "amount": amount, "window": window, "auto_cancel": auto_cancel, "seller_cancel": seller_cancel,
            "arbiter_disputes": arbiter_disputes, "timeout_refund": timeout_refund, "late_delivery_ok": late_ok,
        }
