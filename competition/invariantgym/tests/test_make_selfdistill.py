"""CPU tests for the self-distillation set: rollout-log parsing, the verified-only filter, row shapes and the
train/val split by target. No Foundry needed: the regrade cache is written by hand."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from invariantgym import protocol
from invariantgym.make_selfdistill import build, code_hash, load_target, parse_rendered, train_targets


def test_parse_rendered():
    text = ("[user] write tests\nfor Foo\n[assistant] ```solidity\ncontract A {}\n```\n  <reasoning> plan\nmore\n"
            "[user] error: [assistant] is not a role here\n[assistant] ```solidity\ncontract B {}\n```")
    msgs = parse_rendered(text)
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]
    assert msgs[0]["content"] == "write tests\nfor Foo"
    assert msgs[1]["content"] == "```solidity\ncontract A {}\n```", "reasoning tail must be dropped"
    assert "[assistant] is not a role here" in msgs[2]["content"], "a marker inside a line is content"
    assert msgs[3]["content"].endswith("contract B {}\n```")


def _episode(tid: str, code: str, turns: int, policy: float = 0.3) -> dict:
    msgs = [{"role": "user", "content": "prompt"}]
    for t in range(turns - 1):
        msgs += [{"role": "assistant", "content": f"```solidity\nbroken {t}\n```"},
                 {"role": "user", "content": "compile error"}]
    msgs.append({"role": "assistant", "content": f"```solidity\n{code}```"})
    return {"run": "r", "step": 1, "target_id": tid, "turns": turns, "logged_objective": 1.0,
            "logged_policy": policy, "code_hash": code_hash(code), "code": code, "messages": msgs}


def test_build_filters_and_shapes():
    tids = sorted(train_targets())[:4]
    eps = [
        (_episode(tids[0], "contract Good1 {}\n", 1), {"stage": "graded", "passed": True, "kill_rate": 1.0}),
        (_episode(tids[0], "contract Good2 {}\n", 3), {"stage": "graded", "passed": True, "kill_rate": 0.9}),
        (_episode(tids[1], "contract Weak {}\n", 1), {"stage": "graded", "passed": True, "kill_rate": 0.5}),
        (_episode(tids[1], "contract Fails {}\n", 2), {"stage": "pass", "passed": False, "kill_rate": 0.0}),
        (_episode(tids[2], "contract Hollow {}\n", 1, policy=0.0), {"stage": "graded", "passed": True, "kill_rate": 1.0}),
        (_episode(tids[3], "contract Good3 {}\n", 2), {"stage": "graded", "passed": True, "kill_rate": 1.0}),
        (_episode(tids[3], "contract Good3 {}\n", 3), {"stage": "graded", "passed": True, "kill_rate": 1.0}),
    ]
    with tempfile.TemporaryDirectory() as d:
        ep_path = Path(d) / "episodes.jsonl"
        ep_path.write_text("".join(json.dumps(e) + "\n" for e, _ in eps))
        seen = {}
        for e, g in eps:
            seen[(e["target_id"], e["code_hash"])] = {"target_id": e["target_id"], "code_hash": e["code_hash"], **g}
        ep_path.with_suffix(".regrade.jsonl").write_text("".join(json.dumps(g) + "\n" for g in seen.values()))
        stats = build(str(ep_path), d, min_kill=0.8, min_policy=0.29, per_target=3, repair_per_target=1,
                      max_chars=10**6, general_jsonl="", general_ratio=0.0, val_frac=0.3, seed=0)
        rows = [json.loads(l) for name in ("train", "val") for l in (Path(d) / f"{name}.jsonl").read_text().splitlines()]
        train_t = {json.loads(l)["target_id"] for l in (Path(d) / "train.jsonl").read_text().splitlines()}
        val_t = {json.loads(l)["target_id"] for l in (Path(d) / "val.jsonl").read_text().splitlines()}

    assert stats["dropped"] == {"kill_rate_below_min": 1, "regrade_did_not_pass": 1, "policy_flagged_hollow": 1,
                                "duplicate_file": 1, "row_over_max_chars": 0}, stats["dropped"]
    assert {r["target_id"] for r in rows} == {tids[0], tids[3]}
    assert not train_t & val_t, "a target must not sit in both splits"
    first = [r for r in rows if r["kind"] == "first_shot"]
    repair = [r for r in rows if r["kind"] == "repair"]
    assert len(first) == 3 and len(repair) == 2
    for r in first:
        target, _ = load_target(train_targets()[r["target_id"]])
        assert [m["role"] for m in r["messages"]] == ["system", "user", "assistant"]
        assert r["messages"][0]["content"] == protocol.SYSTEM_PROMPT
        assert r["messages"][1]["content"] == protocol.user_prompt(target)
        assert "broken" not in r["messages"][2]["content"]
    for r in repair:
        roles = [m["role"] for m in r["messages"]]
        assert roles[0] == "system" and roles[-1] == "assistant" and len(roles) == 2 * r["turns"] + 1
        assert "broken" in r["messages"][2]["content"], "failed attempts stay as context"
    dup = [r for r in repair if r["target_id"] == tids[3]][0]
    assert dup["turns"] == 2, "of two episodes ending in the same file, the shorter one is kept"


if __name__ == "__main__":
    test_parse_rendered()
    test_build_filters_and_shapes()
    print("ok: make_selfdistill parsing, verified-only filter, row shapes, split by target")
