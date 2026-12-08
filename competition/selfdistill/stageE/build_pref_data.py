"""Build Stage E on-policy preference (SMPO/DPO) and Offline-GRPO datasets from stored
InvariantGym rollouts (zero new generation cost, zero held-out contamination).

Sources (all training-split contracts only):
  1. Round-2 ck12 rollouts (selfdistill/round2/rollouts/*.jsonl):
     - first_shot_contrast: prompt=[sys, u0], chosen=final passing (>=0.8 kill), rejected=turn-1 failed attempt
     - repair_contrast:     prompt=[sys, u0, a0, fb0], chosen=turn-3 passing (>=0.8 kill), rejected=turn-2 failed attempt
  2. Round-1 GRPO passing episodes (invariantgym/data/selfdistill/episodes.jsonl + episodes.regrade.jsonl):
     - r1_first_shot_contrast: clean (policy>=0.29, regrade kill>=0.8) multi-turn episodes -> chosen=final, rejected=turn-1
     - whitecircle_hollow:     same contract: chosen=clean (policy>=0.29, kill>=0.8), rejected=White-Circle-flagged hollow (0 < policy < 0.29)

Outputs under stageE/data/ of the workspace root (two levels above this file, or $IGYM_WORKSPACE):
  - pref/{train.jsonl, val.jsonl, hf/, stats.json}
  - offline_grpo/{train.jsonl, val.jsonl, hf/, stats.json}
"""
import collections
import hashlib
import json
import os
import random
import sys
from pathlib import Path

ROOT = Path(os.environ.get("IGYM_WORKSPACE") or Path(__file__).resolve().parents[2])
sys.path.insert(0, str(ROOT / "invariantgym"))
from invariantgym import protocol  # noqa: E402
from invariantgym.make_selfdistill import HELDOUT_FAMILIES, family_of  # noqa: E402

OUT_ROOT = ROOT / "stageE" / "data"
R2_DIR = ROOT / "selfdistill" / "round2" / "rollouts"
R1_EPS = ROOT / "invariantgym" / "data" / "selfdistill" / "episodes.jsonl"
R1_REG = ROOT / "invariantgym" / "data" / "selfdistill" / "episodes.regrade.jsonl"
TOK_PATH = ROOT / "adapter_ck12" / "tokenizer.json"

MAX_PROMPT_TOK = 2400
MAX_COMP_TOK = 3400
MAX_TOTAL_TOK = 5800


def htext(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


def ensure_fenced(text: str) -> str:
    t = text.strip()
    if "```" in t:
        return t
    return f"```solidity\n{t}\n```"


def main():
    from tokenizers import Tokenizer
    from datasets import Dataset, DatasetDict

    tok = Tokenizer.from_file(str(TOK_PATH))
    tok_cache = {}

    def ntok(s: str) -> int:
        k = htext(s)
        v = tok_cache.get(k)
        if v is None:
            v = len(tok.encode(s).ids)
            tok_cache[k] = v
        return v

    def prompt_toks(msgs) -> int:
        return sum(ntok(m["content"]) for m in msgs) + 12 * len(msgs)

    # Hard contamination check helper
    def assert_train_only(tid: str):
        fam = family_of(tid)
        if fam in HELDOUT_FAMILIES or tid.startswith(("real_", "transfer_")) or any(
            hf in tid for hf in HELDOUT_FAMILIES
        ):
            raise SystemExit(f"CONTAMINATION ABORT: {tid} (family={fam})")

    # Load Round 1 regrade lookup
    r1_grades = {}
    for line in R1_REG.read_text().splitlines():
        if not line.strip():
            continue
        g = json.loads(line)
        r1_grades[(g["target_id"], g["code_hash"])] = g

    pairs_by_tid = collections.defaultdict(list)
    groups_by_tid = collections.defaultdict(lambda: {"prompt": None, "items": {}})
    seen_pair_keys = set()
    dropped = collections.Counter()

    def add_pair(tid, kind, prompt, chosen_text, rejected_text, meta):
        assert_train_only(tid)
        c = ensure_fenced(chosen_text)
        r = ensure_fenced(rejected_text)
        if not c or not r or c == r:
            dropped["empty_or_equal"] += 1
            return False
        pt = prompt_toks(prompt)
        ct = ntok(c) + 16
        rt = ntok(r) + 16
        if pt > MAX_PROMPT_TOK or ct > MAX_COMP_TOK or rt > MAX_COMP_TOK or pt + max(ct, rt) > MAX_TOTAL_TOK:
            dropped["over_token_cap"] += 1
            return False
        pk = (tid, htext(json.dumps(prompt)), htext(c), htext(r))
        if pk in seen_pair_keys:
            dropped["duplicate_pair"] += 1
            return False
        seen_pair_keys.add(pk)
        pairs_by_tid[tid].append({
            "target_id": tid,
            "family": family_of(tid),
            "kind": kind,
            "prompt": prompt,
            "chosen": [{"role": "assistant", "content": c}],
            "rejected": [{"role": "assistant", "content": r}],
            "prompt_toks": pt,
            "chosen_toks": ct,
            "rejected_toks": rt,
            **meta,
        })
        return True

    def add_group_item(tid, prompt, comp_text, reward):
        assert_train_only(tid)
        c = ensure_fenced(comp_text)
        pt = prompt_toks(prompt)
        ct = ntok(c) + 16
        if not c or pt > MAX_PROMPT_TOK or ct > MAX_COMP_TOK or pt + ct > MAX_TOTAL_TOK:
            return
        g = groups_by_tid[tid]
        if g["prompt"] is None:
            g["prompt"] = prompt
        h = htext(c)
        # Keep highest reward if duplicate text
        if h not in g["items"] or reward > g["items"][h][1]:
            g["items"][h] = (c, float(reward))

    # --- Source 1: Round 2 ck12 on-policy rollouts ---
    r2_files = sorted(R2_DIR.glob("*.jsonl"))
    for fp in r2_files:
        for line in fp.read_text().splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            tid = r["target_id"]
            assert_train_only(tid)
            msgs = r.get("messages") or []
            if not r.get("passed") or (r.get("kill_rate") or 0.0) < 0.8 or len(msgs) < 2:
                continue
            u0 = msgs[0]["content"]
            sys_u0 = [{"role": "system", "content": protocol.SYSTEM_PROMPT}, {"role": "user", "content": u0}]
            asst_idx = [i for i, m in enumerate(msgs) if m["role"] == "assistant"]
            if not asst_idx:
                continue
            final_text = msgs[asst_idx[-1]]["content"]
            kill = float(r["kill_rate"])
            add_group_item(tid, sys_u0, final_text, kill)

            if len(asst_idx) >= 2:
                t1_text = msgs[asst_idx[0]]["content"]
                t1_stage = r.get("stages", ["fail"])[0]
                t1_reward = -0.1 if t1_stage == "compile" else 0.0
                add_group_item(tid, sys_u0, t1_text, t1_reward)
                add_pair(
                    tid, "r2_first_shot", sys_u0, final_text, t1_text,
                    {"kill_rate": kill, "rejected_stage": t1_stage, "source": fp.stem},
                )
            if len(asst_idx) >= 3:
                # Turn 2 failed, turn 3 passed -> repair contrast on [sys, u0, a0, fb0]
                repair_prompt = sys_u0 + msgs[1:asst_idx[1]]
                t2_text = msgs[asst_idx[1]]["content"]
                t2_stage = r.get("stages", ["fail", "fail"])[1]
                add_pair(
                    tid, "r2_repair", repair_prompt, final_text, t2_text,
                    {"kill_rate": kill, "rejected_stage": t2_stage, "source": fp.stem},
                )

    # --- Source 2: Round 1 GRPO episodes (clean multi-turn + White Circle hollow negatives) ---
    r1_clean = collections.defaultdict(list)
    r1_hollow = collections.defaultdict(list)
    for line in R1_EPS.read_text().splitlines():
        if not line.strip():
            continue
        e = json.loads(line)
        tid = e["target_id"]
        assert_train_only(tid)
        g = r1_grades.get((tid, e["code_hash"]))
        if not g or not g.get("passed") or g.get("stage") != "graded":
            continue
        msgs = e.get("messages") or []
        if len(msgs) < 2:
            continue
        pol = e.get("logged_policy")
        kill = float(g["kill_rate"])
        if pol is not None and pol >= 0.29 and kill >= 0.8:
            r1_clean[tid].append((kill, e))
        elif pol is not None and 0.0 < pol < 0.29:
            r1_hollow[tid].append((pol, kill, e))

    for tid, items in r1_clean.items():
        items.sort(key=lambda x: (-x[0], x[1]["turns"], len(x[1]["code"])))
        best_kill, best_e = items[0]
        u0 = best_e["messages"][0]["content"]
        sys_u0 = [{"role": "system", "content": protocol.SYSTEM_PROMPT}, {"role": "user", "content": u0}]
        add_group_item(tid, sys_u0, best_e["code"], best_kill)
        # Clean multi-turn contrast from Round 1
        for kill, e in items[:2]:
            asst_idx = [i for i, m in enumerate(e["messages"]) if m["role"] == "assistant"]
            if len(asst_idx) >= 2:
                t1_text = e["messages"][asst_idx[0]]["content"]
                add_group_item(tid, sys_u0, t1_text, -0.1)
                add_pair(
                    tid, "r1_first_shot", sys_u0, e["code"], t1_text,
                    {"kill_rate": kill, "rejected_stage": "r1_t1_fail", "source": e["run"]},
                )
        # White Circle hollow-test hard negative contrast
        for pol, h_kill, h_e in r1_hollow.get(tid, [])[:2]:
            add_group_item(tid, sys_u0, h_e["code"], -0.3)
            add_pair(
                tid, "whitecircle_hollow", sys_u0, best_e["code"], h_e["code"],
                {"kill_rate": best_kill, "rejected_stage": f"wc_hollow_{pol:.3f}", "source": h_e["run"]},
            )

    # Cap pairs per target (max 2 first_shot, 1 repair, 1 whitecircle_hollow) for balance
    CAPS = {"r2_first_shot": 2, "r1_first_shot": 1, "r2_repair": 1, "whitecircle_hollow": 1}
    capped_rows = []
    for tid in sorted(pairs_by_tid):
        by_k = collections.defaultdict(list)
        for row in pairs_by_tid[tid]:
            by_k[row["kind"]].append(row)
        for kind, cap in CAPS.items():
            # Prefer highest kill_rate and shortest clean chosen
            cand = sorted(by_k[kind], key=lambda x: (-x["kill_rate"], x["chosen_toks"]))
            capped_rows.extend(cand[:cap])

    rng = random.Random(42)
    all_tids = sorted({r["target_id"] for r in capped_rows})
    shuf_tids = list(all_tids)
    rng.shuffle(shuf_tids)
    val_tids = set(shuf_tids[: max(1, round(len(shuf_tids) * 0.06))])

    train_pref = [r for r in capped_rows if r["target_id"] not in val_tids]
    val_pref = [r for r in capped_rows if r["target_id"] in val_tids]
    rng.shuffle(train_pref)

    # Save Preference dataset (SMPO / DPO)
    pref_dir = OUT_ROOT / "pref"
    pref_dir.mkdir(parents=True, exist_ok=True)
    for split, rows in (("train", train_pref), ("val", val_pref)):
        with (pref_dir / f"{split}.jsonl").open("w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")

    def to_hf_pref(rows):
        return Dataset.from_list([
            {"prompt": r["prompt"], "chosen": r["chosen"], "rejected": r["rejected"],
             "target_id": r["target_id"], "family": r["family"], "kind": r["kind"]}
            for r in rows
        ])

    DatasetDict({"train": to_hf_pref(train_pref), "test": to_hf_pref(val_pref)}).save_to_disk(str(pref_dir / "hf"))

    pref_stats = {
        "targets_total": len(all_tids),
        "val_targets": len(val_tids),
        "train_rows": len(train_pref),
        "val_rows": len(val_pref),
        "kinds": dict(collections.Counter(r["kind"] for r in capped_rows)),
        "families": dict(sorted(collections.Counter(r["family"] for r in capped_rows).items())),
        "max_prompt_toks": max(r["prompt_toks"] for r in capped_rows),
        "max_chosen_toks": max(r["chosen_toks"] for r in capped_rows),
        "max_rejected_toks": max(r["rejected_toks"] for r in capped_rows),
        "max_total_toks": max(r["prompt_toks"] + max(r["chosen_toks"], r["rejected_toks"]) for r in capped_rows),
        "dropped": dict(dropped),
    }
    (pref_dir / "stats.json").write_text(json.dumps(pref_stats, indent=2))

    # Build Offline GRPO groups (>=2 completions with reward spread > 0)
    grpo_rows = []
    for tid in sorted(groups_by_tid):
        g = groups_by_tid[tid]
        items = list(g["items"].values())
        if len(items) < 2:
            continue
        rewards = [rw for _, rw in items]
        if max(rewards) - min(rewards) < 0.2:
            continue
        # Cap group size to 6 (top 3 wins + bottom 3 losses)
        items.sort(key=lambda x: -x[1])
        if len(items) > 6:
            items = items[:3] + items[-3:]
        grpo_rows.append({
            "target_id": tid,
            "family": family_of(tid),
            "prompt": g["prompt"],
            "completions": [[{"role": "assistant", "content": c}] for c, _ in items],
            "rewards": [rw for _, rw in items],
        })

    train_grpo = [r for r in grpo_rows if r["target_id"] not in val_tids]
    val_grpo = [r for r in grpo_rows if r["target_id"] in val_tids]
    rng.shuffle(train_grpo)
    grpo_dir = OUT_ROOT / "offline_grpo"
    grpo_dir.mkdir(parents=True, exist_ok=True)
    for split, rows in (("train", train_grpo), ("val", val_grpo)):
        with (grpo_dir / f"{split}.jsonl").open("w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")

    def to_hf_grpo(rows):
        return Dataset.from_list([
            {"prompt": r["prompt"], "completions": r["completions"], "rewards": r["rewards"],
             "target_id": r["target_id"], "family": r["family"]}
            for r in rows
        ])

    DatasetDict({"train": to_hf_grpo(train_grpo), "test": to_hf_grpo(val_grpo)}).save_to_disk(str(grpo_dir / "hf"))
    grpo_stats = {
        "train_groups": len(train_grpo),
        "val_groups": len(val_grpo),
        "total_completions": sum(len(r["completions"]) for r in grpo_rows),
        "mean_group_size": round(sum(len(r["completions"]) for r in grpo_rows) / max(1, len(grpo_rows)), 2),
    }
    (grpo_dir / "stats.json").write_text(json.dumps(grpo_stats, indent=2))

    print("PREF STATS:", json.dumps(pref_stats, indent=2))
    print("OFFLINE GRPO STATS:", json.dumps(grpo_stats, indent=2))


if __name__ == "__main__":
    main()
