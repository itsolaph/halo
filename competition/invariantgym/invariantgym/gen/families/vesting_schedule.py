"""A fixed grant of abstract units that vests over time, with an optional cliff and optional revocation."""

from __future__ import annotations

from .. import HEADER, TEST_HEADER, Family, fill, pick, register

NAMES = ["VestingGrant", "ReleaseSchedule", "CliffGrant", "GrantLedger", "UnlockCurve", "AllocationBook",
         "VestTrack", "EmissionGrant"]
CLAIM = ["claim", "release", "withdraw", "collect"]
VESTED = ["vested", "vestedAmount", "totalVested"]
CLAIMABLE = ["claimable", "available", "unclaimed"]
VESTED_AT = ["vestedAt", "vestedAtTime", "accruedAt"]

CONTRACT = """/// @title $C
/// @notice Bookkeeping for a grant of $total abstract units released over $dur seconds. The schedule starts
/// at the deployment timestamp (stored in `start`); `total` and `duration` are fixed at deployment.
/// $mode_doc$cliff_doc
/// $claim_doc claimable() reports vested() - claimed(). No more than `total` units ever vest, and the
/// constructor reverts with "amount" when the grant is zero.$revoke_doc
contract $C {
    uint256 public immutable total;
    uint256 public immutable start;
    uint256 public immutable duration;
    uint256 public claimed;$revoke_state$owner_state

    constructor(uint256 amount) {
        require(amount > 0, "amount");
        total = amount;
        start = block.timestamp;
        duration = $dur;$owner_init
    }

    /// @notice Units vested at timestamp `t`, in whole units (every division floors).
    function $fat(uint256 t) public view returns (uint256) {
        uint256 at = t;$freeze
        if (at < start + $cliff) return 0;
        uint256 elapsed = at - start;
        if (elapsed > duration) elapsed = duration;
$body
    }

    /// @notice Units vested right now.
    function $fv() external view returns (uint256) {
        return $fat(block.timestamp);
    }

    /// @notice Units that can be claimed right now.
    function $fc() external view returns (uint256) {
        return $fat(block.timestamp) - claimed;
    }

    /// @notice Records the units vested since the previous claim and returns how many were added.
    function $claim() external returns (uint256 amount) {
        amount = $fat(block.timestamp) - claimed;
$nothing
        claimed += amount;
    }$revoke_fn
}
"""

BODY = {
    ("linear", "muldiv"): "        return $total * elapsed / $dur;",
    ("linear", "perunit"): "        uint256 rate = $total / $dur;\n        return rate * elapsed;",
    ("stepped", "muldiv"): ("        uint256 k = elapsed / $plen;\n"
                            "        if (k > $periods) k = $periods;\n"
                            "        return $total * k / $periods;"),
    ("stepped", "perunit"): ("        uint256 k = elapsed / $plen;\n"
                             "        if (k > $periods) k = $periods;\n"
                             "        uint256 per = $total / $periods;\n"
                             "        return per * k;"),
}

REF = """contract Handler is Test {
    uint256 internal constant TOTAL = $total;
    uint256 internal constant DUR = $dur;
    $C public target;
    uint256 public clock;
    uint256 public claimedUnits;$rev_state

    constructor() {
        vm.warp($start);
        clock = $start;
        target = new $C($total);
    }

    function advance(uint256 dt) external {
        dt = bound(dt, 0, $step);
        clock += dt;
        vm.warp(clock);
    }

    function finish() external {
        clock = $start + $dur + 1;
        vm.warp(clock);
    }

    function claim() external {
        uint256 due = vestedAt(clock) - claimedUnits;
$h_nothing
        uint256 got = target.$claim();
        assertEq(got, due);
        claimedUnits += got;
    }$h_revoke

    function vestedAt(uint256 t) public view returns (uint256) {
        uint256 at = t;$h_freeze
        if (at < $start + $cliff) return 0;
        uint256 elapsed = at - $start;
        if (elapsed > $dur) elapsed = $dur;
$h_body
    }

    function modelVested() external view returns (uint256) {
        return vestedAt(clock);
    }

    function modelClaimable() external view returns (uint256) {
        return vestedAt(clock) - claimedUnits;
    }
}
"""

GYM = """contract GymTest is Test {
    Handler h;
    $C q;

    function setUp() public {
        h = new Handler();
        q = h.target();
        targetContract(address(h));
    }

    function invariant_matchesModel() public view {
        assertEq(q.$fv(), h.modelVested());
        assertEq(q.$fc(), h.modelClaimable());
        assertEq(q.claimed(), h.claimedUnits());
        assertLe(q.claimed(), q.$fv());
    }

    function invariant_curve() public view {
        for (uint256 i = 0; i <= 4; i++) {
            uint256 t = $start + ($dur * i) / 4;
            assertEq(q.$fat(t), h.vestedAt(t));
        }
        assertEq(q.$fat($past_end), h.vestedAt($past_end));
    }$frozen_inv

$tests
}
"""


@register
class VestingSchedule(Family):
    name = "vesting_schedule"

    def render(self, rng):
        dur = pick(rng, [86400, 172800, 259200, 604800])
        k = rng.randint(2, 12)
        r = rng.randint(dur // 5, dur // 2)
        mode = pick(rng, ["linear", "stepped"])
        periods = rng.randint(2, 8) if mode == "stepped" else 0
        total = dur * k + r
        for _ in range(12):
            if mode == "linear" or total % periods != 0:
                break
            total += 1
        rounding = pick(rng, ["muldiv", "perunit"])
        has_cliff = rng.random() < 0.55
        cliff = pick(rng, [dur // 4, dur // 3]) if has_cliff else 0
        revocable = rng.random() < 0.5
        zero_when_nothing = rng.random() < 0.35
        plen = dur // periods if periods else 0
        start = rng.choice([1_000_000, 1_700_000_000, 5_000_000])

        n = dict(C=pick(rng, NAMES), claim=pick(rng, CLAIM), fv=pick(rng, VESTED),
                 fc=pick(rng, CLAIMABLE), fat=pick(rng, VESTED_AT), dur=str(dur),
                 start=str(start), total=str(total), cliff=str(cliff),
                 periods=str(periods), plen=str(plen))

        def vested_at(t):
            if t < start + cliff:
                return 0
            el = t - start
            if el > dur:
                el = dur
            if mode == "linear":
                if rounding == "muldiv":
                    return total * el // dur
                return (total // dur) * el
            kk = el // plen
            if kk > periods:
                kk = periods
            if rounding == "muldiv":
                return total * kk // periods
            return (total // periods) * kk

        mode_doc = {
            ("linear", "muldiv"): ("Release is linear: at time t the vested amount is total * (t - start) / "
                                   "duration, floored; times past the end vest exactly `total`."),
            ("linear", "perunit"): ("Release is linear: at time t the vested amount is (total / duration) * "
                                    "(t - start), floored; times past the end vest the same as the end, and the "
                                    "remainder of total / duration never vests."),
            ("stepped", "muldiv"): (f"Release is stepped: the duration is split into {periods} equal windows of "
                                    f"{plen} seconds each; at time t the vested amount is total * k / {periods}, "
                                    f"floored, where k is the number of whole windows elapsed, capped at "
                                    f"{periods}."),
            ("stepped", "perunit"): (f"Release is stepped: the duration is split into {periods} equal windows of "
                                     f"{plen} seconds each; at time t the vested amount is (total / {periods}) * "
                                     f"k, floored, where k is the number of whole windows elapsed, capped at "
                                     f"{periods}, so the remainder of total / {periods} never vests."),
        }[(mode, rounding)]
        cliff_doc = ("" if not has_cliff else
                     f" Nothing vests before start + {cliff} seconds; once that cliff passes the ordinary curve "
                     f"applies from start (the cliff does not restart the curve).")
        claim_doc = ("claim() moves no assets: it records the units vested since the previous claim by adding "
                     "them to claimed, and returns the amount added.")
        if zero_when_nothing:
            claim_doc += " When nothing is claimable it returns 0 and changes no state."
        else:
            claim_doc += ' When nothing is claimable it reverts with "nothing".'
        revoke_doc = ("" if not revocable else
                      " The owner (the deployer) may call revoke() once: it freezes the vested amount at the "
                      "revocation timestamp, unvested units never vest afterwards, a second revoke reverts with "
                      '"revoked" and revoking from another address reverts with "owner".')

        if zero_when_nothing:
            nothing = "        if (amount == 0) return 0;"
            none_claim = "        assertEq(q.$claim(), 0);"
        else:
            nothing = '        require(amount > 0, "nothing");'
            none_claim = '        vm.expectRevert(bytes("nothing"));\n        q.$claim();'
        revoke_state = "\n    uint256 public revokedAt;" if revocable else ""
        owner_state = "\n    address public immutable owner;" if revocable else ""
        owner_init = "\n        owner = msg.sender;" if revocable else ""
        freeze = "\n        if (revokedAt != 0 && at > revokedAt) at = revokedAt;" if revocable else ""
        h_freeze = "\n        if (revAt != 0 && at > revAt) at = revAt;" if revocable else ""
        body = fill(BODY[(mode, rounding)], total="total", dur="duration",
                    periods=str(periods), plen=str(plen))
        h_body = fill(BODY[(mode, rounding)], total="TOTAL", dur="DUR",
                      periods=str(periods), plen=str(plen))
        revoke_fn = "" if not revocable else (
            "\n\n    /// @notice Freezes the schedule at the current time.\n"
            "    function revoke() external {\n"
            '        require(msg.sender == owner, "owner");\n'
            '        require(revokedAt == 0, "revoked");\n'
            "        revokedAt = block.timestamp;\n"
            "    }")

        src = fill(CONTRACT, **n, mode_doc=mode_doc, cliff_doc=cliff_doc, claim_doc=claim_doc,
                   revoke_doc=revoke_doc, nothing=nothing, body=body, freeze=freeze,
                   revoke_state=revoke_state, owner_state=owner_state, owner_init=owner_init,
                   revoke_fn=revoke_fn)

        # ---- reference suite ----
        if zero_when_nothing:
            h_nothing = ('        if (due == 0) {\n            assertEq(target.$claim(), 0);\n'
                         '            return;\n        }')
        else:
            h_nothing = ('        if (due == 0) {\n            vm.expectRevert(bytes("nothing"));\n'
                         '            target.$claim();\n            return;\n        }')
        h_revoke = ("" if not revocable else
                    "\n\n    function revoke() external {\n        target.revoke();\n        revAt = clock;\n    }")
        ref = fill(TEST_HEADER, file=f"{n['C']}.sol") + fill(
            REF, **n, step=str(max(1, dur // 6)), h_nothing=fill(h_nothing, **n),
            h_revoke=h_revoke, h_freeze=h_freeze, h_body=h_body,
            rev_state="\n    uint256 public revAt;" if revocable else "")

        # deterministic expectations
        past_end = start + dur + 999
        e_mid = vested_at(start + dur // 2)
        e_end = vested_at(start + dur)
        e_third = vested_at(start + dur // 3)
        points = [(start - 1, vested_at(start - 1)), (start, vested_at(start))]
        if has_cliff:
            points += [(start + cliff - 1, 0), (start + cliff, vested_at(start + cliff))]
        else:
            points += [(start + dur // 8, vested_at(start + dur // 8))]
        points += [(start + dur // 4, vested_at(start + dur // 4)),
                   (start + dur // 2, e_mid),
                   (start + dur - 1, vested_at(start + dur - 1)),
                   (start + dur, e_end),
                   (past_end, e_end)]
        curve = "\n".join(f"        vm.warp({t});\n        assertEq(q.{n['fv']}(), {v});" for t, v in points)
        curve += "\n" + "\n".join(
            f"        assertEq(q.{n['fat']}({t}), {v});"
            for t, v in [(start, vested_at(start)), (start + dur // 2, e_mid), (past_end, e_end)])

        claim_again = (f'        assertEq(q.$claim(), 0);' if zero_when_nothing else
                       '        vm.expectRevert(bytes("nothing"));\n        q.$claim();')
        at_mid = start + dur // 2
        probe = start + cliff - 1 if has_cliff else start - 1
        after = start + cliff if has_cliff else start
        edge_name = "test_cliff" if has_cliff else "test_beforeStart"
        edge = fill(f"""    function test_edge() public {{
        vm.warp({probe});
        assertEq(q.$fv(), 0);
{none_claim}
        vm.warp({after});
        assertEq(q.$fv(), {vested_at(after)});
    }}""", **n).replace("test_edge", edge_name)
        revoke_test = ""
        if revocable:
            revoke_test = fill(f"""
    function test_revoke() public {{
        vm.warp({start + dur // 3});
        vm.prank(address(0xBEEF));
        vm.expectRevert(bytes("owner"));
        q.revoke();
        vm.prank(address(h));
        q.revoke();
        vm.warp({past_end});
        assertEq(q.$fv(), {e_third});
        assertEq(q.$claim(), {e_third});
        vm.prank(address(h));
        vm.expectRevert(bytes("revoked"));
        q.revoke();
    }}""", **n)
        tests = fill(f"""    function test_claimFlow() public {{
        vm.warp({at_mid});
        assertEq(q.$fc(), {e_mid});
        assertEq(q.$claim(), {e_mid});
        assertEq(q.claimed(), {e_mid});
{claim_again}
        vm.warp({start + dur});
        assertEq(q.$claim(), {e_end - e_mid});
        assertEq(q.claimed(), {e_end});
    }}

    function test_curve() public {{
{curve}
    }}

{edge}

    function test_zeroGrant() public {{
        vm.expectRevert(bytes("amount"));
        new $C(0);
    }}{revoke_test}""", **n)
        frozen_inv = ("""
    function invariant_frozenAfterRevoke() public view {
        if (h.revAt() == 0) return;
        assertEq(q.$fv(), q.$fat(h.revAt()));
    }""" if revocable else "")
        gym = fill(GYM, **n, past_end=str(past_end), frozen_inv=fill(frozen_inv, **n), tests=tests)
        return n["C"], HEADER + src, ref + gym, "", {
            "mode": mode, "periods": periods, "cliff": cliff, "rounding": rounding,
            "revocable": revocable, "zero_when_nothing": zero_when_nothing,
            "duration": dur, "total": total, "start": start}
