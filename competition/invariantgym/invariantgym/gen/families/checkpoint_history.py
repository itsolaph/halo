"""Append-only checkpoint history keyed by block number or a counter, with a point lookup."""

from __future__ import annotations

from .. import HEADER, TEST_HEADER, Family, fill, pick, register

NAMES = ["CheckpointLog", "KeyedHistory", "SnapshotSeries", "AppendLog", "MarkerHistory", "StepLog",
         "SeriesBook", "KeyedLedger"]
ENTRY = ["Checkpoint", "Entry", "Point", "Marker", "Sample"]
PUSH = ["push", "record", "append", "checkpoint", "write"]
UPPER = ["atOrBefore", "valueAtOrBefore", "upperLookup", "findAtOrBefore", "floorOf"]
LOWER = ["atOrAfter", "valueAtOrAfter", "lowerLookup", "findAtOrAfter", "ceilOf"]
LATEST = ["latest", "last", "newest", "tip"]
LATEST_KEY = ["latestKey", "lastKey", "newestKey", "tipKey"]
LEN = ["length", "size", "count", "entries"]
KEY_AT = ["keyAt", "keyOf", "keyAtIndex"]
VALUE_AT = ["valueAt", "valueOf", "valueAtIndex"]
TYPES = ["uint64", "uint128", "uint256"]

CONTRACT = """/// @title $C
/// @notice Append-only history of ($key_word, value) checkpoints, stored in insertion order.$key_doc$order_doc
/// $lookup_doc
/// latest() returns the value of the newest checkpoint and reverts with "empty" when there is none; latestKey()
/// returns its key; keyAt(i) and valueAt(i) read by index and revert with "index" past the end.
contract $C {
    struct $E {
        uint256 key;
        $T value;
    }

    $E[] private _points;$seq_state

    /// @notice Stores one checkpoint and returns the key it was stored under.
    function $push($T value) external returns (uint256 key) {
        key = $key_expr;$push_body
    }

    /// @notice Number of checkpoints stored so far.
    function $len() external view returns (uint256) {
        return _points.length;
    }

    /// @notice Key of the checkpoint at index `i`.
    function $keyAt(uint256 i) external view returns (uint256) {
        require(i < _points.length, "index");
        return _points[i].key;
    }

    /// @notice Value of the checkpoint at index `i`.
    function $valueAt(uint256 i) external view returns ($T) {
        require(i < _points.length, "index");
        return _points[i].value;
    }

    /// @notice Value of the newest checkpoint.
    function $latest() external view returns ($T) {
        uint256 n = _points.length;
        require(n > 0, "empty");
        return _points[n - 1].value;
    }

    /// @notice Key of the newest checkpoint.
    function $latestKey() external view returns (uint256) {
        uint256 n = _points.length;
        require(n > 0, "empty");
        return _points[n - 1].key;
    }

    /// @notice Point lookup over the checkpoint keys.
    function $lookup(uint256 key) external view returns ($T) {
$lookup_body
    }
}
"""

PUSH_BODY = {
    "block_strict": ("\n        uint256 n = _points.length;\n"
                     "        if (n > 0) {\n"
                     '            require(key > _points[n - 1].key, "order");\n'
                     "        }\n"
                     "        _points.push($E(key, value));"),
    "block_overwrite": ("\n        uint256 n = _points.length;\n"
                        "        if (n > 0) {\n"
                        "            if (key == _points[n - 1].key) {\n"
                        "                _points[n - 1].value = value;\n"
                        "                return key;\n"
                        "            }\n"
                        '            require(key > _points[n - 1].key, "order");\n'
                        "        }\n"
                        "        _points.push($E(key, value));"),
    "counter": "\n        _points.push($E(key, value));",
}

LOOKUP_BODY = {
    ("upper", "binary"): """        uint256 n = _points.length;
        require(n > 0 && key >= _points[0].key, "none");
        uint256 lo = 0;
        uint256 hi = n;
        while (lo < hi) {
            uint256 mid = (lo + hi) / 2;
            if (_points[mid].key <= key) lo = mid + 1;
            else hi = mid;
        }
        return _points[lo - 1].value;""",
    ("upper", "linear"): """        uint256 n = _points.length;
        require(n > 0 && key >= _points[0].key, "none");
        uint256 i = 0;
        while (i < n && _points[i].key <= key) i++;
        return _points[i - 1].value;""",
    ("lower", "binary"): """        uint256 n = _points.length;
        require(n > 0 && key <= _points[n - 1].key, "none");
        uint256 lo = 0;
        uint256 hi = n;
        while (lo < hi) {
            uint256 mid = (lo + hi) / 2;
            if (_points[mid].key < key) lo = mid + 1;
            else hi = mid;
        }
        return _points[lo].value;""",
    ("lower", "linear"): """        uint256 n = _points.length;
        require(n > 0 && key <= _points[n - 1].key, "none");
        uint256 i = 0;
        while (i < n && _points[i].key < key) i++;
        return _points[i].value;""",
}

REF_HEAD = """contract Handler is Test {
    $C public target;
    uint256[] internal keys;
    $T[] internal values;

    constructor() {
        target = new $C();
    }
"""

PUSH_FN = {
    "block": """    function push($T value, uint256 step) external {
        step = bound(step, 0, 3);
        vm.roll(block.number + step);
        uint256 key = block.number;
$model_body
    }
""",
    "counter": """    function push($T value) external {
        uint256 key = keys.length + 1;
$model_body
    }
""",
}

MODEL_BODY = {
    "block_strict": """        uint256 n = keys.length;
        if (n > 0 && key <= keys[n - 1]) {
            vm.expectRevert(bytes("order"));
            target.$push(value);
            return;
        }
        assertEq(target.$push(value), key);
        keys.push(key);
        values.push(value);""",
    "block_overwrite": """        uint256 n = keys.length;
        if (n > 0 && key == keys[n - 1]) {
            assertEq(target.$push(value), key);
            values[n - 1] = value;
            return;
        }
        if (n > 0 && key < keys[n - 1]) {
            vm.expectRevert(bytes("order"));
            target.$push(value);
            return;
        }
        assertEq(target.$push(value), key);
        keys.push(key);
        values.push(value);""",
    "counter": """        assertEq(target.$push(value), key);
        keys.push(key);
        values.push(value);""",
}

REF_TAIL = """
    function len() external view returns (uint256) {
        return keys.length;
    }

    function keyAt(uint256 i) external view returns (uint256) {
        return keys[i];
    }

    function valueAt(uint256 i) external view returns ($T) {
        return values[i];
    }

    function modelLookup(uint256 key) public view returns (bool, $T) {
$model_lookup
    }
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
        uint256 n = h.len();
        assertEq(q.$len(), n);
        for (uint256 i = 0; i < n; i++) {
            assertEq(q.$keyAt(i), h.keyAt(i));
            assertEq(q.$valueAt(i), h.valueAt(i));
        }
        if (n > 0) {
            assertEq(q.$latest(), h.valueAt(n - 1));
            assertEq(q.$latestKey(), h.keyAt(n - 1));
        }
    }

    function invariant_lookup() public view {
        uint256 n = h.len();
        if (n == 0) return;
        uint256[3] memory probe = [uint256(0), n / 2, n - 1];
        for (uint256 j = 0; j < 3; j++) {
            uint256 k = h.keyAt(probe[j]);
            assertEq(q.$lookup(k), h.valueAt(probe[j]));
            if (k > 0) {
                (bool ok, $T v) = h.modelLookup(k - 1);
                if (ok) assertEq(q.$lookup(k - 1), v);
            }
            {
                (bool ok, $T v) = h.modelLookup(k + 1);
                if (ok) assertEq(q.$lookup(k + 1), v);
            }
        }
    }
$tests}
"""

MODEL_LOOKUP = {
    "upper": """        uint256 n = keys.length;
        if (n == 0 || key < keys[0]) return (false, 0);
        uint256 i = n;
        while (i > 0 && keys[i - 1] > key) i--;
        return (true, values[i - 1]);""",
    "lower": """        uint256 n = keys.length;
        if (n == 0 || key > keys[n - 1]) return (false, 0);
        uint256 i = 0;
        while (i < n && keys[i] < key) i++;
        return (true, values[i]);""",
}


@register
class CheckpointHistory(Family):
    name = "checkpoint_history"

    def render(self, rng):
        key_mode = pick(rng, ["block", "counter"])
        overwrite = key_mode == "block" and rng.random() < 0.4
        kind = ("counter" if key_mode == "counter" else
                ("block_overwrite" if overwrite else "block_strict"))
        lookup_mode = pick(rng, ["upper", "lower"])
        search = pick(rng, ["binary", "linear"])
        typ = pick(rng, TYPES)
        first = rng.randint(500, 5000)
        keys = sorted(rng.sample(range(first, first + 60), 3))

        n = dict(C=pick(rng, NAMES), E=pick(rng, ENTRY), push=pick(rng, PUSH),
                 lookup=pick(rng, UPPER if lookup_mode == "upper" else LOWER),
                 latest=pick(rng, LATEST), latestKey=pick(rng, LATEST_KEY),
                 len=pick(rng, LEN), keyAt=pick(rng, KEY_AT), valueAt=pick(rng, VALUE_AT),
                 T=typ, key_word="key")
        n["key_expr"] = "++_seq" if key_mode == "counter" else "block.number"
        n["seq_state"] = "\n    uint32 private _seq;" if key_mode == "counter" else ""

        if key_mode == "counter":
            key_doc = (" Each push stores a checkpoint keyed by a uint32 counter that starts at 1 and grows by one "
                       "per checkpoint; push returns that key.")
            order_doc = " Keys always increase, so the history is strictly ordered by key."
        elif overwrite:
            key_doc = (" Each push stores a checkpoint keyed by block.number at the time of the call and returns "
                       "that key.")
            order_doc = (" A push at the same block number as the newest checkpoint replaces that checkpoint's "
                         "value without growing the history; a push at a lower block number reverts with "
                         '"order".')
        else:
            key_doc = (" Each push stores a checkpoint keyed by block.number at the time of the call and returns "
                       "that key.")
            order_doc = (' Keys must strictly increase: a push whose key is not above the newest key reverts with '
                         '"order".')
        lookup_doc = {
            "upper": ('$lookup(key) returns the value of the newest checkpoint whose key is at or before `key`; it '
                      'reverts with "none" when there is no checkpoint or when `key` precedes the first key.'),
            "lower": ('$lookup(key) returns the value of the oldest checkpoint whose key is at or after `key`; it '
                      'reverts with "none" when there is no checkpoint or when `key` follows the newest key.'),
        }[lookup_mode]

        src = fill(CONTRACT, **n, key_doc=key_doc, order_doc=order_doc, lookup_doc=fill(lookup_doc, **n),
                   push_body=fill(PUSH_BODY[kind], **n),
                   lookup_body=fill(LOOKUP_BODY[(lookup_mode, search)], **n))

        ref = fill(TEST_HEADER, file=f"{n['C']}.sol") + fill(
            REF_HEAD, **n) + fill(PUSH_FN[key_mode], **n, model_body=fill(MODEL_BODY[kind], **n)) + \
            fill(REF_TAIL, **n, model_lookup=fill(MODEL_LOOKUP[lookup_mode], **n),
                 tests=fill(self._tests(n, key_mode, lookup_mode, overwrite, first, keys), **n))
        return n["C"], HEADER + src, ref, "", {
            "key_mode": key_mode, "overwrite": overwrite, "lookup": lookup_mode,
            "search": search, "type": typ}

    # ---- deterministic unit tests, with the expectations computed here ----
    def _tests(self, n, key_mode, lookup_mode, overwrite, first, keys):
        vals = [11, 22, 33]

        def model_lookup(probe):
            if not keys:
                return None
            if lookup_mode == "upper":
                cand = [i for i, k in enumerate(keys) if k <= probe]
                return vals[cand[-1]] if cand else None
            cand = [i for i, k in enumerate(keys) if k >= probe]
            return vals[cand[0]] if cand else None

        if key_mode == "counter":
            keys = [1, 2, 3]
            push_lines = "\n".join(f"        assertEq(q.$push({vals[i]}), {keys[i]});" for i in range(3))
        else:
            push_lines = "\n".join(
                f"        vm.roll({keys[i]});\n        assertEq(q.$push({vals[i]}), {keys[i]});"
                for i in range(3))
        probes = sorted({keys[0] - 1, keys[-1] + 1} | {k + d for k in keys for d in (-1, 0, 1)})
        look_lines = []
        for p in probes:
            v = model_lookup(p)
            if v is None:
                look_lines.append(f'        vm.expectRevert(bytes("none"));\n        q.$lookup({p});')
            else:
                look_lines.append(f"        assertEq(q.$lookup({p}), {v});")
        look_lines.append(f'        vm.expectRevert(bytes("index"));\n        q.$keyAt(3);')

        order_test = ""
        if key_mode == "block" and overwrite:
            order_test = f"""
    function test_order() public {{
        vm.roll({first + 300});
        assertEq(q.$push(41), {first + 300});
        assertEq(q.$push(42), {first + 300});
        assertEq(q.$len(), 1);
        assertEq(q.$latest(), 42);
        assertEq(q.$valueAt(0), 42);
        vm.roll({first + 299});
        vm.expectRevert(bytes("order"));
        q.$push(43);
    }}
"""
        elif key_mode == "block":
            order_test = f"""
    function test_order() public {{
        vm.roll({first + 200});
        q.$push(1);
        vm.expectRevert(bytes("order"));
        q.$push(2);
        vm.roll({first + 199});
        vm.expectRevert(bytes("order"));
        q.$push(3);
    }}
"""
        overwrite_test = ""
        sep = "\n"
        return f"""    function test_appends() public {{
{push_lines}
        assertEq(q.$len(), 3);
        assertEq(q.$keyAt(1), {keys[1]});
        assertEq(q.$valueAt(2), {vals[2]});
        assertEq(q.$latest(), {vals[2]});
        assertEq(q.$latestKey(), {keys[2]});
{sep.join(look_lines)}
    }}

    function test_empty() public {{
        vm.expectRevert(bytes("empty"));
        q.$latest();
        vm.expectRevert(bytes("empty"));
        q.$latestKey();
        vm.expectRevert(bytes("index"));
        q.$keyAt(0);
        vm.expectRevert(bytes("index"));
        q.$valueAt(0);
        vm.expectRevert(bytes("none"));
        q.$lookup(1);
    }}
{order_test}{overwrite_test}"""
