"""Compare InvariantGym evaluation JSONL runs, including multi-turn repair metrics.

python scripts/compare_runs.py data/base_gemma26b.jsonl data/ref2_sonnet55.jsonl data/ref2_dsv4pro.jsonl
"""

from __future__ import annotations

import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path


def summarize_run(path: Path) -> dict:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    n = len(rows)
    if not n:
        return {"run": path.stem, "n": 0}

    turns_all = [len(r.get("stages") or []) for r in rows]
    passed_rows = [r for r in rows if r.get("passed")]
    turns_pass = [len(r.get("stages") or []) for r in passed_rows]
    first_try_compile = sum(r.get("first_turn_stage") in ("pass", "graded") for r in rows) / n
    first_try_pass = sum(r.get("first_turn_stage") == "graded" for r in rows) / n
    failed_t1 = [r for r in rows if r.get("first_turn_stage") != "graded"]
    recovered = [r for r in failed_t1 if r.get("passed")]

    by_family: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_family[r.get("family") or "unknown"].append(r)

    fam_stats = {}
    for fam, f_rows in sorted(by_family.items()):
        f_pass = [r for r in f_rows if r.get("passed")]
        fam_stats[fam] = {
            "n": len(f_rows),
            "pass_rate": len(f_pass) / len(f_rows),
            "kill_if_pass": statistics.mean([r["kill_rate"] for r in f_pass] or [0.0]),
            "mean_turns": statistics.mean(len(r.get("stages") or []) for r in f_rows),
        }

    return {
        "run": path.stem,
        "model": rows[0].get("model", ""),
        "n": n,
        "pass_rate": len(passed_rows) / n,
        "first_try_compile": first_try_compile,
        "first_try_pass": first_try_pass,
        "mean_turns": statistics.mean(turns_all),
        "mean_turns_pass": statistics.mean(turns_pass or [0.0]),
        "repair_recovery_rate": (len(recovered) / len(failed_t1)) if failed_t1 else 0.0,
        "kill_if_pass": statistics.mean([r["kill_rate"] for r in passed_rows] or [0.0]),
        "mean_reward": statistics.mean(r.get("reward", 0.0) for r in rows),
        "per_family": fam_stats,
    }


def format_markdown(summaries: list[dict], show_families: bool = True) -> str:
    lines = [
        "| Run | N | Pass | 1st Compile | 1st Pass | Mean Turns | Turns (Pass) | Repair Recovery | Kill (Pass) | Mean Reward |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for s in summaries:
        if not s["n"]:
            lines.append(f"| {s['run']} | 0 | - | - | - | - | - | - | - | - |")
            continue
        lines.append(
            f"| {s['run']} | {s['n']} | {s['pass_rate']:.1%} | {s['first_try_compile']:.1%} | "
            f"{s['first_try_pass']:.1%} | {s['mean_turns']:.2f} | {s['mean_turns_pass']:.2f} | "
            f"{s['repair_recovery_rate']:.1%} | {s['kill_if_pass']:.1%} | {s['mean_reward']:.3f} |"
        )
    if show_families:
        all_fams = sorted({fam for s in summaries for fam in s.get("per_family", {})})
        if all_fams:
            lines.append("")
            header = "| Family | " + " | ".join(s["run"] for s in summaries) + " |"
            sep = "|---|" + "|".join("---:" for _ in summaries) + "|"
            lines.extend([header, sep])
            for fam in all_fams:
                cells = []
                for s in summaries:
                    fs = s.get("per_family", {}).get(fam)
                    cells.append(f"{fs['pass_rate']:.0%} / {fs['kill_if_pass']:.0%}" if fs else "-")
                lines.append(f"| {fam} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="Compare InvariantGym eval JSONL runs.")
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--json", action="store_true", help="emit JSON instead of markdown")
    ap.add_argument("--no-families", action="store_true", help="skip per-family breakdown")
    a = ap.parse_args()

    summaries = [summarize_run(p) for p in a.runs]
    if a.json:
        print(json.dumps(summaries, indent=2))
    else:
        print(format_markdown(summaries, show_families=not a.no_families))


if __name__ == "__main__":
    main()
