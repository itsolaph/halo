"""Versioned key-value registry with compare-and-set writes and tombstones."""

from __future__ import annotations

from .. import HEADER, TEST_HEADER, Family, fill, pick, register

NAMES = ["VersionedKV", "KeyRegistry", "VersionStore", "StampRegistry", "VersionedTable", "LedgerKV", "KeyLog", "RevisionMap"]
SET = ["set", "put", "store", "assign"]
SETIF = ["setIf", "compareAndSet", "cas", "setIfVersion"]
REMOVE = ["remove", "erase", "clear", "drop"]
GET = ["get", "read", "fetch"]
VERSIONOF = ["versionOf", "versionAt", "keyVersion"]
EXISTS = ["exists", "has", "isLive"]
WRITES = ["writeCount", "writesOf", "numWrites"]
NONCE = ["nonce", "globalVersion", "revision", "epoch"]

CONTRACT = """/// @title $title
$docs
contract $C {
    struct Entry {
        uint256 value;
        uint256 version;
        bool live;
    }

    mapping(uint256 => Entry) private _entries;
    uint256 public $nonce;
$owner_state$hist_state$ctor
    function $set(uint256 key, uint256 value) external$only returns (uint256 version) {
        version = _entries[key].version + 1;
        _entries[key] = Entry(value, version, true);
        $nonce += 1;
$hist_set    }

    function $setIf(uint256 key, uint256 expected, uint256 value) external$only returns ($ifret) {
$ifbody    }

    function $remove(uint256 key) external$only {
        Entry storage e = _entries[key];
        require(e.live, "missing");
        e.live = false;
$delete_body
    }

    function $get(uint256 key) external view returns (uint256 value, uint256 version) {
$get_body
    }

    function $versionOf(uint256 key) external view returns (uint256) {
        return _entries[key].version;
    }

    function $exists(uint256 key) external view returns (bool) {
        return _entries[key].live;
    }
$hist_getter}
"""

IFBODY = {
    "revert": ("        require(_entries[key].version == expected, \"stale\");\n"
               "        version = _entries[key].version + 1;\n"
               "        _entries[key] = Entry(value, version, true);\n"
               "        $nonce += 1;\n"
               "$hist_setif"),
    "bool": ("        if (_entries[key].version != expected) {\n"
             "            return false;\n"
             "        }\n"
             "        ok = true;\n"
             "        _entries[key] = Entry(value, _entries[key].version + 1, true);\n"
             "        $nonce += 1;\n"
             "$hist_setif"),
}

GET_BODY = {
    "revert": ("        Entry storage e = _entries[key];\n"
               "        require(e.live, \"missing\");\n"
               "        value = e.value;\n"
               "        version = e.version;"),
    "zero": ("        Entry storage e = _entries[key];\n"
             "        if (e.live) {\n"
             "            value = e.value;\n"
             "            version = e.version;\n"
             "        }"),
}

REF = """contract Handler is Test {
    $C public kv;
    mapping(uint256 => uint256) internal mval;
    mapping(uint256 => uint256) internal mver;
    mapping(uint256 => bool) internal mlive;
    mapping(uint256 => uint256) internal mwrites;
    uint256 internal mnonce;

    constructor() {
        kv = new $C();
    }

    function nonce() external view returns (uint256) {
        return mnonce;
    }

    function live(uint256 k) external view returns (bool) {
        return mlive[k];
    }

    function val(uint256 k) external view returns (uint256) {
        return mval[k];
    }

    function ver(uint256 k) external view returns (uint256) {
        return mver[k];
    }

    function writes(uint256 k) external view returns (uint256) {
        return mwrites[k];
    }

    function _audit() internal {
        assertEq(kv.$nonce(), mnonce);
        for (uint256 k = 0; k < $K; k++) {
            assertEq(kv.$exists(k), mlive[k]);
            assertEq(kv.$versionOf(k), mver[k]);$h_hist_audit
            if (mlive[k]) {
                (uint256 v, uint256 ver_) = kv.$get(k);
                assertEq(v, mval[k]);
                assertEq(ver_, mver[k]);
            } else {
$h_dead
            }
        }
    }

    function set(uint256 k, uint256 v) external {
        k = k % $K;
        uint256 ver_ = kv.$set(k, v);
        mver[k] = mver[k] + 1;
        assertEq(ver_, mver[k]);
        mval[k] = v;
        mlive[k] = true;
        mwrites[k] = mwrites[k] + 1;
        mnonce += 1;
        _audit();
    }

    function setIf(uint256 k, uint256 expected, uint256 v) external {
        k = k % $K;
        if (expected % 2 == 0) {
            expected = mver[k];
        }
        uint256 cur = mver[k];
$h_setif
        _audit();
    }

    function remove(uint256 k) external {
        k = k % $K;
        if (!mlive[k]) {
            vm.expectRevert(bytes("missing"));
            kv.$remove(k);
            _audit();
            return;
        }
        kv.$remove(k);
        mlive[k] = false;
        mval[k] = 0;
$h_reset
        _audit();
    }
}

contract GymTest is Test {
    Handler h;
    $C s;

    function setUp() public {
        h = new Handler();
        s = h.kv();
        targetContract(address(h));
    }

    function _set(uint256 k, uint256 v) internal returns (uint256) {
        vm.prank(address(h));
        return s.$set(k, v);
    }

    function _setIf(uint256 k, uint256 expected, uint256 v) internal returns ($ifret2) {
        vm.prank(address(h));
        return s.$setIf(k, expected, v);
    }

    function _remove(uint256 k) internal {
        vm.prank(address(h));
        s.$remove(k);
    }

    function invariant_matchesModel() public view {
        assertEq(s.$nonce(), h.nonce());
        for (uint256 k = 0; k < $K; k++) {
            assertEq(s.$exists(k), h.live(k));
            assertEq(s.$versionOf(k), h.ver(k));$inv_hist
        }
    }

    function invariant_readsMatch() public view {
        for (uint256 k = 0; k < $K; k++) {
            if (h.live(k)) {
                (uint256 v, uint256 ver_) = s.$get(k);
                assertEq(v, h.val(k));
                assertEq(ver_, h.ver(k));
            } else {
$inv_dead
            }
        }
    }

    function test_setBumpsVersionAndNonce() public {
        assertEq(_set(1, 42), 1);
        assertEq(_set(1, 43), 2);
        assertEq(_set(2, 7), 1);
        assertEq(s.$nonce(), 3);
        (uint256 v, uint256 ver_) = s.$get(1);
        assertEq(v, 43);
        assertEq(ver_, 2);
        assertEq(s.$versionOf(2), 1);
        assertTrue(s.$exists(2));
    }

    function test_staleWriteChangesNothing() public {
        _set(2, 7);
$stale_test
    }

    function test_deleteSemantics() public {
        _set(4, 11);
        _set(4, 12);
        assertEq(s.$nonce(), 2);
        _remove(4);
        assertFalse(s.$exists(4));
        assertEq(s.$versionOf(4), $tomb_ver);
        assertEq(s.$nonce(), 2);
$del_read
        assertEq(_set(4, 13), $revive_ver);
        assertEq(s.$nonce(), 3);
        assertEq(s.$versionOf(4), $revive_ver);
    }

    function test_missingRead() public {
$missing_test
        vm.startPrank(address(h));
        vm.expectRevert(bytes("missing"));
        s.$remove(3);
        vm.stopPrank();
    }
$owner_test$hist_test}
"""


@register
class VersionedKV(Family):
    name = "versioned_kv"

    def render(self, rng):
        cas = pick(rng, ["revert", "bool"])
        delete = pick(rng, ["tombstone", "reset"])
        read = pick(rng, ["revert", "zero"])
        owner = rng.random() < 0.35
        hist = rng.random() < 0.45
        keys = rng.randint(4, 6)
        n = dict(C=pick(rng, NAMES), set=pick(rng, SET), setIf=pick(rng, SETIF), remove=pick(rng, REMOVE),
                 get=pick(rng, GET), versionOf=pick(rng, VERSIONOF), exists=pick(rng, EXISTS),
                 writes=pick(rng, WRITES), nonce=pick(rng, NONCE), K=str(keys),
                 tomb_ver="2" if delete == "tombstone" else "0",
                 revive_ver="3" if delete == "tombstone" else "1",
                 hist_ver="3" if delete == "tombstone" else "0")
        docs = [
            "/// @notice A versioned key-value registry over uint256 keys. Every successful write bumps the key's "
            f"version by one and $nonce() by one; deletes never change $nonce().",
            f"/// @notice $set(key, value) stores value and returns the key's new version.",
            f'/// @notice $setIf(key, expected, value) writes only when the key\'s current version equals expected; '
            + ('otherwise it reverts with "stale".' if cas == "revert"
               else "otherwise it changes nothing and returns false."),
            "/// @notice A key that was never written has version 0; the first write makes its version 1.",
            f'/// @notice $remove(key) deletes a live key and reverts with "missing" for a key that is not live.',
            ('/// @notice A deleted key keeps its version (a tombstone), so writing it again continues from there.'
             if delete == "tombstone" else
             '/// @notice Deleting a key resets its version to 0, so writing it again starts over at version 1.'),
            (f'/// @notice $get(key) reverts with "missing" for a key that is not live.'
             if read == "revert" else
             f'/// @notice $get(key) returns (0, 0) for a key that is not live.'),
            f"/// @notice $exists(key) is whether the key is live and $versionOf(key) is the stored version "
            "(0 for a key that was never written).",
        ]
        if hist:
            docs.append(f"/// @notice $writes(key) counts the successful writes to key and is never reset by a delete.")
        if owner:
            docs.append("/// @notice Only the deployer may write or delete.")
        hist_set = "\n        _writes[key] += 1;"
        owner_state = "\n    address public immutable owner;"
        ctor = ("\n    constructor() {\n        owner = msg.sender;\n    }\n\n    modifier onlyOwner() {\n"
                "        require(msg.sender == owner, \"owner\");\n        _;\n    }\n") if owner else ""
        hist_state = "\n    mapping(uint256 => uint256) private _writes;"
        hist_getter = fill("""
    function $writes(uint256 key) external view returns (uint256) {
        return _writes[key];
    }
""", **n) if hist else ""
        src = fill(CONTRACT, **n, title=n["C"], docs=fill("\n".join(docs + [""]), **n),
                   owner_state=owner_state if owner else "",
                   ctor=ctor,
                   hist_state=hist_state if hist else "",
                   hist_set=hist_set if hist else "",
                   hist_getter=hist_getter,
                   only=" onlyOwner" if owner else "",
                   ifret="uint256 version" if cas == "revert" else "bool ok",
                   ifbody=fill(IFBODY[cas], **n, hist_setif=hist_set if hist else ""),
                   delete_body=("\n        e.version = 0;\n        e.value = 0;" if delete == "reset" else ""),
                   get_body=GET_BODY[read])
        owner_test = ""
        if owner:
            owner_test = fill("""
    function test_onlyOwner(address who) public {
        vm.assume(who != address(h));
        vm.startPrank(who);
        vm.expectRevert(bytes("owner"));
        s.$set(1, 1);
        vm.expectRevert(bytes("owner"));
        s.$setIf(1, 0, 1);
        vm.expectRevert(bytes("owner"));
        s.$remove(1);
        vm.stopPrank();
    }
""", **n)
        hist_test = ""
        if hist:
            hist_test = fill("""
    function test_writeCount() public {
        assertEq(s.$writes(5), 0);
        _set(5, 1);
        _set(5, 2);
        _setIf(5, 2, 3);
        assertEq(s.$writes(5), 3);
        _remove(5);
        assertEq(s.$writes(5), 3);
        assertEq(s.$versionOf(5), $hist_ver);
    }
""", **n)
        stale = {
            "revert": ("""        vm.startPrank(address(h));
        vm.expectRevert(bytes("stale"));
        s.$setIf(2, 0, 9);
        vm.stopPrank();
        (uint256 v0, uint256 ver0) = s.$get(2);
        assertEq(v0, 7);
        assertEq(ver0, 1);
        assertEq(_setIf(2, 1, 9), 2);
        (uint256 v1, uint256 ver1) = s.$get(2);
        assertEq(v1, 9);
        assertEq(ver1, 2);"""),
            "bool": ("""        assertFalse(_setIf(2, 0, 9));
        (uint256 v0, uint256 ver0) = s.$get(2);
        assertEq(v0, 7);
        assertEq(ver0, 1);
        assertTrue(_setIf(2, 1, 9));
        (uint256 v1, uint256 ver1) = s.$get(2);
        assertEq(v1, 9);
        assertEq(ver1, 2);"""),
        }[cas]
        h_setif = {
            "revert": """        if (expected != cur) {
            vm.expectRevert(bytes("stale"));
            kv.$setIf(k, expected, v);
            _audit();
            return;
        }
        assertEq(kv.$setIf(k, expected, v), cur + 1);
        mver[k] = cur + 1;
        mval[k] = v;
        mlive[k] = true;
        mwrites[k] = mwrites[k] + 1;
        mnonce += 1;""",
            "bool": """        bool ok = kv.$setIf(k, expected, v);
        if (expected != cur) {
            assertFalse(ok);
            _audit();
            return;
        }
        assertTrue(ok);
        mver[k] = cur + 1;
        mval[k] = v;
        mlive[k] = true;
        mwrites[k] = mwrites[k] + 1;
        mnonce += 1;""",
        }[cas]
        def _dead(recv):
            if read == "revert":
                return (f'                try {recv}.$get(k) returns (uint256, uint256) {{\n'
                        '                    revert("read of a key that is not live");\n'
                        '                } catch {}')
            return (f"                (uint256 dv, uint256 dver) = {recv}.$get(k);\n"
                    "                assertEq(dv, 0);\n                assertEq(dver, 0);")
        ref = fill(TEST_HEADER, file=f"{n['C']}.sol") + fill(
            REF, **n,
            ifret2="uint256" if cas == "revert" else "bool",
            h_setif=fill(h_setif, **n), h_dead=fill(_dead("kv"), **n), inv_dead=fill(_dead("s"), **n),
            h_reset="        mver[k] = 0;" if delete == "reset" else "",
            h_hist_audit=fill("\n            assertEq(kv.$writes(k), mwrites[k]);", **n) if hist else "",
            inv_hist=fill("\n            assertEq(s.$writes(k), h.writes(k));", **n) if hist else "",
            stale_test=fill(stale, **n),
            del_read=fill('        vm.expectRevert(bytes("missing"));\n        s.$get(4);' if read == "revert"
                          else "        (uint256 dv, uint256 dver) = s.$get(4);\n"
                               "        assertEq(dv, 0);\n        assertEq(dver, 0);", **n),
            missing_test=fill('        vm.expectRevert(bytes("missing"));\n        s.$get(3);' if read == "revert"
                              else "        (uint256 mv, uint256 mver_) = s.$get(3);\n"
                                   "        assertEq(mv, 0);\n        assertEq(mver_, 0);", **n),
            owner_test=owner_test, hist_test=hist_test)
        spec = ""
        return n["C"], HEADER + src, ref, spec, {"cas": cas, "delete": delete, "read": read, "owner": owner,
                                                 "history": hist, "keys": keys}
