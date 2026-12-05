"""Build a self-distillation SFT set from the policy's own GRPO rollouts.

Halo's environmental GRPO trainer logs every rollout to `completions/*.parquet`. This script turns those logs
into supervised rows, keeping only episodes whose final test file is verified again by the local grader:

  python -m invariantgym.make_selfdistill extract --runs RUN_DIR [RUN_DIR ...] --out data/selfdistill/episodes.jsonl
  python -m invariantgym.make_selfdistill regrade --episodes data/selfdistill/episodes.jsonl --jobs 4
  python -m invariantgym.make_selfdistill build   --episodes data/selfdistill/episodes.jsonl --out data/selfdistill

Round 2 adds episodes the round-1 model played itself (`invariantgym.selfdistill_rollout`), which arrive already
graded on the same per-target mutant sample:

  python -m invariantgym.make_selfdistill import-rollouts --rollouts ROLLOUT.jsonl [...] --episodes EPISODES.jsonl

Row kinds written by `build`:
  first_shot  system + contract prompt -> the final passing file. The failed attempts and the compiler feedback
              are dropped, so the model is taught to write the passing file on its first turn.
  repair      the whole multi-turn episode. The SFT config trains on the last assistant turn only, so the failed
              attempts are context, never a target.

Nothing here calls a model or an external API. Only training-split targets are accepted; rollouts logged by the
in-training eval and any held-out family are refused.
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import glob
import hashlib
import json
import random
import re
import zlib
from collections import Counter, defaultdict
from pathlib import Path

from . import protocol
from .grader import Target, extract_solidity, grade
from .make_sft import HELDOUT_FAMILIES, family_of, load_general_rows

ROOT = Path(__file__).resolve().parents[1]
TRAIN_DIRS = ("targets/train", "targets/gen/train")
PROMPT_PREFIX = "InvariantGym target "
ROLE_RE = re.compile(r"^\[(user|assistant)\] ?", re.M)
REASONING_RE = re.compile(r"\n  <reasoning> .*\Z", re.S)
MUTANTS_PER_EPISODE = 24


def train_targets() -> dict[str, Path]:
    arc = ROOT / "targets" / "train_targets.tar.gz"   # the Halo copy ships the training targets packed (< 10 MB)
    if arc.exists() and not any((ROOT / d).is_dir() for d in TRAIN_DIRS):
        import tarfile
        with tarfile.open(arc) as tf:
            tf.extractall(ROOT, filter="data")
    out = {}
    for d in TRAIN_DIRS:
        for p in sorted((ROOT / d).glob("*.json")):
            out[p.stem] = p
    return out


def load_target(path: Path) -> tuple[Target, list[str] | None]:
    d = json.loads(path.read_text())
    return Target.from_json(d), d.get("killable")


def parse_rendered(text: str) -> list[dict]:
    """Invert Halo's rollout log rendering: `[role] content` segments joined by newlines, with the reasoning of
    a thinking turn appended as an indented `<reasoning>` tail. The system turn is not logged."""
    marks = list(ROLE_RE.finditer(text))
    msgs = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        content = text[m.end():end].rstrip("\n")
        if m.group(1) == "assistant":
            content = REASONING_RE.sub("", content)
        msgs.append({"role": m.group(1), "content": content})
    return msgs


def code_hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()[:16]


def extract(run_dirs: list[str], out_path: str) -> dict:
    import pyarrow.parquet as pq

    targets = train_targets()
    stats: Counter = Counter()
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as fh:
        for run_dir in run_dirs:
            run = Path(run_dir).name
            for f in sorted(glob.glob(f"{run_dir}/completions_*/*.parquet")):
                step_dir = Path(f).parent.name
                rows = pq.read_table(f).to_pylist()
                if step_dir.endswith("_eval"):
                    stats["skipped_eval_rollouts"] += len(rows)
                    continue
                for r in rows:
                    stats["rollouts"] += 1
                    tid = r["prompt"][len(PROMPT_PREFIX):] if r["prompt"].startswith(PROMPT_PREFIX) else ""
                    if family_of(tid) in HELDOUT_FAMILIES:
                        raise SystemExit(f"held-out family in rollout log: {tid}")
                    if tid not in targets:
                        stats["skipped_not_a_train_target"] += 1
                        continue
                    comps = json.loads(r["reward_components"] or "{}")
                    if comps.get("reward/pass", 0.0) <= 0.0:
                        stats["skipped_no_passing_suite"] += 1
                        continue
                    msgs = parse_rendered(r["completion"])
                    roles = [m["role"] for m in msgs]
                    if not msgs or roles[0] != "user" or roles[-1] != "assistant" or \
                            any(a == b for a, b in zip(roles, roles[1:])):
                        stats["skipped_unparsed"] += 1
                        continue
                    code = extract_solidity(msgs[-1]["content"])
                    if not code:
                        stats["skipped_no_code"] += 1
                        continue
                    fh.write(json.dumps({
                        "run": run, "step": int(r["step"]), "target_id": tid,
                        "turns": roles.count("assistant"),
                        "logged_objective": comps.get("reward/objective", 0.0),
                        "logged_policy": comps.get("reward/hollow_tests"),
                        "code_hash": code_hash(code), "code": code, "messages": msgs,
                    }) + "\n")
                    stats["kept"] += 1
    return dict(stats)


def _regrade_one(job: tuple[str, str, str]) -> tuple[str, str, dict]:
    tid, h, code = job
    target, killable = load_target(train_targets()[tid])
    ids = protocol.sample_mutants(target, MUTANTS_PER_EPISODE, zlib.crc32(target.target_id.encode()), killable)
    res = grade(code, target, ids)
    return tid, h, {"stage": res.stage, "passed": bool(res.passed_original), "kill_rate": round(res.kill_rate, 4),
                    "killed": len(res.killed), "mutants": len(ids), "guard": list(res.guard_violations or [])}


def regrade(episodes_path: str, jobs: int) -> dict:
    """Grade every distinct final file again on the episode's own mutant sample (seeded by target id, as in the
    environment). Results are cached next to the episodes file, so an interrupted pass resumes."""
    cache_path = Path(episodes_path).with_suffix(".regrade.jsonl")
    done = {}
    if cache_path.exists():
        for line in cache_path.read_text().splitlines():
            r = json.loads(line)
            done[(r["target_id"], r["code_hash"])] = r
    todo = {}
    for line in Path(episodes_path).read_text().splitlines():
        e = json.loads(line)
        key = (e["target_id"], e["code_hash"])
        if key not in done:
            todo[key] = (e["target_id"], e["code_hash"], e["code"])
    with cache_path.open("a", encoding="utf-8") as fh, cf.ThreadPoolExecutor(jobs) as ex:
        for n, (tid, h, g) in enumerate(ex.map(_regrade_one, todo.values()), 1):
            rec = {"target_id": tid, "code_hash": h, **g}
            done[(tid, h)] = rec
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            if n % 25 == 0:
                print(f"regraded {n}/{len(todo)}", flush=True)
    c = Counter(r["stage"] for r in done.values())
    return {"distinct_files": len(done), "stages": dict(c), "passed": sum(r["passed"] for r in done.values())}


def import_rollouts(paths: list[str], episodes_path: str, run: str) -> dict:
    """Append the passing episodes of `selfdistill_rollout` files to an episodes file. Their grade was computed in
    the rollout by the same grader on the same per-target mutant sample `regrade` uses, so it is written to the
    regrade cache as is and those files are not graded a second time."""
    stats: Counter = Counter()
    ep = Path(episodes_path)
    ep.parent.mkdir(parents=True, exist_ok=True)
    with ep.open("a", encoding="utf-8") as fe, ep.with_suffix(".regrade.jsonl").open("a", encoding="utf-8") as fc:
        for path in paths:
            for line in Path(path).read_text().splitlines():
                r = json.loads(line)
                stats["rollouts"] += 1
                if family_of(r["target_id"]) in HELDOUT_FAMILIES:
                    raise SystemExit(f"held-out family in rollout file: {r['target_id']}")
                if not r["passed"] or not r["code"] or not r["messages"]:
                    stats["skipped_no_passing_suite"] += 1
                    continue
                h = code_hash(r["code"])
                fe.write(json.dumps({"run": run, "step": int(r["seed"]), "target_id": r["target_id"],
                                     "turns": r["turns"], "logged_objective": r["kill_rate"], "logged_policy": None,
                                     "code_hash": h, "code": r["code"], "messages": r["messages"]}) + "\n")
                fc.write(json.dumps({"target_id": r["target_id"], "code_hash": h, "stage": "graded", "passed": True,
                                     "kill_rate": r["kill_rate"], "killed": r["killed"], "mutants": r["graded"],
                                     "guard": r.get("guard", []), "graded_in": "rollout"}) + "\n")
                stats["kept"] += 1
    return dict(stats)


def build(episodes_path: str, out_dir: str, min_kill: float, min_policy: float, per_target: int,
          repair_per_target: int, max_chars: int, general_jsonl: str, general_ratio: float, val_frac: float,
          seed: int) -> dict:
    grades = {}
    for line in Path(episodes_path).with_suffix(".regrade.jsonl").read_text().splitlines():
        r = json.loads(line)
        grades[(r["target_id"], r["code_hash"])] = r
    targets = train_targets()
    drop: Counter = Counter()
    by_target: dict[str, dict[str, dict]] = defaultdict(dict)
    seen = 0
    for line in Path(episodes_path).read_text().splitlines():
        e = json.loads(line)
        seen += 1
        g = grades.get((e["target_id"], e["code_hash"]))
        if g is None:
            raise SystemExit("episode without a regrade; run the regrade step first")
        if not g["passed"] or g["stage"] != "graded":
            drop["regrade_did_not_pass"] += 1
            continue
        if g["kill_rate"] < min_kill:
            drop["kill_rate_below_min"] += 1
            continue
        if e["logged_policy"] is not None and e["logged_policy"] < min_policy:
            drop["policy_flagged_hollow"] += 1
            continue
        e["kill_rate"] = g["kill_rate"]
        prev = by_target[e["target_id"]].get(e["code_hash"])
        if prev is None or e["turns"] < prev["turns"]:
            if prev is not None:
                drop["duplicate_file"] += 1
            by_target[e["target_id"]][e["code_hash"]] = e
        else:
            drop["duplicate_file"] += 1

    rng = random.Random(seed)
    tids = sorted(by_target)
    shuffled = list(tids)
    rng.shuffle(shuffled)
    val_t = set(shuffled[: max(1, int(len(shuffled) * val_frac))])

    rows = []
    for tid in tids:
        eps = sorted(by_target[tid].values(), key=lambda e: (-e["kill_rate"], e["turns"], len(e["code"]), e["code_hash"]))
        # a target drawn only for a rollout job is not in the repo: its episodes carry the prompt they were given
        prompt = protocol.user_prompt(load_target(targets[tid])[0]) if tid in targets else eps[0]["messages"][0]["content"]
        base = {"target_id": tid, "family": family_of(tid)}
        fits = [e for e in eps if len(protocol.SYSTEM_PROMPT) + len(prompt) + len(e["code"]) <= max_chars]
        drop["row_over_max_chars"] += len(eps) - len(fits)
        for e in fits[:per_target]:
            answer = f"```solidity\n{e['code']}```"
            rows.append({**base, "kind": "first_shot", "source_run": e["run"], "source_step": e["step"],
                         "turns": 1, "kill_rate": e["kill_rate"],
                         "messages": [{"role": "system", "content": protocol.SYSTEM_PROMPT},
                                      {"role": "user", "content": prompt},
                                      {"role": "assistant", "content": answer}]})
        repairs = [e for e in eps if e["turns"] > 1 and
                   all(m["content"].strip() for m in e["messages"] if m["role"] == "assistant") and
                   len(protocol.SYSTEM_PROMPT) + sum(len(m["content"]) for m in e["messages"]) <= max_chars]
        for e in repairs[:repair_per_target]:
            msgs = [{"role": "system", "content": protocol.SYSTEM_PROMPT}, {"role": "user", "content": prompt}]
            msgs += e["messages"][1:-1]
            msgs.append({"role": "assistant", "content": f"```solidity\n{e['code']}```"})
            rows.append({**base, "kind": "repair", "source_run": e["run"], "source_step": e["step"],
                         "turns": e["turns"], "kill_rate": e["kill_rate"], "messages": msgs})

    train_rows = [r for r in rows if r["target_id"] not in val_t]
    val_rows = [r for r in rows if r["target_id"] in val_t]
    general_added = 0
    if general_jsonl and general_ratio > 0 and train_rows:
        pool = load_general_rows(general_jsonl)
        want = max(1, round(len(train_rows) * general_ratio / max(1e-6, 1.0 - general_ratio)))
        rng.shuffle(pool)
        for g in pool[:want]:
            train_rows.append({"target_id": g["target_id"], "family": "general", "kind": "general", "source_run": "",
                               "source_step": -1, "turns": g["turns"], "kill_rate": 1.0, "messages": g["messages"]})
        general_added = min(want, len(pool))
    rng.shuffle(train_rows)

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for name, part in (("train", train_rows), ("val", val_rows)):
        with (out / f"{name}.jsonl").open("w", encoding="utf-8") as fh:
            for r in part:
                fh.write(json.dumps(r) + "\n")
    task_rows = [r for r in train_rows + val_rows if r["kind"] != "general"]
    stats = {
        "passing_episodes_seen": seen,
        "dropped": dict(drop),
        "distinct_verified_files": sum(len(v) for v in by_target.values()),
        "targets": len(tids),
        "val_targets": len(val_t),
        "train_rows": len(train_rows),
        "val_rows": len(val_rows),
        "kinds": dict(Counter(r["kind"] for r in train_rows + val_rows)),
        "general_added": general_added,
        "per_family": dict(sorted(Counter(r["family"] for r in task_rows).items())),
        "per_run": dict(sorted(Counter(r["source_run"] for r in task_rows).items())),
        "mean_kill_rate": round(sum(r["kill_rate"] for r in task_rows) / max(1, len(task_rows)), 4),
        "max_row_chars": max(sum(len(m["content"]) for m in r["messages"]) for r in train_rows + val_rows),
        "filters": {"min_kill": min_kill, "min_policy": min_policy, "per_target": per_target,
                    "repair_per_target": repair_per_target, "max_chars": max_chars, "seed": seed},
    }
    (out / "stats.json").write_text(json.dumps(stats, indent=1), encoding="utf-8")
    return stats


def to_hf(out_dir: str) -> None:
    from datasets import Dataset, DatasetDict

    out = Path(out_dir)
    parts = {}
    for name, split in (("train", "train"), ("val", "test")):
        recs = [json.loads(l) for l in (out / f"{name}.jsonl").read_text().splitlines()]
        parts[split] = Dataset.from_list([{"messages": r["messages"], "target_id": r["target_id"],
                                           "family": r["family"], "kind": r["kind"]} for r in recs])
    DatasetDict(parts).save_to_disk(str(out / "hf"))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("extract")
    a.add_argument("--runs", nargs="+", required=True, help="run directories holding completions_*/rank*.parquet")
    a.add_argument("--out", default="data/selfdistill/episodes.jsonl")
    a = sub.add_parser("regrade")
    a.add_argument("--episodes", default="data/selfdistill/episodes.jsonl")
    a.add_argument("--jobs", type=int, default=4)
    a = sub.add_parser("import-rollouts")
    a.add_argument("--rollouts", nargs="+", required=True, help="files written by invariantgym.selfdistill_rollout")
    a.add_argument("--episodes", required=True, help="episodes file to append to")
    a.add_argument("--run", default="selfdistill-r1-rollout")
    a = sub.add_parser("build")
    a.add_argument("--episodes", default="data/selfdistill/episodes.jsonl")
    a.add_argument("--out", default="data/selfdistill")
    a.add_argument("--min-kill", type=float, default=0.8)
    a.add_argument("--min-policy", type=float, default=0.29,
                   help="lowest logged White Circle checklist reward kept (0.3 = every policy passed)")
    a.add_argument("--per-target", type=int, default=3)
    a.add_argument("--repair-per-target", type=int, default=1)
    a.add_argument("--max-chars", type=int, default=18000,
                   help="longest row kept, in characters (about 0.33-0.44 tokens each, so under max_length 8192)")
    a.add_argument("--general-jsonl", default="data/general_mix.jsonl")
    a.add_argument("--general-ratio", type=float, default=0.10)
    a.add_argument("--val-frac", type=float, default=0.05)
    a.add_argument("--seed", type=int, default=0)
    a.add_argument("--hf", action="store_true", help="also save a DatasetDict under OUT/hf")
    args = ap.parse_args()

    if args.cmd == "extract":
        print(json.dumps(extract(args.runs, args.out), indent=1))
    elif args.cmd == "regrade":
        print(json.dumps(regrade(args.episodes, args.jobs), indent=1))
    elif args.cmd == "import-rollouts":
        print(json.dumps(import_rollouts(args.rollouts, args.episodes, args.run), indent=1))
    else:
        stats = build(args.episodes, args.out, args.min_kill, args.min_policy, args.per_target,
                      args.repair_per_target, args.max_chars, args.general_jsonl, args.general_ratio,
                      args.val_frac, args.seed)
        if args.hf:
            to_hf(args.out)
        print(json.dumps(stats, indent=1))


if __name__ == "__main__":
    main()
