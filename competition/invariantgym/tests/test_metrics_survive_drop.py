"""rollout_metrics must still see grade numbers after Halo strips private ``_`` info keys.

Runs without Halo/torch installed: the Halo modules halo_env imports are stubbed.
usage: python tests/test_metrics_survive_drop.py
"""

import sys
import types
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _stub(name, **attrs):
    mod = types.ModuleType(name)
    mod.__dict__.update(attrs)
    sys.modules[name] = mod


class _Base:
    def rollout_metrics(self, trajectory):
        return {}


@dataclass
class _Grade:
    objective: float
    shaping: dict = field(default_factory=dict)


_stub("halo")
_stub("halo.environments")
_stub("halo.environments.episodes")
_stub("halo.inference")
_stub("halo.environments.environment_base", AsyncEnvironmentBase=_Base)
_stub("halo.environments.episodes.episode_keys", COMPLETED_KEY="completed", CONTEXT_KEY="context",
      SOLVE_RATE_KEY="outcome/solve_rate")
_stub("halo.environments.episodes.episode_scoring", EpisodeGrade=_Grade)
_stub("halo.environments.episodes.messages", Message=object, StepOutcome=object, Trajectory=object)
_stub("halo.inference.response", ENGINE_CUT_FINISH_REASONS=())

from invariantgym import halo_env  # noqa: E402


class Traj:
    def __init__(self, info):
        self.info = info


def run():
    env = halo_env.InvariantGymEnvironment.__new__(halo_env.InvariantGymEnvironment)
    t = Traj({
        halo_env._GRADE_KEY: {"stage": "graded", "feedback": "", "guard_violations": [], "n_tests": 2,
                              "n_invariants": 3, "killed": ["m1", "m2"], "graded_mutants": ["m1", "m2", "m3", "m4"],
                              "secs": {"total": 7.5}, "kill_rate": 0.5},
        halo_env._TURN_GRADES_KEY: ["compile", "graded"],
    })
    env._grade_episode(t)
    for k in [k for k in t.info if k.startswith("_")]:  # what episode_scoring._drop_grading_payload does
        del t.info[k]
    m = env.rollout_metrics(t)
    want = {"outcome/compile_rate": 1.0, "outcome/pass_rate": 1.0, "outcome/kill_rate": 0.5,
            "episode/turns_used": 2.0, "episode/n_invariants": 3.0, "episode/grade_secs": 7.5}
    bad = {k: (m.get(k), v) for k, v in want.items() if m.get(k) != v}
    assert not bad, bad

    empty = Traj({halo_env._TURN_GRADES_KEY: ["no_code"]})
    env._grade_episode(empty)
    empty.info = {k: v for k, v in empty.info.items() if not k.startswith("_")}
    m = env.rollout_metrics(empty)
    assert m["outcome/compile_rate"] == 0.0 and m["episode/turns_used"] == 1.0, m
    print("ok: metrics survive the private-key drop", sorted(want))


if __name__ == "__main__":
    run()
