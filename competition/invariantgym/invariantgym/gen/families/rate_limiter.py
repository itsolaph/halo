"""Per-key request limiter over block.timestamp: token bucket or fixed window."""

from __future__ import annotations

from .. import HEADER, TEST_HEADER, Family, fill, pick, register

NAMES = ["RateLimiter", "KeyThrottle", "QuotaGate", "BurstGate", "WindowGuard",
         "RequestMeter", "FlowLimiter", "KeyGovernor"]
TAKE = ["take", "allow", "acquire", "consume", "request", "hit", "claim"]
AVAIL = ["available", "remaining", "budgetOf", "creditOf", "quotaLeft"]
TOTAL = ["totalTaken", "lifetimeTaken", "acceptedTotal", "allTimeTaken"]
RESET = ["reset", "clearKey", "refillKey", "restore"]

KEYS = {
    "address": ("address", ["address(0xA11CE)", "address(0xB0B)", "address(0xC0FFEE)"]),
    "bytes32": ("bytes32", ["bytes32(uint256(0xA11CE))", "bytes32(uint256(0xB0B))",
                            "bytes32(uint256(0xC0FFEE))"]),
}

DENY = {
    "revert": '            revert("limited");',
    "false": "            return false;",
}

DENY_DOC = {
    "revert": 'A call with no allowance left reverts with "limited".',
    "false": ("A call with no allowance left stores nothing and returns false; "
              "an accepted call returns true."),
}

DENY_CALL = {
    "revert": '            vm.expectRevert(bytes("limited"));\n            q.$take(keys[s]);',
    "false": "            assertFalse(q.$take(keys[s]));",
}

DENY_UNIT = {
    "revert": '        vm.expectRevert(bytes("limited"));\n        q.$take(k);',
    "false": "        assertFalse(q.$take(k));",
}

TOKEN_SRC = """/// @title $title
/// @notice Per-key token-bucket limiter driven by block.timestamp.
/// @dev Each key owns a bucket holding at most CAPACITY = $cap token(s) that refills at RATE = $rate
/// token(s) per second. The first $take(key) fills the bucket to capacity and spends one token; after that
/// $avail(key) is min(CAPACITY, level + RATE * (block.timestamp - lastTouch)) and every accepted call
/// spends one token. $deny_doc$reset_doc$total_doc
contract $C {
    uint256 public constant CAPACITY = $cap;
    uint256 public constant RATE = $rate;
    mapping($K => uint256) private _level;
    mapping($K => uint256) private _stamp;$total_state

$owner_state$ctor
    function $take($K key) external returns (bool) {
        if (_stamp[key] == 0) {
            _stamp[key] = block.timestamp;
            _level[key] = CAPACITY;
        }
        uint256 avail = $avail(key);
        if (avail == 0) {
$deny
        }
        _level[key] = avail - 1;
        _stamp[key] = block.timestamp;$total_inc
        return true;
    }

    function $avail($K key) public view returns (uint256 v) {
        uint256 stamp = _stamp[key];
        if (stamp == 0) return 0;
        v = _level[key];
        uint256 add = (block.timestamp - stamp) * RATE;
        if (add > CAPACITY) add = CAPACITY;
        v += add;
        if (v > CAPACITY) v = CAPACITY;
    }
$total_getter$reset_fn}
"""

TOKEN_RESET = """
    function $reset($K key) external onlyOwner {
        _level[key] = CAPACITY;
        _stamp[key] = block.timestamp;$reset_total
    }
"""

FIXED_SRC = """/// @title $title
/// @notice Per-key fixed-window limiter driven by block.timestamp.
/// @dev Every key may call $take(key) at most LIMIT = $cap time(s) inside the open WINDOW = $window
/// second window. A window opens on the first accepted call of that key and lasts WINDOW seconds; the
/// first call at or after its end starts a fresh window. $avail(key) reports how many calls the key may
/// still make in the open window, or LIMIT when no window is open. $deny_doc$reset_doc$total_doc
contract $C {
    uint256 public constant LIMIT = $cap;
    uint256 public constant WINDOW = $window;
    mapping($K => uint256) private _count;
    mapping($K => uint256) private _start;$total_state

$owner_state$ctor
    function $take($K key) external returns (bool) {
        uint256 start = _start[key];
        if (start == 0 || block.timestamp >= start + WINDOW) {
            _start[key] = block.timestamp;
            _count[key] = 0;
        }
        if (_count[key] >= LIMIT) {
$deny
        }
        _count[key] += 1;$total_inc
        return true;
    }

    function $avail($K key) public view returns (uint256) {
        uint256 start = _start[key];
        if (start == 0 || block.timestamp >= start + WINDOW) return LIMIT;
        uint256 used = _count[key];
        return used >= LIMIT ? 0 : LIMIT - used;
    }
$total_getter$reset_fn}
"""

FIXED_RESET = """
    function $reset($K key) external onlyOwner {
        _start[key] = 0;
        _count[key] = 0;$reset_total
    }
"""

TOKEN_HANDLER = """contract Handler is Test {
    $C public q;
    $K[3] internal keys;
    uint256[3] internal lvl;
    uint256[3] internal stamp;
    uint256[3] internal tot;

    constructor() {
        q = new $C();
        keys[0] = $k0;
        keys[1] = $k1;
        keys[2] = $k2;
    }

    function keyAt(uint256 i) external view returns ($K) {
        return keys[i];
    }

    function availOf(uint256 s) external view returns (uint256) {
        return _modelAvail(s);
    }

    function totalOf(uint256 s) external view returns (uint256) {
        return tot[s];
    }

    function _modelAvail(uint256 s) internal view returns (uint256 v) {
        if (stamp[s] == 0) return 0;
        v = lvl[s];
        uint256 add = (block.timestamp - stamp[s]) * $rate;
        if (add > $cap) add = $cap;
        v += add;
        if (v > $cap) v = $cap;
    }

    function take(uint256 slot, uint256 wait) external {
        vm.warp(block.timestamp + bound(wait, 0, 10));
        _step(bound(slot, 0, 2));
    }

    function sleep(uint256 wait) external {
        vm.warp(block.timestamp + bound(wait, 0, 14));
    }

    function drain(uint256 slot) external {
        uint256 s = bound(slot, 0, 2);
        for (uint256 i = 0; i < 8; i++) {
            _step(s);
        }
    }

    function _step(uint256 s) internal {
        uint256 avail;
        if (stamp[s] == 0) {
            stamp[s] = block.timestamp;
            lvl[s] = $cap;
            avail = $cap;
        } else {
            avail = _modelAvail(s);
        }
        if (avail > 0) {
            lvl[s] = avail - 1;
            stamp[s] = block.timestamp;
            tot[s] += 1;
            assertTrue(q.$take(keys[s]));
        } else {
$deny_call
        }
    }
$reset_handler}
"""

TOKEN_RESET_HANDLER = """
    function resetKey(uint256 slot) external {
        uint256 s = bound(slot, 0, 2);
        q.$reset(keys[s]);
        lvl[s] = $cap;
        stamp[s] = block.timestamp;
        tot[s] = 0;
    }
"""

FIXED_HANDLER = """contract Handler is Test {
    $C public q;
    $K[3] internal keys;
    uint256[3] internal cnt;
    uint256[3] internal start;
    uint256[3] internal tot;

    constructor() {
        q = new $C();
        keys[0] = $k0;
        keys[1] = $k1;
        keys[2] = $k2;
    }

    function keyAt(uint256 i) external view returns ($K) {
        return keys[i];
    }

    function availOf(uint256 s) external view returns (uint256) {
        if (start[s] == 0 || block.timestamp >= start[s] + $window) return $cap;
        return cnt[s] >= $cap ? 0 : $cap - cnt[s];
    }

    function totalOf(uint256 s) external view returns (uint256) {
        return tot[s];
    }

    function take(uint256 slot, uint256 wait) external {
        vm.warp(block.timestamp + bound(wait, 0, 10));
        _step(bound(slot, 0, 2));
    }

    function sleep(uint256 wait) external {
        vm.warp(block.timestamp + bound(wait, 0, 14));
    }

    function drain(uint256 slot) external {
        uint256 s = bound(slot, 0, 2);
        for (uint256 i = 0; i < 8; i++) {
            _step(s);
        }
    }

    function _step(uint256 s) internal {
        if (start[s] == 0 || block.timestamp >= start[s] + $window) {
            start[s] = block.timestamp;
            cnt[s] = 0;
        }
        if (cnt[s] < $cap) {
            cnt[s] += 1;
            tot[s] += 1;
            assertTrue(q.$take(keys[s]));
        } else {
$deny_call
        }
    }
$reset_handler}
"""

FIXED_RESET_HANDLER = """
    function resetKey(uint256 slot) external {
        uint256 s = bound(slot, 0, 2);
        q.$reset(keys[s]);
        start[s] = 0;
        cnt[s] = 0;
        tot[s] = 0;
    }
"""

GYM = """contract GymTest is Test {
    Handler h;
    $C q;

    function setUp() public {
        h = new Handler();
        q = h.q();
        targetContract(address(h));
    }

    function _check() internal view {
        for (uint256 s = 0; s < 3; s++) {
            $K k = h.keyAt(s);
            assertEq(q.$avail(k), h.availOf(s));$total_check
        }
    }

    function invariant_matchesModel() public view {
        _check();
    }

    function invariant_neverAboveCeiling() public view {
        for (uint256 s = 0; s < 3; s++) {
            assertLe(q.$avail(h.keyAt(s)), $cap);
        }
    }
$unit_tests
    function test_handlerSequenceMatchesModel() public {
        vm.warp(1000);
        for (uint256 i = 0; i < 5; i++) {
            h.take(0, 0);
            h.drain(1);
            h.take(2, $roll);
            h.sleep(3);
        }
        _check();
    }
$owner_test}
"""

TOKEN_UNITS = """
    function test_firstTakeFillsBucket() public {
        vm.warp(1000);
        $K k = h.keyAt(0);
        assertEq(q.$avail(k), 0);
        assertTrue(q.$take(k));
        assertEq(q.$avail(k), $cap - 1);
    }

    function test_burstsThenDenies() public {
        vm.warp(1000);
        $K k = h.keyAt(1);
        for (uint256 i = 0; i < $cap; i++) {
            assertTrue(q.$take(k));
        }
        assertEq(q.$avail(k), 0);
$deny_unit
    }

    function test_refillIsLinear() public {
        vm.warp(1000);
        $K k = h.keyAt(2);
        for (uint256 i = 0; i < $cap; i++) {
            q.$take(k);
        }
        vm.warp(block.timestamp + 1);
        assertEq(q.$avail(k), $refill);
        assertTrue(q.$take(k));
        assertEq(q.$avail(k), $refill - 1);
    }
"""

FIXED_UNITS = """
    function test_windowAllowsLimit() public {
        vm.warp(1000);
        $K k = h.keyAt(0);
        assertEq(q.$avail(k), $cap);
        for (uint256 i = 0; i < $cap; i++) {
            assertTrue(q.$take(k));
        }
        assertEq(q.$avail(k), 0);
$deny_unit
    }

    function test_windowRollsOver() public {
        vm.warp(1000);
        $K k = h.keyAt(1);
        for (uint256 i = 0; i < $cap; i++) {
            q.$take(k);
        }
        vm.warp(block.timestamp + $window - 1);
        assertEq(q.$avail(k), 0);
        vm.warp(block.timestamp + 1);
        assertEq(q.$avail(k), $cap);
        assertTrue(q.$take(k));
        assertEq(q.$avail(k), $cap - 1);
    }

    function test_windowDoesNotDrift() public {
        vm.warp(1000);
        $K k = h.keyAt(2);
        q.$take(k);
        vm.warp(block.timestamp + $half);
        q.$take(k);
        assertEq(q.$avail(k), $cap - 2);
        vm.warp(1000 + $window);
        assertEq(q.$avail(k), $cap);
    }
"""

OWNER_TEST = """
    function test_resetIsOwnerOnly() public {
        $K k = h.keyAt(0);
        vm.startPrank(address(0xBEEF));
        vm.expectRevert(bytes("owner"));
        q.$reset(k);
        vm.stopPrank();
    }
"""

OWNER_STATE = """    address public immutable owner;

    constructor() {
        owner = msg.sender;
    }

    modifier onlyOwner() {
        require(msg.sender == owner, "owner");
        _;
    }
"""


@register
class RateLimiter(Family):
    name = "rate_limiter"

    def render(self, rng):
        algo = pick(rng, ["token", "window"])
        cap = rng.randint(2, 6)          # burst tokens / calls per window
        rate = rng.randint(1, 3)         # tokens per second (token bucket only)
        window = rng.randint(2, 12)      # seconds (fixed window only)
        deny = pick(rng, ["revert", "false"])
        owner = rng.random() < 0.4
        total = rng.random() < 0.5
        K, kvals = KEYS[pick(rng, list(KEYS))]
        n = dict(C=pick(rng, NAMES), take=pick(rng, TAKE), avail=pick(rng, AVAIL),
                 total=pick(rng, TOTAL), reset=pick(rng, RESET), K=K,
                 k0=kvals[0], k1=kvals[1], k2=kvals[2],
                 cap=str(cap), rate=str(rate), window=str(window))
        total_state = "\n    mapping(%s => uint256) private _total;" % K if total else ""
        total_getter = ("\n    function %s(%s key) external view returns (uint256) {\n"
                        "        return _total[key];\n    }" % (n["total"], K)) if total else ""
        total_inc = "\n        _total[key] += 1;" if total else ""
        reset_doc = (" %s(key) is restricted to the deployer and restores that key to a fresh state." %
                     n["reset"]) if owner else ""
        total_doc = (" %s(key) counts every accepted call for that key." % n["total"]) if total else ""
        reset_fn = ""
        if owner:
            tmpl = TOKEN_RESET if algo == "token" else FIXED_RESET
            reset_fn = fill(tmpl, **n, reset_total="\n        _total[key] = 0;" if total else "")
        src_body = TOKEN_SRC if algo == "token" else FIXED_SRC
        n.update(deny=DENY[deny], deny_doc=DENY_DOC[deny], title=n["C"],
                 owner_state=OWNER_STATE if owner else "", ctor="",
                 total_state=total_state, total_inc=total_inc, total_getter=total_getter,
                 reset_doc=reset_doc, total_doc=total_doc, reset_fn=reset_fn)
        src = fill(src_body, **n)
        # Handler + GymTest reference suite.
        htmpl = TOKEN_HANDLER if algo == "token" else FIXED_HANDLER
        rtmpl = TOKEN_RESET_HANDLER if algo == "token" else FIXED_RESET_HANDLER
        handler = fill(htmpl, **n, deny_call=fill(DENY_CALL[deny], **n),
                       reset_handler=fill(rtmpl, **n) if owner else "")
        units = fill(TOKEN_UNITS if algo == "token" else FIXED_UNITS, **n,
                     deny_unit=fill(DENY_UNIT[deny], **n), refill=str(min(cap, rate)),
                     half=str(max(1, window // 2)))
        gym = fill(GYM, **n, unit_tests=units,
                   roll=str(window if algo == "window" else 1),
                   total_check="\n            assertEq(q.%s(k), h.totalOf(s));" % n["total"] if total else "",
                   owner_test=fill(OWNER_TEST, **n) if owner else "")
        ref = fill(TEST_HEADER, file=f"{n['C']}.sol") + handler + "\n" + gym
        spec = ""
        params = {"algo": algo, "cap": cap, "deny": deny, "owner": owner, "total": total, "key": K}
        if algo == "token":
            params["rate"] = rate
        else:
            params["window"] = window
        return n["C"], HEADER + src, ref, spec, params
