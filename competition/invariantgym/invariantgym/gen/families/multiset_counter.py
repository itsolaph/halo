"""Multiset (bag) of uint keys with capped multiplicities."""

from __future__ import annotations

from .. import HEADER, TEST_HEADER, Family, fill, pick, register

NAMES = ["Multiset", "BagCount", "CopyBag", "MultiCounter", "TallyBag", "DuplicateBag", "BagLedger", "KeyBag"]
ADD = ["add", "insert", "put", "addOne", "deposit"]
REMOVE = ["remove", "take", "withdraw", "spend"]
OF = ["countOf", "multiplicityOf", "copiesOf", "howMany"]
TOTAL = ["total", "totalCount", "size"]
DISTINCT = ["distinct", "distinctKeys", "uniqueKeys"]
KEYCOUNT = ["keyCount", "keysLength", "numKeys"]
KEYAT = ["keyAt", "keyAtIndex", "nthKey"]
TOP = ["top", "mostFrequent", "mode"]

CONTRACT = """/// @title $title
$docs
contract $C {
    uint256 public constant MAX_PER_KEY = $max;
$state

    function $of(uint256 key) public view returns (uint256) {
        return _count[key];
    }

    function $total() external view returns (uint256) {
        return _total;
    }

    function $distinct() external view returns (uint256) {
        return _distinct;
    }

    function $add(uint256 key) external returns (uint256) {
        uint256 c = _count[key];
        if (c == MAX_PER_KEY) {
$add_full
        }
        if (c == 0) {
$reg
            _distinct += 1;
        }
        _count[key] = c + 1;
        _total += 1;
        return c + 1;
    }

    function $remove(uint256 key, uint256 n) external returns (uint256) {
        uint256 c = _count[key];
        if (n > c) {
$remove_over
        }
        uint256 left = c - n;
        if (left == 0 && c != 0) {
$unreg
            _distinct -= 1;
        }
        _count[key] = left;
        _total -= n;
        return left;
    }
$register_fns$enum_fns$top_fn}
"""

REF = """contract Handler is Test {
    $C public q;
    mapping(uint256 => uint256) internal mc;
    uint256[] internal mkeys;
    mapping(uint256 => uint256) internal mpos;
    uint256 internal mtotal;
    uint256 internal mdistinct;

    constructor() {
        q = new $C();
    }

    function countOf(uint256 k) external view returns (uint256) {
        return mc[k];
    }

    function totalCount() external view returns (uint256) {
        return mtotal;
    }

    function distinctCount() external view returns (uint256) {
        return mdistinct;
    }

    function keyLen() external view returns (uint256) {
        return mkeys.length;
    }

    function keyAt(uint256 i) external view returns (uint256) {
        return mkeys[i];
    }
$scan_getters$top_model
    function _reg(uint256 k) internal {
        mkeys.push(k);
        mpos[k] = mkeys.length;
        mdistinct += 1;
    }

    function _unreg(uint256 k) internal {
        uint256 i = mpos[k] - 1;
        uint256 last = mkeys.length - 1;
        if (i != last) {
            uint256 moved = mkeys[last];
            mkeys[i] = moved;
            mpos[moved] = i + 1;
        }
        mkeys.pop();
        delete mpos[k];
        mdistinct -= 1;
    }

    function _audit() internal {
        assertEq(q.$total(), mtotal);
        assertEq(q.$distinct(), mdistinct);
$enum_audit
        for (uint256 k = 0; k < $K; k++) {
            assertEq(q.$of(k), mc[k]);
        }$top_audit
    }

    function add(uint256 k) external {
        k = k % $K;
        uint256 c = mc[k];
        if (c == $max) {
$h_add_full
        }
        uint256 got = q.$add(k);
        assertEq(got, c + 1);
$h_reg
        mc[k] = c + 1;
        mtotal += 1;
        _audit();
    }

    function remove(uint256 k, uint256 n) external {
        k = k % $K;
        n = n % ($max + 3);
        uint256 c = mc[k];
        if (n > c) {
$h_remove_over
        }
        uint256 got = q.$remove(k, n);
        assertEq(got, c - n);
        if (n == c && c != 0) {
$h_unreg
        }
        mc[k] = c - n;
        mtotal -= n;
        _audit();
    }
}

contract GymTest is Test {
    Handler h;
    $C s;

    function setUp() public {
        h = new Handler();
        s = h.q();
        targetContract(address(h));
    }

    function invariant_matchesModel() public view {
        assertEq(s.$total(), h.totalCount());
        assertEq(s.$distinct(), h.distinctCount());
$enum_inv
        for (uint256 k = 0; k < $K; k++) {
            assertEq(s.$of(k), h.countOf(k));
        }
    }
$top_inv
    function test_addRespectsCap() public {
        for (uint256 i = 0; i < $max; i++) {
            assertEq(s.$add(3), i + 1);
        }
$add_full_test
        assertEq(s.$of(3), $max);
        assertEq(s.$distinct(), 1);
        assertEq(s.$total(), $max);
    }

    function test_removeKeepsCounts() public {
        s.$add(1);
        s.$add(1);
        s.$add(2);
        assertEq(s.$of(1), 2);
        assertEq(s.$distinct(), 2);
        assertEq(s.$total(), 3);
        assertEq(s.$remove(1, 2), 0);
        assertEq(s.$of(1), 0);
        assertEq(s.$distinct(), 1);
        assertEq(s.$total(), 1);
    }

    function test_removeZeroIsNoop() public {
        s.$add(4);
        assertEq(s.$remove(4, 0), 1);
        assertEq(s.$of(4), 1);
        assertEq(s.$total(), 1);
        assertEq(s.$remove(5, 0), 0);
        assertEq(s.$distinct(), 1);
    }

    function test_removeTooMany() public {
        s.$add(4);
$over_test
    }
$enum_test$top_test}
"""

SCAN_GETTERS = """
    function topKey() external view returns (uint256) {
        return _topKey();
    }

    function topCount() external view returns (uint256) {
        uint256 n = mkeys.length;
        if (n == 0) {
            return 0;
        }
        return mc[_topKey()];
    }
"""

TOP_INV = """
    function invariant_topIsTheMode() public view {
        if (h.keyLen() == 0) {
            try s.$top() returns (uint256, uint256) {
                revert("top on an empty bag");
            } catch {}
            return;
        }
        (uint256 k, uint256 c) = s.$top();
        assertEq(k, h.topKey());
        assertEq(c, h.topCount());
    }
"""

TOP_MODEL = """
    function _topKey() internal view returns (uint256 best) {
        best = mkeys[0];
        for (uint256 i = 1; i < mkeys.length; i++) {
            uint256 kk = mkeys[i];
            if (mc[kk] > mc[best] || (mc[kk] == mc[best] && kk < best)) {
                best = kk;
            }
        }
    }
"""

ENUM_TEST = """
    function test_keysEnumerate() public {
        s.$add(5);
        s.$add(6);
        s.$add(5);
        assertEq(s.$keyCount(), 2);
        assertEq(s.$keyAt(0), 5);
        assertEq(s.$keyAt(1), 6);
        assertEq(s.$remove(5, 2), 0);
        assertEq(s.$keyCount(), 1);
        assertEq(s.$keyAt(0), 6);
        vm.expectRevert(bytes("index"));
        s.$keyAt(1);
        assertEq(s.$keyCount(), 1);
    }
"""

TOP_TEST = """
    function test_topIsTheMode() public {
        vm.expectRevert(bytes("none"));
        s.$top();
        s.$add(4);
        s.$add(2);
        (uint256 k, uint256 c) = s.$top();
        assertEq(k, 2);
        assertEq(c, 1);
        s.$add(4);
        (k, c) = s.$top();
        assertEq(k, 4);
        assertEq(c, 2);
        s.$add(2);
        (k, c) = s.$top();
        assertEq(k, 2);
        assertEq(c, 2);
    }
"""


@register
class MultisetCounter(Family):
    name = "multiset_counter"

    def render(self, rng):
        mx = rng.randint(3, 6)
        add_policy = pick(rng, ["revert", "saturate"])
        over_policy = pick(rng, ["revert", "remove_all"])
        enum = rng.random() < 0.7
        top = enum and rng.random() < 0.55
        keys = rng.randint(4, 7)
        n = dict(C=pick(rng, NAMES), add=pick(rng, ADD), remove=pick(rng, REMOVE), of=pick(rng, OF),
                 total=pick(rng, TOTAL), distinct=pick(rng, DISTINCT), keyCount=pick(rng, KEYCOUNT),
                 keyAt=pick(rng, KEYAT), top=pick(rng, TOP),
                 max=str(mx), K=str(keys), maxp1=str(mx + 1), maxm1=str(mx - 1))
        state = ("    mapping(uint256 => uint256) private _count;\n"
                 "    uint256 private _distinct;\n"
                 "    uint256 private _total;")
        if enum:
            state += ("\n    uint256[] private _keys;\n"
                      "    mapping(uint256 => uint256) private _pos;")
        docs = [
            f"/// @notice A multiset (bag) of uint256 keys. Each key holds between 0 and {mx} copies.",
            f"/// @notice $add(key) adds one copy and returns the key's new multiplicity; "
            + (f'a key already holding {mx} copies reverts with "count".'
               if add_policy == "revert" else f'a key already holding {mx} copies keeps {mx} and add returns {mx}.'),
            f"/// @notice $remove(key, n) drops n copies and returns the remaining multiplicity; removing 0 copies "
            "changes nothing."
            + (f' Removing more copies than the key holds reverts with "count".'
               if over_policy == "revert" else " Removing more copies than the key holds drops all of them."),
            "/// @notice $of(key) is a key's multiplicity, $total() the number of copies over all keys and "
            "$distinct() the number of keys holding at least one copy.",
        ]
        if enum:
            docs.append(f"/// @notice The distinct keys are enumerated in no particular order: $keyCount() is how many "
                        f'there are and $keyAt(i) with i >= $keyCount() reverts with "index". Dropping the last copy '
                        "of a key removes it from the enumeration.")
        if top:
            docs.append("/// @notice $top() returns the key with the most copies and that count, preferring the "
                        'smallest key on a tie; it reverts with "none" when every key is empty.')
        reg = "            _register(key);"
        register_fns = ""
        if enum:
            register_fns = """
    function _register(uint256 key) private {
        _keys.push(key);
        _pos[key] = _keys.length;
    }

    function _unregister(uint256 key) private {
        uint256 i = _pos[key] - 1;
        uint256 last = _keys.length - 1;
        if (i != last) {
            uint256 moved = _keys[last];
            _keys[i] = moved;
            _pos[moved] = i + 1;
        }
        _keys.pop();
        delete _pos[key];
    }
"""
        enum_fns = ""
        if enum:
            enum_fns = fill("""
    function $keyCount() external view returns (uint256) {
        return _keys.length;
    }

    function $keyAt(uint256 i) external view returns (uint256) {
        require(i < _keys.length, "index");
        return _keys[i];
    }
""", **n)
        top_fn = ""
        if top:
            top_fn = fill("""
    function $top() external view returns (uint256 key, uint256 copies) {
        uint256 n = _keys.length;
        require(n > 0, "none");
        key = _keys[0];
        copies = _count[key];
        for (uint256 i = 1; i < n; i++) {
            uint256 k = _keys[i];
            uint256 c = _count[k];
            if (c > copies || (c == copies && k < key)) {
                key = k;
                copies = c;
            }
        }
    }
""", **n)
        src = fill(CONTRACT, **n, title=n["C"], docs=fill("\n".join(docs + [""]), **n), state=state,
                   add_full=('            revert("count");' if add_policy == "revert"
                             else "            return c;"),
                   remove_over=("            revert(\"count\");" if over_policy == "revert" else "            n = c;"),
                   reg=reg if enum else "", unreg="            _unregister(key);" if enum else "",
                   register_fns=register_fns, enum_fns=enum_fns, top_fn=top_fn)
        ref = fill(TEST_HEADER, file=f"{n['C']}.sol") + fill(
            REF, **n,
            scan_getters=SCAN_GETTERS if top else "",
            top_model=fill(TOP_MODEL, **n) if top else "",
            enum_audit=fill("""
        assertEq(q.$keyCount(), mkeys.length);
        for (uint256 i = 0; i < mkeys.length; i++) {
            uint256 kk = mkeys[i];
            assertEq(q.$keyAt(i), kk);
            assertTrue(q.$of(kk) > 0);
        }""", **n) if enum else "",
            top_audit=fill("""
        if (mkeys.length == 0) {
            try q.$top() returns (uint256, uint256) {
                revert("top on an empty bag");
            } catch {}
        } else {
            (uint256 tk, uint256 tc) = q.$top();
            assertEq(tk, _topKey());
            assertEq(tc, mc[_topKey()]);
        }""", **n) if top else "",
            enum_inv=fill("""
        assertEq(s.$keyCount(), h.keyLen());
        for (uint256 i = 0; i < h.keyLen(); i++) {
            assertEq(s.$keyAt(i), h.keyAt(i));
        }""", **n) if enum else "",
            top_inv=fill(TOP_INV, **n) if top else "",
            h_add_full=fill('            vm.expectRevert(bytes("count"));\n            q.$add(k);\n            return;'
                            if add_policy == "revert"
                            else "            assertEq(q.$add(k), $max);\n            _audit();\n            return;", **n),
            h_reg="        if (c == 0) {\n            _reg(k);\n        }",
            h_remove_over=fill("            vm.expectRevert(bytes(\"count\"));\n            q.$remove(k, n);\n            return;"
                               if over_policy == "revert" else "            n = c;", **n),
            h_unreg="            _unreg(k);",
            add_full_test=fill('        vm.expectRevert(bytes("count"));\n        s.$add(3);'
                               if add_policy == "revert" else "        assertEq(s.$add(3), $max);", **n),
            over_test=fill('        vm.expectRevert(bytes("count"));\n        s.$remove(4, 2);\n'
                           "        assertEq(s.$of(4), 1);" if over_policy == "revert"
                           else "        assertEq(s.$remove(4, 2), 0);\n        assertEq(s.$of(4), 0);\n"
                                "        assertEq(s.$distinct(), 0);\n        assertEq(s.$total(), 0);", **n),
            enum_test=fill(ENUM_TEST, **n) if enum else "", top_test=fill(TOP_TEST, **n) if top else "")
        spec = ""
        return n["C"], HEADER + src, ref, spec, {"max_per_key": mx, "add_policy": add_policy,
                                                 "over_policy": over_policy, "enum": enum, "top": top,
                                                 "keys": keys}
