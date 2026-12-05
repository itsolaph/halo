"""CPU tests for SFT dataset building: family capping, held-out guard, and general mixing."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from invariantgym.make_sft import HELDOUT_FAMILIES, build_sft


def _ep(target_id: str, kill_rate: float = 0.9, turns: int = 1, passed: bool = True) -> dict:
    msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "usr"}]
    for t in range(turns):
        msgs.append({"role": "assistant", "content": f"code_turn_{t}"})
        if t < turns - 1:
            msgs.append({"role": "user", "content": "fix"})
    return {
        "target_id": target_id,
        "model": "qwen/qwen3-coder",
        "stages": ["compile"] * (turns - 1) + (["graded"] if passed else ["compile"]),
        "passed": passed,
        "kill_rate": kill_rate,
        "messages": msgs,
    }


def test_family_cap_and_general_mix():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        teach = root / "teach.jsonl"
        rows = []
        for i in range(6):
            rows.append(_ep(f"gen_bitset_flags_{i:04d}_0", kill_rate=0.95, turns=1))
        for i in range(3):
            rows.append(_ep(f"gen_min_heap_{i:04d}_0", kill_rate=0.90, turns=2))
        rows.append(_ep("gen_min_heap_0099_0", kill_rate=0.50, turns=1))  # below min_kill
        teach.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

        gen = root / "general.jsonl"
        gen_rows = [
            {"messages": [{"role": "user", "content": f"q{i}"}, {"role": "assistant", "content": f"a{i}"}]}
            for i in range(10)
        ]
        gen.write_text("\n".join(json.dumps(r) for r in gen_rows) + "\n", encoding="utf-8")

        out = root / "sft"
        stats = build_sft(
            runs=[str(teach)],
            out_dir=str(out),
            min_kill=0.8,
            per_target=2,
            max_per_family=2,
            general_jsonl=str(gen),
            general_ratio=0.20,
            val_frac=0.05,
            seed=42,
        )
        assert stats["raw_per_family"] == {"bitset_flags": 6, "min_heap": 3}, stats
        assert stats["per_family"]["bitset_flags"] == 2, stats
        assert stats["per_family"]["min_heap"] == 2, stats
        assert stats["general_added"] == 1, stats  # 4 train rows -> 1 general = 20%
        assert stats["per_family"]["general"] == 1, stats
        assert (out / "train.jsonl").exists() and (out / "stats.json").exists()


def test_heldout_rejected():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        teach = root / "bad.jsonl"
        fam = sorted(HELDOUT_FAMILIES)[0]
        teach.write_text(json.dumps(_ep(f"gen_{fam}_0000_0")) + "\n", encoding="utf-8")
        try:
            build_sft(runs=[str(teach)], out_dir=str(root / "sft"))
        except SystemExit as e:
            assert "held-out family" in str(e)
            return
        raise AssertionError("expected SystemExit for held-out family")


if __name__ == "__main__":
    test_family_cap_and_general_mix()
    test_heldout_rejected()
    print("ok: make_sft family cap, general mix, and held-out guard")
