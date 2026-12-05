"""Procedural target generator.

Each family is a parametric Solidity component (a bounded queue, a rate limiter, ...). A seed picks the
parameters that change behaviour (capacity, what happens when full, rounding direction, ...) and the surface
(contract, function and variable names, NatSpec wording). The family also renders a reference suite: a
differential Foundry test that keeps a plain shadow model of the spec and checks the contract against it after
every call. The reference suite decides which mutants are killable, so a generated target needs no LLM run to be
calibrated, and anyone can draw fresh, unseen targets from a new seed range.

Families are split by name, not by seed: train families and held-out families never share code shape.
"""

from __future__ import annotations

import dataclasses
import hashlib
import random
from string import Template

FAMILIES: dict[str, "Family"] = {}


def register(cls):
    FAMILIES[cls.name] = cls()
    return cls


@dataclasses.dataclass
class Generated:
    target_id: str
    family: str
    contract: str          # contract under test (the one Gambit mutates)
    file_name: str
    source: str            # full .sol file, compiles on its own
    reference_suite: str   # test/Gym.t.sol importing "../src/<file_name>"
    spec: str              # short description shown to the model
    params: dict


class Family:
    name = ""

    def render(self, rng: random.Random) -> tuple[str, str, str, str, dict]:
        """Return (contract_name, source, reference_suite, spec, params)."""
        raise NotImplementedError

    def generate(self, seed: int) -> Generated:
        rng = random.Random(f"{self.name}:{seed}")
        contract, source, ref, spec, params = self.render(rng)
        h = hashlib.sha256(source.encode()).hexdigest()[:6]
        tid = f"gen_{self.name}_{seed:04d}_{h}"
        return Generated(tid, f"gen:{self.name}", contract, f"{contract}.sol", source, ref, spec, params)


def fill(template: str, **kw) -> str:
    return Template(template).substitute(**kw)


def pick(rng: random.Random, options):
    return options[rng.randrange(len(options))]


HEADER = "// SPDX-License-Identifier: MIT\npragma solidity 0.8.28;\n\n"
TEST_HEADER = ('// SPDX-License-Identifier: MIT\npragma solidity ^0.8.20;\n\n'
               'import {Test} from "forge-std/Test.sol";\nimport "../src/$file";\n\n')


def load_all() -> dict[str, Family]:
    from . import families  # noqa: F401  (registers every family)
    return FAMILIES
