"""InvariantGym as a Halo environment (``environment_type: invariant_gym``).

Dataset rows: ``prompt`` (ignored: the environment renders the prompt from the target, so a row cannot carry a
stale copy) and a ``target_id`` context column naming ``<targets_dir>/<target_id>.json``.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import zlib
from functools import lru_cache
from pathlib import Path
from typing import Any

from halo.environments.environment_base import AsyncEnvironmentBase
from halo.environments.episodes.episode_keys import COMPLETED_KEY, CONTEXT_KEY, SOLVE_RATE_KEY
from halo.environments.episodes.episode_scoring import EpisodeGrade
from halo.environments.episodes.messages import Message, StepOutcome, Trajectory
from halo.inference.response import ENGINE_CUT_FINISH_REASONS

from . import protocol
from .grader import GradeResult, Target, extract_solidity, grade

logger = logging.getLogger(__name__)

_GRADE_KEY = "_igym_grade"
_TURN_GRADES_KEY = "_igym_turn_stages"
_SUMMARY_KEY = "igym_summary"  # public: survives Halo's private-key drop


@lru_cache(maxsize=4096)
def _load_target(targets_dir: str, target_id: str) -> tuple[Target, tuple[str, ...] | None]:
    root = Path(targets_dir)
    hits = [root / f"{target_id}.json"] + sorted(root.glob(f"*/{target_id}.json"))
    path = next((p for p in hits if p.exists()), None)
    if path is None:
        raise FileNotFoundError(f"target {target_id!r} not found under {targets_dir}")
    d = json.loads(path.read_text())
    killable = tuple(d["killable"]) if d.get("killable") is not None else None
    return Target.from_json(d), killable


class InvariantGymEnvironment(AsyncEnvironmentBase):
    DEFAULT_MAX_TURNS = 3
    SHAPING_COMPONENTS = ("compile", "pass", "repair")

    LENGTH_CUTOFF_NUDGE = ("Your reply was cut off at the length limit before the test file was complete. Think less "
                           "and reply with the complete file in a single ```solidity block.")
    EMPTY_TURN_NUDGE = "Your reply was empty. Reply with the complete test file in a single ```solidity block."

    def __init__(self, targets_dir: str | None = None, mutants_per_episode: int | None = 24,
                 eval_all_mutants: bool = False, max_concurrent_grades: int = 4, workdir: str | None = None,
                 **kwargs):
        super().__init__(**kwargs)
        self.targets_dir = targets_dir or os.environ.get("INVARIANTGYM_TARGETS")
        if not self.targets_dir or not Path(self.targets_dir).is_dir():
            raise ValueError(f"targets_dir {self.targets_dir!r} is not a directory")
        self.mutants_per_episode = None if eval_all_mutants else mutants_per_episode
        self.workdir = workdir
        self._sem = asyncio.Semaphore(max_concurrent_grades)
        self.system_prompt = protocol.SYSTEM_PROMPT

    def _target(self, context: dict[str, Any] | None) -> tuple[Target, tuple[str, ...] | None]:
        ctx = context or {}
        tid = ctx.get("target_id")
        if not tid:
            raise ValueError("dataset row has no target_id column (add it to context_fields)")
        return _load_target(self.targets_dir, tid)

    def _reset_single(self, prompt, context=None) -> Trajectory:
        target, killable = self._target(context)
        # Seeded by target id, so every member of a GRPO group is graded on the same mutant sample.
        seed = zlib.crc32(target.target_id.encode())
        mutant_ids = protocol.sample_mutants(target, self.mutants_per_episode, seed,
                                             list(killable) if killable is not None else None)
        return self._init_trajectory(protocol.user_prompt(target), context, system_prompt=self.system_prompt,
                                     extra_info={"_igym_mutants": mutant_ids, "slices": {"family": target.family}})

    def _step_single(self, trajectory, action, context=None) -> StepOutcome:
        raise NotImplementedError("InvariantGym grades in a subprocess; use the async path")

    async def _step_single_async(self, trajectory: Trajectory, action: str, context=None) -> StepOutcome:
        ctx = context or {}
        last_turn = trajectory.num_turns >= self.max_turns
        if ctx.get("finish_reason") in ENGINE_CUT_FINISH_REASONS:
            return self._recover_length_cutoff(trajectory, last_turn=last_turn)
        if not (action or "").strip():
            return self._recover_empty_turn(trajectory, last_turn=last_turn)

        target, _ = self._target(trajectory.info.get(CONTEXT_KEY))
        code = extract_solidity(action)
        res: GradeResult | None = None
        if code is not None:
            async with self._sem:
                res = await asyncio.to_thread(grade, code, target, trajectory.info["_igym_mutants"],
                                              workdir=Path(self.workdir) if self.workdir else None)
        stages = trajectory.info.setdefault(_TURN_GRADES_KEY, [])
        stages.append(res.stage if res else "no_code")
        if res is not None and res.stage != "infra":
            trajectory.info[_GRADE_KEY] = res.to_dict()
            trajectory.info["_igym_code"] = code
        if res is not None and res.stage == "infra":
            trajectory.info[_GRADE_KEY] = res.to_dict()

        done = (res is not None and res.passed_original) or last_turn
        if done:
            trajectory.info[COMPLETED_KEY] = True
        else:
            trajectory.add_message(Message.user(protocol.repair_prompt(res)))
        return StepOutcome(trajectory=trajectory, reward=0.0, done=done, truncated=False, info={})

    @staticmethod
    def _publish_summary(trajectory: Trajectory) -> None:
        """Halo drops every ``_``-prefixed info key after scoring (``_drop_grading_payload``), before
        ``rollout_metrics`` runs, so the numbers the metrics need are copied to a small public key here."""
        g = trajectory.info.get(_GRADE_KEY) or {}
        trajectory.info[_SUMMARY_KEY] = {
            "stage": g.get("stage") or "no_code",
            "kill_rate": float(g.get("kill_rate", 0.0) or 0.0),
            "guard_rejected": bool(g.get("guard_violations")),
            "n_invariants": int(g.get("n_invariants", 0) or 0),
            "grade_secs": float((g.get("secs") or {}).get("total", 0.0) or 0.0),
            "turns": len(trajectory.info.get(_TURN_GRADES_KEY, [])),
        }

    def _grade_episode(self, trajectory: Trajectory, context=None) -> EpisodeGrade:
        g = trajectory.info.get(_GRADE_KEY)
        if not g or g.get("stage") != "infra":
            self._publish_summary(trajectory)
        if g and g.get("stage") == "infra":
            return self._invalid_grade(trajectory, "forge infrastructure failure: " + g.get("feedback", "")[:200])
        if not g:
            return EpisodeGrade(0.0, {"compile": 0.0, "pass": 0.0, "repair": 0.0})
        res = GradeResult(**{k: v for k, v in g.items() if k != "kill_rate"})
        turns = len(trajectory.info.get(_TURN_GRADES_KEY, []))
        objective, shaping = protocol.shaped_reward(res, turns)
        return EpisodeGrade(objective, shaping)

    def _final_answer(self, trajectory: Trajectory) -> str | None:
        code = trajectory.info.get("_igym_code")
        return f"```solidity\n{code}```" if code else None

    def rollout_metrics(self, trajectory: Trajectory) -> dict[str, float]:
        m = super().rollout_metrics(trajectory)
        s = trajectory.info.get(_SUMMARY_KEY) or {}
        stage = s.get("stage")
        m["outcome/compile_rate"] = 1.0 if stage in ("pass", "graded") else 0.0
        m["outcome/pass_rate"] = 1.0 if stage == "graded" else 0.0
        m["outcome/kill_rate"] = float(s.get("kill_rate", 0.0)) if stage == "graded" else 0.0
        m[SOLVE_RATE_KEY] = m["outcome/kill_rate"]
        m["outcome/guard_rejected"] = 1.0 if s.get("guard_rejected") else 0.0
        m["episode/turns_used"] = float(s.get("turns", 0))
        m["episode/n_invariants"] = float(s.get("n_invariants", 0))
        m["episode/grade_secs"] = float(s.get("grade_secs", 0.0))
        return m


def build_invariant_gym_environment(**kwargs) -> InvariantGymEnvironment:
    return InvariantGymEnvironment(**kwargs)


def register() -> None:
    """Register ``environment_type: invariant_gym`` in the running process (eval scripts, tests)."""
    from halo.environments.registry import get_registered_environments, register_environment

    if "invariant_gym" not in get_registered_environments():
        register_environment("invariant_gym", lambda c: InvariantGymEnvironment(**c))
