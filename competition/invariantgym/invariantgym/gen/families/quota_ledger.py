"""Per-account quota bookkeeping: owner grants units, accounts spend them, delegates get allowances."""

from __future__ import annotations

from .. import HEADER, TEST_HEADER, Family, fill, pick, register

NAMES = ["QuotaLedger", "QuotaBook", "SpendLedger", "AllowanceLedger", "BudgetBook", "QuotaRegistry",
         "UnitLedger", "CreditBook"]
GRANT = ["grant", "issue", "allocate", "assign"]
SPEND = ["spend", "consume", "draw", "use"]
SPEND_FROM = ["spendFrom", "spendOnBehalf", "drawFrom", "delegateSpend"]
APPROVE = ["approve", "setAllowance", "authorize", "delegate"]
BAL = ["balanceOf", "quotaOf", "remaining", "available"]
SPENT_BY = ["spentBy", "usedBy", "spentOf"]
ALLOW_OF = ["allowanceOf", "allowance", "delegated"]
TOTAL_G = ["totalGranted", "totalIssued", "grantedTotal"]
TOTAL_S = ["totalSpent", "spentTotal", "consumedTotal"]

CONTRACT = """/// @title $C
/// @notice Abstract quota bookkeeping over "units" (no token and no ETH ever move). The deployer is `owner`.
/// $grant_doc
/// $over_doc
/// $allow_doc$sentinel_doc$cap_doc
/// Accounting: $tg() counts units issued net of replacements and $ts() counts units consumed,
/// so $tg() - $ts() always equals the sum of every account's remaining quota.
contract $C {
    address public immutable owner;
    mapping(address => uint256) private _quota;
    mapping(address => uint256) private _spent;
    mapping(address => mapping(address => uint256)) private _allow;
    uint256 public $tg;
    uint256 public $ts;$const

    constructor() {
        owner = msg.sender;
    }

    /// @notice Remaining quota of `a`.
    function $bal(address a) external view returns (uint256) {
        return _quota[a];
    }

    /// @notice Units `a` has consumed so far.
    function $spentBy(address a) external view returns (uint256) {
        return _spent[a];
    }

    /// @notice Units `b` may still spend out of `a`'s quota.
    function $allowOf(address a, address b) external view returns (uint256) {
        return _allow[a][b];
    }

    /// @notice Grants quota to `a`; only the owner may call this.
    function $grant(address a, uint256 units) external {
        require(msg.sender == owner, "owner");
        uint256 cur = _quota[a];
        uint256 next = $next_expr;$cap_check
        $tg = $tg - cur + next;
        _quota[a] = next;
    }

    /// @notice Spends `units` of the caller's quota and returns the units consumed.
    function $spend(uint256 units) external returns (uint256) {
        return _spend(msg.sender, units);
    }

    /// @notice Lets `spender` spend up to `units` of the caller's quota.
    function $approve(address spender, uint256 units) external {
        _allow[msg.sender][spender] = units;
    }

    /// @notice Spends `units` out of `from` using the caller's allowance.
    function $spendFrom(address from, uint256 units) external returns (uint256) {
        uint256 allowed = _allow[from][msg.sender];
$allow_check
        uint256 used = _spend(from, units);
$allow_dec
        return used;
    }

    function _spend(address a, uint256 units) internal returns (uint256) {
        uint256 bal = _quota[a];
$over_branch
        _quota[a] = bal - units;
        _spent[a] += units;
        $ts += units;
        return units;
    }
}
"""

REF_HEAD = """contract Handler is Test {
    $C public target;
    address[4] internal actors;
    uint256[4] internal quota;
    uint256[4] internal spent;
    uint256[4][4] internal allow;
    uint256 public granted;
    uint256 public used;

    constructor() {
        target = new $C();
        actors[0] = address(0xA11CE);
        actors[1] = address(0xB0B);
        actors[2] = address(0xCA401);
        actors[3] = address(0xDA7A);
    }

    function actor(uint256 i) external view returns (address) {
        return actors[i];
    }

    function quotaOf(uint256 i) external view returns (uint256) {
        return quota[i];
    }

    function spentOf(uint256 i) external view returns (uint256) {
        return spent[i];
    }

    function allowOf(uint256 i, uint256 j) external view returns (uint256) {
        return allow[i][j];
    }

    function grant(uint256 who, uint256 units) external {
        who = bound(who, 0, 3);
        units = bound(units, 0, 9000);
        uint256 cur = quota[who];
        uint256 next = $h_next;
$h_cap
        target.$grant(actors[who], units);
        granted = granted - cur + next;
        quota[who] = next;
    }

    function spend(uint256 who, uint256 units) external {
        who = bound(who, 0, 3);
        units = bound(units, 0, 9000);
        uint256 bal = quota[who];
        if (units > bal) {$h_over
        }
        vm.prank(actors[who]);
        assertEq(target.$spend(units), units);
        quota[who] = bal - units;
        spent[who] += units;
        used += units;
    }

    function approve(uint256 from, uint256 spender, uint256 units) external {
        from = bound(from, 0, 3);
        spender = bound(spender, 0, 3);
        units = bound(units, 0, 9000);
        vm.prank(actors[from]);
        target.$approve(actors[spender], units);
        allow[from][spender] = units;
    }

    function approveUnlimited(uint256 from, uint256 spender) external {
        from = bound(from, 0, 3);
        spender = bound(spender, 0, 3);
        vm.prank(actors[from]);
        target.$approve(actors[spender], type(uint256).max);
        allow[from][spender] = type(uint256).max;
    }

$spend_from
}

contract GymTest is Test {
    Handler h;
    $C q;

    function setUp() public {
        h = new Handler();
        q = h.target();
        targetContract(address(h));
    }

    function invariant_matchesModel() public view {
        uint256 sum;
        for (uint256 i = 0; i < 4; i++) {
            assertEq(q.$bal(h.actor(i)), h.quotaOf(i));
            assertEq(q.$spentBy(h.actor(i)), h.spentOf(i));
            sum += h.quotaOf(i);
        }
        assertEq(q.$tg(), h.granted());
        assertEq(q.$ts(), h.used());
        assertEq(q.$tg() - q.$ts(), sum);
    }

    function invariant_allowances() public view {
        for (uint256 i = 0; i < 4; i++) {
            for (uint256 j = 0; j < 4; j++) {
                assertEq(q.$allowOf(h.actor(i), h.actor(j)), h.allowOf(i, j));
            }
        }
    }
$tests}
"""

SPEND_FROM_UNLIMITED = """    function spendFrom(uint256 from, uint256 spender, uint256 units) external {
        from = bound(from, 0, 3);
        spender = bound(spender, 0, 3);
        units = bound(units, 0, 9000);
        uint256 allowed = allow[from][spender];
        bool unlimited = allowed == type(uint256).max;
        if (!unlimited && units > allowed) {
            vm.prank(actors[spender]);
            vm.expectRevert(bytes("allowance"));
            target.$spendFrom(actors[from], units);
            return;
        }
        uint256 take = units;
        if (take > quota[from]) {
$h_over_from
        }
        vm.prank(actors[spender]);
        assertEq(target.$spendFrom(actors[from], units), take);
        quota[from] -= take;
        spent[from] += take;
        used += take;
        if (!unlimited) {
            allow[from][spender] = allowed - take;
        }
    }"""

SPEND_FROM_EXACT = """    function spendFrom(uint256 from, uint256 spender, uint256 units) external {
        from = bound(from, 0, 3);
        spender = bound(spender, 0, 3);
        units = bound(units, 0, 9000);
        uint256 allowed = allow[from][spender];
        if (units > allowed) {
            vm.prank(actors[spender]);
            vm.expectRevert(bytes("allowance"));
            target.$spendFrom(actors[from], units);
            return;
        }
        uint256 take = units;
        if (take > quota[from]) {
$h_over_from
        }
        vm.prank(actors[spender]);
        assertEq(target.$spendFrom(actors[from], units), take);
        quota[from] -= take;
        spent[from] += take;
        used += take;
        allow[from][spender] = allowed - take;
    }"""


@register
class QuotaLedger(Family):
    name = "quota_ledger"

    def render(self, rng):
        add_mode = rng.random() < 0.6
        clamp = rng.random() < 0.4
        sentinel = rng.random() < 0.55
        cap_on = rng.random() < 0.5
        cap = rng.choice([5000, 9000, 20000]) if cap_on else 0

        n = dict(C=pick(rng, NAMES), grant=pick(rng, GRANT), spend=pick(rng, SPEND),
                 spendFrom=pick(rng, SPEND_FROM), approve=pick(rng, APPROVE),
                 bal=pick(rng, BAL), spentBy=pick(rng, SPENT_BY), allowOf=pick(rng, ALLOW_OF))
        n["tg"] = pick(rng, TOTAL_G)
        n["ts"] = pick(rng, TOTAL_S)

        grant_doc = (f"The owner grants units with $grant(a, units), which adds them to a's remaining quota and "
                     f"to {n['tg']}; any other caller reverts with \"owner\"." if add_mode else
                     f"The owner grants units with $grant(a, units), which replaces a's remaining quota and "
                     f"adjusts {n['tg']} by the difference; any other caller reverts with \"owner\".")
        over_doc = ("An account spends its own quota with $spend(units), which returns the units consumed; "
                    "spending more than the remaining quota reverts with \"quota\"." if not clamp else
                    "An account spends its own quota with $spend(units), which returns the units consumed; "
                    "spending more than the remaining quota consumes the whole remaining balance instead of "
                    "reverting.")
        allow_doc = ("Accounts delegate with $approve(spender, units) and the delegate spends with "
                     "$spendFrom(from, units); a $spendFrom for more than the caller's allowance reverts with "
                     "\"allowance\", and that check happens before the quota check. There is no special case for "
                     "from == msg.sender: spending out of your own quota this way still needs an allowance.")
        sentinel_doc = (" An allowance of type(uint256).max is unlimited: it is never reduced and only the quota "
                        "limits such a spend." if sentinel else
                        " Allowances are exact: every $spendFrom reduces the allowance by the units actually "
                        "consumed, and type(uint256).max behaves like any other allowance.")
        cap_doc = ("" if not cap_on else
                   f" {n['tg']} may never exceed {cap} units: a grant that would push it above that reverts "
                   'with "cap".')

        const = "\n    uint256 public constant UNLIMITED = type(uint256).max;" if sentinel else ""
        next_expr = "cur + units" if add_mode else "units"
        cap_check = ("" if not cap_on else
                     f'\n        require({n["tg"]} - cur + next <= {cap}, "cap");')
        allow_check = ("""        bool unlimited = allowed == UNLIMITED;
        if (!unlimited) {
            require(units <= allowed, "allowance");
        }""" if sentinel else '        require(units <= allowed, "allowance");')
        allow_dec = ("""        if (!unlimited) {
            _allow[from][msg.sender] = allowed - used;
        }""" if sentinel else "        _allow[from][msg.sender] = allowed - used;")
        over_branch = ("""        if (units > bal) {
            revert("quota");
        }""" if not clamp else """        if (units > bal) {
            units = bal;
        }""")

        src = fill(CONTRACT, **n, grant_doc=fill(grant_doc, **n), over_doc=fill(over_doc, **n),
                   allow_doc=fill(allow_doc, **n), sentinel_doc=fill(sentinel_doc, **n),
                   cap_doc=cap_doc, const=const, next_expr=next_expr, cap_check=cap_check,
                   allow_check=allow_check, allow_dec=allow_dec, over_branch=over_branch)

        # ---- reference suite ----
        h_next = "cur + units" if add_mode else "units"
        h_cap = ("" if not cap_on else
                 f'        if (granted - cur + next > {cap}) {{\n'
                 f'            vm.expectRevert(bytes("cap"));\n'
                 f"            target.$grant(actors[who], units);\n"
                 f"            return;\n        }}")
        h_over = (f'            vm.prank(actors[who]);\n            vm.expectRevert(bytes("quota"));\n'
                  f"            target.$spend(units);\n            return;") if not clamp else "            units = bal;"
        h_over_from = (f'            vm.prank(actors[spender]);\n            vm.expectRevert(bytes("quota"));\n'
                       f"            target.$spendFrom(actors[from], units);\n            return;") if not clamp else \
            "            take = quota[from];"
        h_over = fill(h_over, **n)
        h_over_from = fill(h_over_from, **n)
        h_cap = fill(h_cap, **n)
        spend_from = fill(SPEND_FROM_UNLIMITED if sentinel else SPEND_FROM_EXACT, **n, h_over_from=h_over_from)

        tests = self._tests(n, add_mode, clamp, sentinel, cap)
        ref = fill(TEST_HEADER, file=f"{n['C']}.sol") + fill(
            REF_HEAD, **n, h_next=h_next, h_cap=h_cap, h_over=h_over, spend_from=spend_from,
            tests=fill(tests, **n))
        return n["C"], HEADER + src, ref, "", {
            "grant_adds": add_mode, "clamp": clamp, "sentinel": sentinel, "cap": cap}

    def _tests(self, n, add_mode, clamp, sentinel, cap):
        after_grant = 120 if add_mode else 50
        after_total = 150 if add_mode else 80
        over = (f'        vm.prank(a{2});\n        assertEq(q.$spend(41), 40);\n'
                f"        assertEq(q.$bal(a{2}), 0);\n        assertEq(q.$ts(), 40);") if clamp else (
            f'        vm.prank(a{2});\n        vm.expectRevert(bytes("quota"));\n        q.$spend(41);\n'
            f"        assertEq(q.$bal(a{2}), 40);")
        # clamped/over-quota spend through an allowance: the allowance moves by the units actually used
        allow_over = (f"        vm.prank(b6);\n        assertEq(q.$spendFrom(a6, 30), 5);\n"
                      f"        assertEq(q.$allowOf(a6, b6), 95);") if clamp else (
            f'        vm.prank(b6);\n        vm.expectRevert(bytes("quota"));\n        q.$spendFrom(a6, 30);\n'
            f"        assertEq(q.$allowOf(a6, b6), 100);")
        inf_after = "type(uint256).max" if sentinel else "type(uint256).max - 40"
        inf_after2 = "type(uint256).max" if sentinel else "type(uint256).max - 70"
        cap_test = ""
        if cap:
            cap_test = f"""
    function test_cap() public {{
        address a = address(0xC1);
        address b = address(0xC2);
        vm.prank(address(h));
        q.$grant(a, {cap});
        assertEq(q.$bal(a), {cap});
        vm.prank(address(h));
        vm.expectRevert(bytes("cap"));
        q.$grant(b, 1);
        assertEq(q.$bal(b), 0);
    }}
"""
        return f"""    function test_grantSpend() public {{
        address a = address(0xA1);
        vm.prank(address(h));
        q.$grant(a, 100);
        assertEq(q.$bal(a), 100);
        vm.prank(a);
        assertEq(q.$spend(0), 0);
        vm.prank(a);
        assertEq(q.$spend(30), 30);
        assertEq(q.$bal(a), 70);
        assertEq(q.$spentBy(a), 30);
        assertEq(q.$tg(), 100);
        assertEq(q.$ts(), 30);
        vm.prank(address(h));
        q.$grant(a, 50);
        assertEq(q.$bal(a), {after_grant});
        assertEq(q.$tg(), {after_total});
        assertEq(q.$tg() - q.$ts(), {after_grant});
    }}

    function test_overQuota() public {{
        address a2 = address(0xA2);
        vm.prank(address(h));
        q.$grant(a2, 40);
{over}
    }}

    function test_spendFromOverQuota() public {{
        address a6 = address(0xA6);
        address b6 = address(0xB6);
        vm.prank(address(h));
        q.$grant(a6, 5);
        vm.prank(a6);
        q.$approve(b6, 100);
{allow_over}
    }}

    function test_allowance() public {{
        address a3 = address(0xA3);
        address b3 = address(0xB3);
        vm.prank(address(h));
        q.$grant(a3, 100);
        vm.prank(a3);
        q.$approve(b3, 60);
        assertEq(q.$allowOf(a3, b3), 60);
        vm.prank(b3);
        assertEq(q.$spendFrom(a3, 25), 25);
        assertEq(q.$allowOf(a3, b3), 35);
        assertEq(q.$bal(a3), 75);
        assertEq(q.$spentBy(a3), 25);
        vm.prank(b3);
        vm.expectRevert(bytes("allowance"));
        q.$spendFrom(a3, 36);
        vm.prank(a3);
        q.$approve(b3, 0);
        vm.prank(b3);
        vm.expectRevert(bytes("allowance"));
        q.$spendFrom(a3, 1);
    }}

    function test_unlimited() public {{
        address a4 = address(0xA4);
        address b4 = address(0xB4);
        vm.prank(address(h));
        q.$grant(a4, 500);
        vm.prank(a4);
        q.$approve(b4, type(uint256).max);
        vm.prank(b4);
        assertEq(q.$spendFrom(a4, 40), 40);
        assertEq(q.$allowOf(a4, b4), {inf_after});
        vm.prank(b4);
        assertEq(q.$spendFrom(a4, 30), 30);
        assertEq(q.$allowOf(a4, b4), {inf_after2});
        assertEq(q.$bal(a4), 430);
    }}

    function test_onlyOwner() public {{
        vm.prank(address(0xBEEF));
        vm.expectRevert(bytes("owner"));
        q.$grant(address(0xA5), 10);
    }}
{cap_test}"""
