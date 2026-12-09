"""Shared loaders and statistics for the post-hoc audits in this folder. Reads stored rows only.

The unit is the contract (episodes averaged over decoding seeds first). Paired comparisons use the stage scorers'
bootstrap (see paired()); one-sample intervals use writeup/numbers.py's boot() (10,000 resamples, seed 20261204).
"""
import collections
import json
import os
import random
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SD = os.path.join(ROOT, "selfdistill")
ARMS = ("base", "prompted", "ck12", "e2_ep1")
SEEDS = (0, 1, 2)
THIRD_PARTY = ("openzeppelin", "solady", "solmate")


def jsonl(path):
    return [json.loads(line) for line in open(path) if line.strip()]


def gate2a_rows():
    """{arm: [row, ...]} for the 194 Gate 2A contracts x 3 decoding seeds."""
    return {arm: [r for s in SEEDS for r in jsonl(os.path.join(SD, "stageE", "gate2a", f"fresh3_{arm}_s{s}", "extra.jsonl"))]
            for arm in ARMS}


def stageF_rows():
    """{arm: [row, ...]} for the 84 Stage F contracts x 3 decoding seeds."""
    return {arm: [r for s in SEEDS for r in jsonl(os.path.join(SD, "stageF", "out", "stageF_transfer", f"transfer_{arm}_s{s}", "extra.jsonl"))]
            for arm in ARMS}


def stageF_family():
    d = os.path.join(SD, "stageF", "targets_all")
    return {n[:-5]: json.load(open(os.path.join(d, n)))["family"] for n in sorted(os.listdir(d)) if n.endswith(".json")}


def regrade(stage):
    """(arm, seed, target_id) -> set of killed mutant ids, for every passing suite (see regrade_kills.py)."""
    return {(r["arm"], r["seed"], r["target_id"]): set(r["killed"]) for r in jsonl(os.path.join(HERE, f"regrade_{stage}.jsonl"))}


def mutants(stage):
    return json.load(open(os.path.join(HERE, f"mutants_{stage}.json")))


def mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else float("nan")


def per_target(rows, f):
    """target_id -> mean over that target's episodes of f(row)."""
    d = collections.defaultdict(list)
    for r in rows:
        d[r["target_id"]].append(f(r))
    return {t: mean(v) for t, v in d.items()}


def boot(d, B=10000, seed=20261204):
    rng = random.Random(seed)
    n = len(d)
    st = sorted(sum(d[rng.randrange(n)] for _ in range(n)) / n for _ in range(B))
    return st[int(0.025 * B)], st[int(0.975 * B) - 1]


def perm_p(d, B=20000, seed=7):
    rng = random.Random(seed)
    obs = abs(mean(d))
    hits = sum(abs(sum(x if rng.random() < 0.5 else -x for x in d) / len(d)) >= obs - 1e-12 for _ in range(B))
    return (hits + 1) / (B + 1)


def paired(a, b, keys):
    """a, b: target -> score in [0, 1]. Paired difference in points over contracts, computed exactly like the stage
    scorers (stageE/score_gate2a.py, stageF/score_stageF.py): random.Random(0), 10,000 bootstrap resamples, then
    10,000 sign flips from the same generator. Reproduces their published intervals."""
    rng = random.Random(0)
    d = [a[k] - b[k] for k in keys]
    m = mean(d)
    boots = sorted(mean(rng.choices(d, k=len(d))) for _ in range(10000))
    perm = sum(abs(mean(x * rng.choice((1, -1)) for x in d)) >= abs(m) - 1e-12 for _ in range(10000))
    return {"pp": round(100 * m, 2), "ci95": [round(100 * boots[249], 2), round(100 * boots[9749], 2)],
            "p": round((perm + 1) / 10001, 4), "wins": sum(x > 1e-9 for x in d), "losses": sum(x < -1e-9 for x in d),
            "ties": sum(abs(x) <= 1e-9 for x in d), "n": len(d)}


def strip_comments(src):
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"//[^\n]*", "", src)


def suite_size(code):
    """Size of one test file: code lines (no blanks, no comments), test functions, invariants, assert calls."""
    c = strip_comments(code or "")
    return {
        "lines": sum(1 for ln in c.splitlines() if ln.strip()),
        "tests": len(re.findall(r"\bfunction\s+test\w*\s*\(", c)),
        "invariants": len(re.findall(r"\bfunction\s+invariant\w*\s*\(", c)),
        "asserts": len(re.findall(r"\bassert\w*\s*\(", c)),
        "expect_reverts": len(re.findall(r"\bvm\s*\.\s*expectRevert\s*\(", c)),
    }


def r1(x, k=1):
    return round(100 * x, k)


def write(name, obj):
    json.dump(obj, open(os.path.join(HERE, name), "w"), indent=1)
