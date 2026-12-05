"""Halo dataset rows for InvariantGym: one row per target, repeated so an epoch covers each target ``--repeat`` times.

Rows carry ``prompt`` (a short placeholder; the environment renders the real prompt from the target) and the
``target_id`` context column. Train comes from targets/train, eval from targets/heldout (a different repo family).

usage: python -m invariantgym.make_dataset --targets targets --out data/halo --repeat 8
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def rows(split_dir: Path, repeat: int, require_calibrated: bool) -> list[dict]:
    out = []
    for f in sorted(split_dir.glob("*.json")):
        d = json.loads(f.read_text())
        if require_calibrated and not d.get("killable"):
            continue
        for _ in range(repeat):
            out.append({"prompt": [{"role": "user", "content": f"InvariantGym target {d['target_id']}"}],
                        "target_id": d["target_id"]})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--targets", default="targets")
    ap.add_argument("--out", default="data/halo")
    ap.add_argument("--repeat", type=int, default=8)
    ap.add_argument("--allow-uncalibrated", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    splits = {}
    for split, name, rep in (("train", "train", a.repeat), ("heldout", "test", 1)):
        r = rows(Path(a.targets) / split, rep, not a.allow_uncalibrated)
        splits[name] = r
        with (out / f"{name}.jsonl").open("w") as fh:
            for row in r:
                fh.write(json.dumps(row) + "\n")
        print(f"{name}: {len(r)} rows from {len({x['target_id'] for x in r})} targets")
    # Halo reads a save_to_disk directory with its train/test splits kept as they are (leave test_size unset).
    try:
        from datasets import Dataset, DatasetDict
    except ImportError:
        print("datasets not installed: wrote jsonl only")
        return
    DatasetDict({k: Dataset.from_list(v) for k, v in splits.items()}).save_to_disk(str(out / "hf"))
    print(f"save_to_disk: {out / 'hf'}")


if __name__ == "__main__":
    main()
