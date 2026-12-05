"""Weighted proposal tally with frozen voter weights, quorum and a pass rule."""

from __future__ import annotations

from .. import HEADER, TEST_HEADER, Family, fill, pick, register

NAMES = ["BallotTally", "WeightedPoll", "VoteBook", "ProposalTally", "GuildBallot", "QuorumBox", "SignalVote"]
VOTE = ["vote", "castBallot", "makeChoice", "signal"]
CLOSE = ["close", "finalize", "settle", "tallyUp"]
FOR_W = ["forWeight", "yesWeight", "weightFor"]
AGAINST_W = ["againstWeight", "noWeight", "weightAgainst"]
ABSTAIN_W = ["abstainWeight", "abstainTally"]

HOUR = 3600

CONTRACT = """/// @title $title
/// @notice Weighted tally for a single proposal. Voting weights are frozen when the contract is deployed and no
/// tokens move through it.
/// @dev Choice codes: None(0), For(1), Against(2)$abstain_doc. $vote_doc
/// $quorum_doc $pass_doc
contract $C {
    enum Choice { None, For, Against$abstain_enum }
    enum Outcome { Pending, Passed, Failed }

    uint256 public immutable closeAt;
    uint256 public immutable totalWeight;
    uint256 public immutable quorumWeight;

    mapping(address => uint256) public weight;
    mapping(address => Choice) public ballot;

    uint256 public $forW;
    uint256 public $againstW;$abstain_state
    Outcome public outcome;

    event Voted(address indexed voter, uint8 choice, uint256 weight);
    event Closed(uint8 result, uint256 forWeight, uint256 againstWeight);

    constructor(address[] memory voters, uint256[] memory weights, uint256 duration$ctor_params) {
        require(voters.length == weights.length, "length");
        require(duration > 0, "duration");$ctor_req
        uint256 total;
        for (uint256 i = 0; i < voters.length; i++) {
            require(weights[i] > 0, "weight");
            weight[voters[i]] = weights[i];
            total += weights[i];
        }
        totalWeight = total;
        quorumWeight = $quorum_expr;
        closeAt = block.timestamp + duration;
    }

    function $vote(Choice c) external {
        require(block.timestamp < closeAt, "closed");
        uint256 w = weight[msg.sender];
        require(w > 0, "voter");$voted_req
        require(c != Choice.None, "choice");
        _untally(ballot[msg.sender], w);
        ballot[msg.sender] = c;
        _tally(c, w);
        emit Voted(msg.sender, uint8(c), w);
    }

    function _tally(Choice c, uint256 w) internal {
        if (c == Choice.For) $forW += w;
        else if (c == Choice.Against) $againstW += w;$abstain_tally
    }

    function _untally(Choice c, uint256 w) internal {
        if (c == Choice.For) $forW -= w;
        else if (c == Choice.Against) $againstW -= w;$abstain_untally
    }

    function participation() external view returns (uint256) {
        return $forW + $againstW$abstain_sum;
    }

    function isOpen() external view returns (bool) {
        return block.timestamp < closeAt && outcome == Outcome.Pending;
    }

    function $close() external returns (Outcome) {
        require(block.timestamp >= closeAt, "open");
        require(outcome == Outcome.Pending, "finished");
        uint256 turnout = $forW + $againstW$abstain_sum;
        bool approved = $pass_expr;
        outcome = turnout >= quorumWeight && approved ? Outcome.Passed : Outcome.Failed;
        emit Closed(uint8(outcome), $forW, $againstW);
        return outcome;
    }
}
"""

HANDLER = """contract Handler is Test {
    $C public e;
    address public constant OUTSIDER = address(0xDEAD);
    uint256 public constant DURATION = $duration;
    uint256 public constant QNUM = $qnum;
    uint256 public constant QDEN = $qden;
    uint256 public constant PNUM = $pnum;
    uint256 public constant PDEN = $pden;

    address[] internal voters;
    mapping(address => uint256) internal wOf;
    mapping(address => uint8) internal votes;
    uint256[4] internal tall;

    uint256 public totalW;
    uint256 public quorumWeight;
    uint256 public closeAt;
    uint256 public outcome;

    constructor() {
        closeAt = block.timestamp + DURATION;
        address[] memory vs = new address[]($nv);
        uint256[] memory ws = new uint256[]($nv);
$voter_lines
        e = new $C(vs, ws, DURATION$ctor_extra);
        for (uint256 i = 0; i < vs.length; i++) {
            voters.push(vs[i]);
            wOf[vs[i]] = ws[i];
            totalW += ws[i];
        }
        quorumWeight = $handler_quorum;
    }

    function voterCount() external view returns (uint256) {
        return voters.length;
    }

    function voter(uint256 i) external view returns (address) {
        return voters[i];
    }

    function tally(uint256 i) external view returns (uint256) {
        return tall[i];
    }

    function castWeight() external view returns (uint256) {
        return tall[1] + tall[2]$abstain_sum;
    }

    function votesOf(address a) external view returns (uint8) {
        return votes[a];
    }

    function _untally(uint8 c, uint256 w) internal {
        if (c == 1) tall[1] -= w;
        else if (c == 2) tall[2] -= w;$abstain_untally_h
    }

    function _decide() internal view returns (uint8) {
        uint256 turnout = tall[1] + tall[2]$abstain_sum;
        if (turnout < quorumWeight) return 2;
        $decide_return
    }

    function $vote(uint256 who, uint256 choice) external {
        address a = who % (voters.length + 1) == voters.length ? OUTSIDER : voters[who % (voters.length + 1)];
        uint8 c = uint8(bound(choice, 0, $maxc));
        uint8 prev = votes[a];
        if (block.timestamp >= closeAt) {
            vm.expectRevert(bytes("closed"));
        } else if (a == OUTSIDER) {
            vm.expectRevert(bytes("voter"));
        }$voted_branch else if (c == 0) {
            vm.expectRevert(bytes("choice"));
        } else {
            vm.prank(a);
            e.$vote($C.Choice(c));
            _untally(prev, wOf[a]);
            tall[c] += wOf[a];
            votes[a] = c;
            return;
        }
        vm.prank(a);
        e.$vote($C.Choice(c));
    }

    function $close() external {
        if (block.timestamp < closeAt) {
            vm.expectRevert(bytes("open"));
        } else if (outcome != 0) {
            vm.expectRevert(bytes("finished"));
        } else {
            outcome = _decide();
            e.$close();
            return;
        }
        e.$close();
    }

    function advance(uint256 dt) external {
        vm.warp(block.timestamp + bound(dt, 0, 2 days));
    }
}
"""

GYM = """contract GymTest is Test {
    Handler h;
    $C e;

    function setUp() public {
        h = new Handler();
        e = h.e();
        targetContract(address(h));
    }

    function _choice(uint8 c) internal pure returns ($C.Choice) {
        return $C.Choice(c);
    }

    function _check() internal view {
        assertEq(e.$forW(), h.tally(1));
        assertEq(e.$againstW(), h.tally(2));$abstain_check
        assertEq(e.participation(), h.castWeight());
        assertEq(uint8(e.outcome()), h.outcome());
        assertEq(e.closeAt(), h.closeAt());
        assertEq(e.totalWeight(), h.totalW());
        assertEq(e.isOpen(), block.timestamp < h.closeAt() && h.outcome() == 0);
        uint256 n = h.voterCount();
        for (uint256 i = 0; i < n; i++) {
            address v = h.voter(i);
            assertEq(uint8(e.ballot(v)), h.votesOf(v));
        }
    }

    function invariant_matchesModel() public view {
        _check();
    }

    function invariant_ballotsExplainTallies() public view {
        uint256 n = h.voterCount();
        uint256 castW;
        uint256 forW;
        uint256 againstW;
        for (uint256 i = 0; i < n; i++) {
            address v = h.voter(i);
            uint8 c = uint8(e.ballot(v));
            if (c != 0) castW += e.weight(v);
            if (c == 1) forW += e.weight(v);
            if (c == 2) againstW += e.weight(v);
        }
        assertEq(castW, e.participation());
        assertEq(forW, e.$forW());
        assertEq(againstW, e.$againstW());
        if (h.outcome() == 1) assertGe(h.castWeight(), e.quorumWeight());
        if (h.outcome() == 2) assertTrue(!e.isOpen());
    }

    function test_weightsFrozen() public {
        uint256 n = h.voterCount();
        uint256 sum;
        for (uint256 i = 0; i < n; i++) {
            address v = h.voter(i);
            assertGt(e.weight(v), 0);
            sum += e.weight(v);
        }
        assertEq(e.weight(h.OUTSIDER()), 0);
        assertEq(e.totalWeight(), sum);
        assertEq(e.quorumWeight(), h.quorumWeight());
    }

    function test_voteCounts() public {
        address v0 = h.voter(0);
        address v1 = h.voter(1);
        vm.prank(v0);
        e.$vote(_choice(1));
        assertEq(e.$forW(), e.weight(v0));
        assertEq(e.$againstW(), 0);
        assertEq(e.participation(), e.weight(v0));
        vm.prank(v1);
        e.$vote(_choice(2));
        assertEq(e.$againstW(), e.weight(v1));
        assertEq(e.participation(), e.weight(v0) + e.weight(v1));
        vm.prank(h.OUTSIDER());
        vm.expectRevert(bytes("voter"));
        e.$vote(_choice(1));
        vm.prank(h.voter(2));
        vm.expectRevert(bytes("choice"));
        e.$vote(_choice(0));
    }

    function test_voteWindow() public {
        vm.warp(h.closeAt() - 1);
        vm.prank(h.voter(0));
        e.$vote(_choice(1));
        vm.warp(h.closeAt());
        assertFalse(e.isOpen());
        vm.prank(h.voter(1));
        vm.expectRevert(bytes("closed"));
        e.$vote(_choice(1));
    }

    function test_closeWindow() public {
        vm.expectRevert(bytes("open"));
        e.$close();
        vm.warp(h.closeAt());
        uint8 res = uint8(e.$close());
        assertEq(uint8(e.outcome()), res);
        assertTrue(res == 1 || res == 2);
        assertFalse(e.isOpen());
        vm.expectRevert(bytes("finished"));
        e.$close();
    }
$vote_mode_test$quorum_test$fuzz_tests}
"""

VOTE_MODE_ONE_SHOT = """
    function test_voteIsOneShot() public {
        address v0 = h.voter(0);
        vm.prank(v0);
        e.$vote(_choice(1));
        vm.prank(v0);
        vm.expectRevert(bytes("voted"));
        e.$vote(_choice(2));
        assertEq(e.$againstW(), 0);
        assertEq(e.$forW(), e.weight(v0));
    }
"""

VOTE_MODE_CHANGE = """
    function test_voteCanChange() public {
        address v0 = h.voter(0);
        uint256 w = e.weight(v0);
        vm.prank(v0);
        e.$vote(_choice(1));
        vm.prank(v0);
        e.$vote(_choice(2));
        assertEq(e.$forW(), 0);
        assertEq(e.$againstW(), w);
        vm.prank(v0);
        e.$vote(_choice(1));
        assertEq(e.$forW(), w);
        assertEq(e.$againstW(), 0);
        assertEq(e.participation(), w);
    }
"""

QUORUM_TEST = """
    function test_quorumGatesOutcome() public {
        address[] memory vs = new address[](2);
        uint256[] memory ws = new uint256[](2);
        vs[0] = address(0xB100);
        vs[1] = address(0xB200);
        ws[0] = 60;
        ws[1] = 1;
        $C v = new $C(vs, ws, 1$ctor_extra);
        vm.prank(vs[1]);
        v.$vote(_choice(1));
        vm.warp(v.closeAt());
        v.$close();
        assertEq(uint8(v.outcome()), 2);
        assertGt(v.quorumWeight(), 1);
    }
"""

FUZZ = """
    function testFuzz_passRule(uint256 wa, uint256 wb) public {
        wa = bound(wa, 1, 40);
        wb = bound(wb, 1, 40);
        address[] memory vs = new address[](2);
        uint256[] memory ws = new uint256[](2);
        vs[0] = address(0xA100);
        vs[1] = address(0xA200);
        ws[0] = wa;
        ws[1] = wb;
        uint256 start = block.timestamp;
        $C v = new $C(vs, ws, 3$ctor_extra);
        assertEq(v.closeAt(), start + 3);
        assertEq(v.totalWeight(), wa + wb);
        assertEq(v.quorumWeight(), $quorum_expect);
        vm.prank(vs[0]);
        v.$vote(_choice(1));
        vm.prank(vs[1]);
        v.$vote(_choice(2));
        vm.warp(v.closeAt());
        v.$close();
        bool quorate = (wa + wb) >= v.quorumWeight();
        bool approved = $pass_expect;
        assertEq(uint8(v.outcome()), uint8(quorate && approved ? 1 : 2));
    }

    function testFuzz_tallyFollowsBallots(uint256 c0, uint256 c1, uint256 c2) public {
        c0 = bound(c0, 1, $maxc);
        c1 = bound(c1, 1, $maxc);
        c2 = bound(c2, 1, $maxc);
        address v0 = h.voter(0);
        address v1 = h.voter(1);
        address v2 = h.voter(2);
        vm.prank(v0);
        e.$vote(_choice(uint8(c0)));
        vm.prank(v1);
        e.$vote(_choice(uint8(c1)));
        vm.prank(v2);
        e.$vote(_choice(uint8(c2)));
        uint256 f;
        uint256 a;
        if (c0 == 1) f += e.weight(v0);
        if (c0 == 2) a += e.weight(v0);
        if (c1 == 1) f += e.weight(v1);
        if (c1 == 2) a += e.weight(v1);
        if (c2 == 1) f += e.weight(v2);
        if (c2 == 2) a += e.weight(v2);
        assertEq(e.$forW(), f);
        assertEq(e.$againstW(), a);
    }
"""


@register
class TallyVote(Family):
    name = "tally_vote"

    def render(self, rng):
        nv = rng.randint(4, 7)
        weights = [rng.choice([1, 2, 3, 4, 5, 6]) for _ in range(nv)]
        total = sum(weights)
        duration = rng.choice([HOUR, 3 * HOUR, 12 * HOUR, 86400])
        abstain = rng.random() < 0.5
        changeable = rng.random() < 0.45
        qmode = pick(rng, ["none", "abs", "pct", "pct"])
        qnum, qden = pick(rng, [(1, 2), (2, 3), (3, 5), (1, 3)])
        qabs = max(2, (total * 3) // 5)
        if rng.random() < 0.5:
            pnum, pden = 0, 0
        else:
            pnum, pden = pick(rng, [(2, 3), (3, 5), (3, 4)])
        n = dict(C=pick(rng, NAMES), vote=pick(rng, VOTE), close=pick(rng, CLOSE),
                 forW=pick(rng, FOR_W), againstW=pick(rng, AGAINST_W),
                 duration=str(duration), nv=str(nv), maxc="3" if abstain else "2")
        if qmode == "none":
            ctor_params, ctor_req, quorum_expr = "", "", "0"
            handler_quorum = "0"
            quorum_expect = "0"
            ctor_extra = ""
            ctor_extra_t = ""
        elif qmode == "abs":
            ctor_params, ctor_req = ", uint256 quorum", '\n        require(quorum > 0, "quorum");'
            quorum_expr = "quorum"
            handler_quorum = str(qabs)
            quorum_expect = str(qabs)
            ctor_extra = ", %d" % qabs
            ctor_extra_t = ctor_extra
        else:
            ctor_params = ", uint256 numerator, uint256 denominator"
            ctor_req = '\n        require(denominator > 0 && numerator <= denominator, "quorum");'
            quorum_expr = "(total * numerator) / denominator"
            handler_quorum = "totalW * QNUM / QDEN"
            quorum_expect = "(wa + wb) * h.QNUM() / h.QDEN()"
            ctor_extra = ", QNUM, QDEN"
            ctor_extra_t = ", h.QNUM(), h.QDEN()"
        ab = pick(rng, ABSTAIN_W)
        vote_mode = VOTE_MODE_CHANGE if changeable else VOTE_MODE_ONE_SHOT
        opt = dict(abstain_sum=" + " + ab if abstain else "",
                   abstain_check="\n        assertEq(e.%s(), h.tally(3));" % ab if abstain else "")
        hopt = dict(abstain_sum=" + tall[3]" if abstain else "",
                    abstain_untally_h="\n        else if (c == 3) tall[3] -= w;" if abstain else "")
        abstain_doc = ", Abstain(3)" if abstain else ""
        vote_doc = ("One ballot per voter; a later ballot replaces the earlier one." if changeable
                    else "Each voter may vote once.")
        quorum_doc = {
            "none": "There is no quorum: turnout never blocks a result.",
            "abs": "The result only counts when at least %d total weight has voted." % qabs,
            "pct": "The result only counts when at least %d/%d of the total weight has voted." % (qnum, qden),
        }[qmode]
        pass_doc = ("A proposal passes when the for weight strictly exceeds the against weight; ties fail."
                    if pnum == 0 else
                    "A proposal passes when the for weight is at least %d/%d of the for plus against weight; "
                    "abstentions count towards quorum but not towards this fraction." % (pnum, pden))
        src = fill(CONTRACT, **n,
                   title=n["C"], abstain_doc=abstain_doc,
                   abstain_enum=", Abstain" if abstain else "",
                   abstain_state="\n    uint256 public %s;" % ab if abstain else "",
                   abstain_tally="\n        else if (c == Choice.Abstain) %s += w;" % ab if abstain else "",
                   abstain_untally="\n        else if (c == Choice.Abstain) %s -= w;" % ab if abstain else "",
                   abstain_sum=opt["abstain_sum"], abstain_check=opt["abstain_check"],
                   abstain_untally_h="\n        else if (c == 3) tall[3] -= w;" if abstain else "",
                   quorum_doc=quorum_doc, pass_doc=pass_doc, vote_doc=vote_doc,
                   ctor_params=ctor_params, ctor_req=ctor_req, quorum_expr=quorum_expr,
                   pass_expr=("%s > %s" % (n["forW"], n["againstW"]) if pnum == 0 else
                              "%s * %d >= (%s + %s) * %d" % (n["forW"], pden, n["forW"], n["againstW"], pnum)),
                   voted_req='\n        require(ballot[msg.sender] == Choice.None, "voted");' if not changeable else "")
        voter_lines = "\n".join("        vs[%d] = address(0x%03d); ws[%d] = %d;" % (i, 0x101 + i, i, w)
                                for i, w in enumerate(weights))
        handler = fill(HANDLER, **n, voter_lines=voter_lines, ctor_extra=ctor_extra, **hopt,
                       handler_quorum=handler_quorum, qnum=str(qnum), qden=str(qden),
                       pnum=str(pnum or 1), pden=str(pden or 1),
                       voted_branch=' else if (prev != 0) {\n            vm.expectRevert(bytes("voted"));\n        }'
                       if not changeable else "",
                       decide_return=("return tall[1] > tall[2] ? 1 : 2;" if pnum == 0 else
                                      "return tall[1] * PDEN >= (tall[1] + tall[2]) * PNUM ? 1 : 2;"))
        quorum_test = fill(QUORUM_TEST, **n, ctor_extra=ctor_extra_t) if qmode != "none" else ""
        fuzz = fill(FUZZ, **n, ctor_extra=ctor_extra_t, quorum_expect=quorum_expect,
                    pass_expect=("wa > wb" if pnum == 0 else
                                 "wa * %d >= (wa + wb) * %d" % (pden, pnum)))
        gym = fill(GYM, **n, vote_mode_test=fill(vote_mode, **n), quorum_test=quorum_test, fuzz_tests=fuzz, **opt)
        ref = fill(TEST_HEADER, file=f"{n['C']}.sol") + gym + handler
        spec = ("Weighted proposal ballot over %d frozen voters (total weight %d), %s quorum, %s pass rule."
                % (nv, total, qmode, "majority" if pnum == 0 else "%d/%d supermajority" % (pnum, pden)))
        return n["C"], HEADER + src, ref, spec, {
            "voters": nv, "weights": weights, "duration": duration, "abstain": abstain,
            "changeable": changeable, "quorum": qmode, "quorum_abs": qabs if qmode == "abs" else None,
            "quorum_frac": [qnum, qden] if qmode == "pct" else None,
            "pass_frac": [pnum, pden] if pnum else "majority",
        }
