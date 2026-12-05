"""Sample episodes from a served model on training-split targets and keep the transcripts.

Round 2 of self-distillation: the round-1 model plays the same multi-turn protocol as `halo_eval` on targets it
may train on, every final file is graded on the episode's own mutant sample, and each episode is written with
its messages so `make_selfdistill import-rollouts` can turn the passing ones into supervised rows.

  python -m invariantgym.selfdistill_rollout --model ck12 --seed 10 --targets targets/gen/train targets/train \\
      --out rollouts/old_s10.jsonl

Held-out generator families are refused. Nothing here calls an external API: the model is the local server.
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import time
import zlib
from pathlib import Path

from . import protocol
from .grader import Target, extract_solidity, grade
from .halo_eval import MAX_TOKENS, MAX_TURNS, MUTANTS, TEMPERATURE, Client
from .make_sft import HELDOUT_FAMILIES, family_of


def episode(client: Client, path: Path, seed: int) -> dict:
    d = json.loads(path.read_text())
    t = Target.from_json(d)
    mids = protocol.sample_mutants(t, MUTANTS, zlib.crc32(t.target_id.encode()), d.get("killable"))
    msgs = [{"role": "user", "content": protocol.user_prompt(t)}]
    system = [{"role": "system", "content": protocol.SYSTEM_PROMPT}]
    stages, res, code, t0 = [], None, None, time.time()
    for turn in range(MAX_TURNS):
        reply = client.chat(system + msgs, MAX_TOKENS, TEMPERATURE, 1000 + seed * 17 + turn)
        msgs.append({"role": "assistant", "content": reply})
        c = extract_solidity(reply)
        r = grade(c, t, mids) if c else None
        stages.append(r.stage if r else "no_code")
        if r is not None:
            res, code = r, c
        if r is not None and r.passed_original:
            break
        msgs.append({"role": "user", "content": protocol.repair_prompt(r)})
    passed = bool(res and res.passed_original)
    return {"target_id": t.target_id, "family": t.family, "seed": seed, "stages": stages, "turns": len(stages),
            "passed": passed, "kill_rate": round(res.kill_rate, 4) if passed else 0.0,
            "killed": len(res.killed) if passed else 0, "graded": len(mids),
            "guard": list(res.guard_violations or []) if res else [],
            "secs": round(time.time() - t0, 1), "code": code if passed else None,
            # the system turn is constant and added again by the builder; failed episodes keep no transcript
            "messages": msgs if passed else None}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", required=True, help="model name on the server (LoRA module name)")
    ap.add_argument("--base-url", default="http://127.0.0.1:8000/v1")
    ap.add_argument("--key", default=os.environ.get("IGYM_API_KEY", ""))
    ap.add_argument("--seed", type=int, default=10)
    ap.add_argument("--targets", nargs="+", required=True, help="directories of training-split targets")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=24)
    ap.add_argument("--out", required=True, help="output .jsonl, one row per episode")
    a = ap.parse_args()

    files = sorted(f for d in a.targets for f in Path(d).glob("*.json"))
    for f in files:
        d = json.loads(f.read_text())
        if {family_of(d["target_id"]), d.get("family", "").removeprefix("gen:")} & HELDOUT_FAMILIES:
            raise SystemExit(f"held-out family in rollout targets: {f.name}")
    if a.limit:
        files = files[:a.limit]
    client = Client(a.base_url, a.model, a.key)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    n = ok = 0
    with out.open("w", encoding="utf-8") as fh, cf.ThreadPoolExecutor(a.workers) as ex:
        for fu in cf.as_completed([ex.submit(episode, client, f, a.seed) for f in files]):
            r = fu.result()
            n += 1
            ok += r["passed"]
            fh.write(json.dumps(r) + "\n")
            fh.flush()
            print(f"{r['target_id']:38s} {'/'.join(r['stages']):24s} kill={r['kill_rate']:.2f}", flush=True)
    print(json.dumps({"episodes": n, "passed": ok, "model": a.model, "seed": a.seed}), flush=True)


if __name__ == "__main__":
    main()
