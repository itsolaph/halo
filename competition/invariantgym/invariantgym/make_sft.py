"""Build an SFT set from teacher episodes recorded with `eval_openai --save-messages`.

python -m invariantgym.make_sft --runs data/teach/*.jsonl --out data/sft --min-kill 0.8

Keeps only episodes whose final suite passed on the original contract and killed at least
--min-kill of the graded mutants. Multi-turn episodes are kept whole, so the student also
learns to read compiler/test feedback and repair. Per target, at most --per-target episodes
(best reward first) so easy families do not dominate. Held-out families are refused.
"""

from __future__ import annotations

import argparse
import glob
import json
import random
from collections import defaultdict
from pathlib import Path

HELDOUT_FAMILIES = {"escrow_fsm", "tally_vote", "interval_map", "fixed_point"}


def family_of(target_id: str) -> str:
    if target_id.startswith("gen_"):
        return target_id[4:].rsplit("_", 2)[0]
    return target_id


def load_general_rows(path: str) -> list[dict]:
    out = []
    with open(path, encoding="utf-8") as fh:
        for idx, line in enumerate(fh):
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            msgs = r.get("messages")
            if not msgs or any(m.get("role") == "assistant" and not str(m.get("content", "")).strip() for m in msgs):
                continue
            out.append({
                "target_id": r.get("target_id", f"general_{idx}"),
                "family": "general",
                "teacher": r.get("teacher", r.get("model", "general")),
                "turns": r.get("turns", sum(1 for m in msgs if m.get("role") == "assistant")),
                "kill_rate": r.get("kill_rate", 1.0),
                "messages": msgs,
            })
    return out


def build_sft(
    runs: list[str],
    out_dir: str = "data/sft",
    min_kill: float = 0.8,
    per_target: int = 2,
    max_per_family: int = 0,
    general_jsonl: str = "",
    general_ratio: float = 0.10,
    val_frac: float = 0.05,
    seed: int = 0,
) -> dict:
    by_target: dict[str, list[dict]] = defaultdict(list)
    seen = 0
    for pat in runs:
        for f in sorted(glob.glob(pat)):
            with open(f, encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    r = json.loads(line)
                    seen += 1
                    fam = family_of(r["target_id"])
                    if fam in HELDOUT_FAMILIES:
                        raise SystemExit(f"held-out family in teacher data: {r['target_id']}")
                    if not r.get("messages") or not r["passed"] or r["kill_rate"] < min_kill:
                        continue
                    if any(m["role"] == "assistant" and not m["content"].strip() for m in r["messages"]):
                        continue  # reasoning ran out of tokens on some turn; never teach an empty reply
                    by_target[r["target_id"]].append(r)

    rows = []
    for tid in sorted(by_target):
        eps = by_target[tid]
        eps.sort(key=lambda r: (-r["kill_rate"], len(r["stages"])))
        for r in eps[:per_target]:
            rows.append({"target_id": tid, "family": family_of(tid), "teacher": r["model"],
                         "turns": len(r["stages"]), "kill_rate": round(r["kill_rate"], 4),
                         "messages": r["messages"]})

    raw_fams: dict[str, int] = defaultdict(int)
    for r in rows:
        raw_fams[r["family"]] += 1

    rng = random.Random(seed)
    if max_per_family > 0:
        by_fam: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            by_fam[r["family"]].append(r)
        capped = []
        for fam in sorted(by_fam):
            f_rows = by_fam[fam]
            f_rows.sort(key=lambda r: (-r["kill_rate"], r["turns"], r["target_id"]))
            capped.extend(f_rows[:max_per_family])
        rows = capped

    kept_targets = sorted({r["target_id"] for r in rows})
    tids = list(kept_targets)
    rng.shuffle(tids)
    val_t = set(tids[: max(1, int(len(tids) * val_frac))]) if len(tids) > 10 else set()

    train_rows = [r for r in rows if r["target_id"] not in val_t]
    val_rows = [r for r in rows if r["target_id"] in val_t]

    general_added = 0
    if general_jsonl and general_ratio > 0 and train_rows:
        gen_pool = load_general_rows(general_jsonl)
        if gen_pool:
            # Target n_gen / (n_train + n_gen) ~= general_ratio
            want = max(1, round(len(train_rows) * general_ratio / max(1e-6, 1.0 - general_ratio)))
            rng.shuffle(gen_pool)
            chosen_gen = gen_pool[:want]
            train_rows.extend(chosen_gen)
            rng.shuffle(train_rows)
            general_added = len(chosen_gen)

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "train.jsonl").open("w", encoding="utf-8") as tr, (out / "val.jsonl").open("w", encoding="utf-8") as va:
        for r in train_rows:
            tr.write(json.dumps(r) + "\n")
        for r in val_rows:
            va.write(json.dumps(r) + "\n")

    fams: dict[str, int] = defaultdict(int)
    for r in train_rows + val_rows:
        fams[r["family"]] += 1
    stats = {
        "episodes_seen": seen,
        "kept": len(train_rows) + len(val_rows),
        "train_rows": len(train_rows),
        "val_rows": len(val_rows),
        "targets": len(kept_targets),
        "val_targets": len(val_t),
        "multi_turn": sum(r["turns"] > 1 for r in train_rows + val_rows if r["family"] != "general"),
        "general_added": general_added,
        "raw_per_family": dict(sorted(raw_fams.items())),
        "per_family": dict(sorted(fams.items())),
        "teachers": sorted({r["teacher"] for r in train_rows + val_rows if r["family"] != "general"}),
    }
    (out / "stats.json").write_text(json.dumps(stats, indent=1), encoding="utf-8")
    return stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="+", required=True)
    ap.add_argument("--out", default="data/sft")
    ap.add_argument("--min-kill", type=float, default=0.8)
    ap.add_argument("--per-target", type=int, default=2)
    ap.add_argument("--max-per-family", type=int, default=0, help="cap kept episodes per family (0 = unlimited)")
    ap.add_argument("--general-jsonl", default="", help="optional general chat JSONL to mix into train")
    ap.add_argument("--general-ratio", type=float, default=0.10, help="target fraction of general data in train")
    ap.add_argument("--val-frac", type=float, default=0.05)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()

    stats = build_sft(
        runs=a.runs,
        out_dir=a.out,
        min_kill=a.min_kill,
        per_target=a.per_target,
        max_per_family=a.max_per_family,
        general_jsonl=a.general_jsonl,
        general_ratio=a.general_ratio,
        val_frac=a.val_frac,
        seed=a.seed,
    )
    print(json.dumps(stats, indent=1))


if __name__ == "__main__":
    main()
