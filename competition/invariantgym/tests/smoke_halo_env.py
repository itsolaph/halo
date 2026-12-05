"""CPU smoke test: the InvariantGym environment through Halo's own reset/step/grade path, no model.

Feeds recorded probe completions as the model's turns and prints the episode grade and rollout metrics.
usage: python tests/smoke_halo_env.py <targets_dir> <target_id> <completion.txt> [<completion2.txt> ...]
"""

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from halo.environments.registry import build_environment  # noqa: E402

from invariantgym.halo_env import register  # noqa: E402


async def main():
    targets, tid, *turns = sys.argv[1:]
    register()
    env = build_environment("invariant_gym", {"targets_dir": targets, "mutants_per_episode": 24, "max_turns": 3})
    ctx = {"target_id": tid}
    traj = env._reset_single(None, ctx)
    print("prompt chars:", sum(len(str(m.content)) for m in traj.messages))
    for i, path in enumerate(turns):
        out = await env._step_single_async(traj, Path(path).read_text(), {"finish_reason": "stop"})
        traj = out.trajectory
        print(f"turn {i + 1}: done={out.done} stages={traj.info.get('_igym_turn_stages')}")
        if out.done:
            break
    grade = env._grade_episode(traj, ctx)
    print("grade:", grade)
    print("metrics:", json.dumps({k: v for k, v in env.rollout_metrics(traj).items()
                                  if k.startswith(("outcome", "episode"))}, indent=1))
    print("final answer chars:", len(env._final_answer(traj) or ""))


asyncio.run(main())
