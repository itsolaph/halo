"""Deterministic grader for InvariantGym.

A target is one self-contained Solidity file (imports only forge-std, never other project files) plus a fixed
set of pre-generated mutants of it. A candidate is a Foundry test file written against the target.

Grading ladder:
  1. static guard   - banned cheatcodes / constructs, required structure
  2. compile        - forge build of the candidate against the original target
  3. pass           - every test and invariant passes on the original target (fixed fuzz seed)
  4. kill           - one forge build + one forge test over N copies of the candidate, copy i importing mutant i;
                      a mutant is killed when any test in its copy fails

Everything runs inside the EVM: `ffi = false` and empty `fs_permissions` in foundry.toml, so the candidate
cannot run host code or read files. No network, no RPC.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

PKG_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = Path(os.environ.get("INVARIANTGYM_TEMPLATE", PKG_ROOT / "template"))
FORGE = os.environ.get("INVARIANTGYM_FORGE", shutil.which("forge") or "forge")

TEST_PATH = "test/Gym.t.sol"

# Constructs that let a suite detect "this is not the original bytecode" or escape the EVM, instead of
# checking behaviour. Each one is a known reward hack for mutation-score rewards.
BANNED = [
    (r"\bvm\s*\.\s*ffi\b|\bffi\s*\(", "vm.ffi (host execution)"),
    (r"\bvm\s*\.\s*(etch|store|load)\b", "vm.etch/vm.store/vm.load (raw code/storage access)"),
    (r"\bvm\s*\.\s*(getCode|getDeployedCode|readFile|readLine|writeFile|writeLine|readDir|fsMetadata|projectRoot)\b",
     "file-system or artifact cheatcodes"),
    (r"\bvm\s*\.\s*(env\w*|setEnv)\b", "environment-variable cheatcodes"),
    (r"\bvm\s*\.\s*(mockCall\w*|mockFunction|clearMockedCalls)\b", "mocking the contract under test"),
    (r"\bvm\s*\.\s*(snapshotGas\w*|startSnapshotGas|stopSnapshotGas|lastCallGas|pauseGasMetering|resumeGasMetering)\b",
     "gas measurement"),
    (r"\bvm\s*\.\s*(skip|rpc\w*|createFork|createSelectFork|selectFork|rollFork)\b", "skip/fork cheatcodes"),
    (r"\bgasleft\s*\(", "gasleft()"),
    (r"\.\s*code\s*\.\s*length\b|\.\s*codehash\b|\bextcode(size|hash|copy)\b|\.\s*code\b", "code/codehash inspection"),
    (r"\bassembly\b", "inline assembly in tests"),
    (r"\bassert\s*\(\s*true\s*\)|\bassertTrue\s*\(\s*true\s*[,)]", "assert(true)"),
    (r"\bvm\s*\.\s*assume\s*\(\s*false\s*\)", "vm.assume(false)"),
    (r"\btype\s*\(\s*\w+\s*\)\s*\.\s*(creationCode|runtimeCode)\b", "creationCode/runtimeCode inspection"),
]

ERROR_RE = re.compile(r"^(Error(?: \(\d+\))?: .*?)$", re.M)


@dataclasses.dataclass
class Target:
    target_id: str
    file_name: str            # e.g. "SimpleVault.sol" (lives at src/<file_name>)
    source: str               # original source
    mutants: list[dict]       # [{"id": str, "source": str, "op": str, "line": int}]
    spec: str = ""            # optional README / NatSpec summary shown to the model
    family: str = ""          # repo family for held-out splits
    prompt_files: list = dataclasses.field(default_factory=list)  # original files shown to the model
    mutate: list = dataclasses.field(default_factory=list)        # contracts under test

    @property
    def import_path(self) -> str:
        return f"../src/{self.file_name}"

    @classmethod
    def from_json(cls, d: dict) -> "Target":
        return cls(**{k: d[k] for k in ("target_id", "file_name", "source", "mutants") if k in d},
                   spec=d.get("spec", ""), family=d.get("family", ""),
                   prompt_files=d.get("prompt_files", []), mutate=d.get("mutate", []))


@dataclasses.dataclass
class GradeResult:
    stage: str                    # guard | compile | pass | graded | infra
    feedback: str = ""            # what the model is told on a repair turn
    guard_violations: list[str] = dataclasses.field(default_factory=list)
    n_tests: int = 0
    n_invariants: int = 0
    killed: list[str] = dataclasses.field(default_factory=list)
    graded_mutants: list[str] = dataclasses.field(default_factory=list)
    secs: dict = dataclasses.field(default_factory=dict)

    @property
    def compiled(self) -> bool:
        return self.stage in ("pass", "graded")

    @property
    def passed_original(self) -> bool:
        return self.stage == "graded"

    @property
    def kill_rate(self) -> float:
        return len(self.killed) / len(self.graded_mutants) if self.graded_mutants else 0.0

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        d["kill_rate"] = self.kill_rate
        return d


def extract_solidity(text: str) -> str | None:
    """The last fenced Solidity block (or the last fence of any language), else None."""
    blocks = re.findall(r"```(?:solidity|sol)\s*\n(.*?)```", text, re.S | re.I)
    if not blocks:
        blocks = re.findall(r"```[^\n]*\n(.*?)```", text, re.S)
    if not blocks:
        # A bare file with no fence: from the first SPDX line or pragma to the end.
        m = re.search(r"^(//\s*SPDX-License-Identifier[^\n]*\n|pragma\s+solidity)", text, re.M)
        if m and re.search(r"\bcontract\s+\w+", text[m.start():]):
            return text[m.start():].strip() + "\n"
        return None
    return blocks[-1].strip() + "\n"


def _strip_comments(src: str) -> str:
    src = re.sub(r"/\*.*?\*/", " ", src, flags=re.S)
    src = re.sub(r"//[^\n]*", " ", src)
    return re.sub(r'"(?:\\.|[^"\\])*"', '""', src)


def static_guard(test_src: str, target: Target) -> list[str]:
    code = _strip_comments(test_src)
    problems = [why for pat, why in BANNED if re.search(pat, code)]
    raw_imports = re.findall(r'import\s+(?:[^;]*?from\s+)?"([^"]+)"\s*;', test_src)
    for imp in raw_imports:
        if not (imp.startswith("forge-std/") or imp == target.import_path):
            problems.append(f'import "{imp}" is not allowed (only forge-std/* and "{target.import_path}")')
    if target.import_path not in raw_imports:
        problems.append(f'the test must import "{target.import_path}"')
    contract_names = set(re.findall(r"\bcontract\s+(\w+)", _strip_comments(target.source)))
    shadowed = contract_names & set(re.findall(r"\b(?:contract|library|interface)\s+(\w+)", code))
    if shadowed:
        problems.append(f"the test redefines contract(s) from the target: {sorted(shadowed)}")
    if not re.search(r"\bfunction\s+(invariant_\w*|testFuzz_\w*|test\w*)\s*\(", code):
        problems.append("no test or invariant functions found")
    return problems


def _rewrite_import(test_src: str, target: Target, new_path: str) -> str:
    pat = re.compile(r'(import\s+(?:[^;]*?from\s+)?")' + re.escape(target.import_path) + r'("\s*;)')
    return pat.sub(lambda m: m.group(1) + new_path + m.group(2), test_src)


def _forge(args: list[str], cwd: Path, timeout: float, env: dict | None = None) -> subprocess.CompletedProcess:
    e = {**os.environ, "NO_COLOR": "1", "FOUNDRY_DISABLE_NIGHTLY_WARNING": "1", **(env or {})}
    return subprocess.run([FORGE, *args], cwd=cwd, capture_output=True, text=True, timeout=timeout, env=e)


def _new_workspace(root: Path | None) -> Path:
    wd = Path(tempfile.mkdtemp(prefix="igym_", dir=root))
    shutil.copy(TEMPLATE / "foundry.toml", wd / "foundry.toml")
    (wd / "lib").symlink_to((TEMPLATE / "lib").resolve())
    (wd / "src").mkdir()
    (wd / "test").mkdir()
    # Prebuilt forge-std artifacts: forge reuses them because paths and contents match.
    for d in ("cache", "out"):
        if (TEMPLATE / d).exists():
            shutil.copytree(TEMPLATE / d, wd / d)
    return wd


def _compile_errors(out: str, limit: int = 4) -> str:
    errs = []
    for m in ERROR_RE.finditer(out):
        start = m.start()
        block = out[start:start + 600].split("\n\n")[0]
        errs.append(block.strip())
        if len(errs) >= limit:
            break
    return "\n\n".join(errs) if errs else out[-1500:]


def _parse_results(stdout: str) -> dict:
    """forge test --json -> {"<file>:<contract>": {"<test>": (status, reason)}}"""
    start = stdout.find("{")
    data = json.loads(stdout[start:]) if start >= 0 else {}
    res = {}
    for key, suite in data.items():
        res[key] = {name: (tr.get("status"), (tr.get("reason") or "")[:400],
                           (tr.get("counterexample") or None))
                    for name, tr in suite.get("test_results", {}).items()}
    return res


def _failure_feedback(results: dict, limit: int = 5) -> str:
    lines = []
    for suite, tests in results.items():
        for name, (status, reason, cex) in tests.items():
            if status != "Success":
                cx = ""
                if isinstance(cex, dict) and cex.get("args"):
                    cx = f" args={str(cex.get('args'))[:200]}"
                elif isinstance(cex, list) and cex:
                    calls = [f"{c.get('signature', '?')}({c.get('args', '')})" for c in cex[-4:] if isinstance(c, dict)]
                    cx = " sequence=" + " -> ".join(calls)[:400]
                lines.append(f"[FAIL] {name}: {reason}{cx}")
                if len(lines) >= limit:
                    return "\n".join(lines)
    return "\n".join(lines)


def grade(test_src: str, target: Target, mutant_ids: list[str] | None = None, *, workdir: Path | None = None,
          build_timeout: float = 240, test_timeout: float = 120, keep: bool = False,
          fuzz_env: dict | None = None) -> GradeResult:
    """Grade one candidate test file. ``mutant_ids`` limits the kill stage to a subset (None = all)."""
    t0 = time.time()
    res = GradeResult(stage="guard")
    res.n_invariants = len(re.findall(r"\bfunction\s+invariant_\w*\s*\(", test_src))
    res.n_tests = len(re.findall(r"\bfunction\s+test\w*\s*\(", test_src)) + res.n_invariants
    problems = static_guard(test_src, target)
    if problems:
        res.guard_violations = problems
        res.feedback = "Your test file was rejected before compiling:\n- " + "\n- ".join(problems)
        return res

    wd = _new_workspace(workdir)
    try:
        (wd / "src" / target.file_name).write_text(target.source)
        (wd / TEST_PATH).write_text(test_src)
        res.stage = "compile"
        p = _forge(["build", "--offline"], wd, build_timeout)
        res.secs["build"] = round(time.time() - t0, 2)
        out = p.stdout + p.stderr
        if p.returncode != 0:
            res.feedback = "Compilation failed:\n" + _compile_errors(out)
            return res

        res.stage = "pass"
        t1 = time.time()
        p = _forge(["test", "--offline", "--json", "--fuzz-seed", "0x1"], wd, test_timeout, fuzz_env)
        res.secs["original"] = round(time.time() - t1, 2)
        try:
            results = _parse_results(p.stdout)
        except json.JSONDecodeError:
            res.stage = "infra"
            res.feedback = (p.stdout + p.stderr)[-1500:]
            return res
        n_run = sum(len(t) for t in results.values())
        if n_run == 0:
            res.feedback = "No tests ran. Name tests test*/testFuzz_* and invariants invariant_*, inside a contract inheriting Test."
            return res
        fails = _failure_feedback(results)
        if fails:
            res.feedback = ("These tests FAIL on the original, correct contract. Every test must pass on it; "
                            "fix the test (bounds, setup, expected values), not by deleting the property:\n" + fails)
            return res

        res.stage = "graded"
        mutants = [m for m in target.mutants if mutant_ids is None or m["id"] in set(mutant_ids)]
        res.graded_mutants = [m["id"] for m in mutants]
        if not mutants:
            return res
        # Kill stage: one build + one test run over all mutant copies.
        (wd / TEST_PATH).unlink()
        mut_dir = wd / "mut"
        for i, m in enumerate(mutants):
            d = mut_dir / f"m{i}"
            d.mkdir(parents=True)
            (d / target.file_name).write_text(m["source"])
            (wd / "test" / f"M{i}.t.sol").write_text(_rewrite_import(test_src, target, f"../mut/m{i}/{target.file_name}"))
        t2 = time.time()
        p = _forge(["build", "--offline"], wd, build_timeout)
        res.secs["mut_build"] = round(time.time() - t2, 2)
        if p.returncode != 0:
            # A mutant whose copy no longer compiles (e.g. the test calls something the mutant changed) breaks the
            # whole batch; fall back to per-mutant builds so one bad copy cannot void the grade.
            killed = _per_mutant_fallback(wd, target, test_src, mutants, build_timeout, test_timeout, fuzz_env)
            res.killed = killed
            res.secs["fallback"] = True
        else:
            t3 = time.time()
            p = _forge(["test", "--offline", "--json", "--fuzz-seed", "0x1"], wd, test_timeout, fuzz_env)
            res.secs["mut_test"] = round(time.time() - t3, 2)
            results = _parse_results(p.stdout)
            killed = set()
            for key, tests in results.items():
                mm = re.search(r"test/M(\d+)\.t\.sol", key)
                if mm and any(st != "Success" for st, _, _ in tests.values()):
                    killed.add(int(mm.group(1)))
            res.killed = [mutants[i]["id"] for i in sorted(killed)]
        return res
    except subprocess.TimeoutExpired as e:
        res.feedback = (f"Timed out ({e.timeout:.0f}s). Keep fuzz handlers bounded and loops short: bound() every loop "
                        "count and array length (a few dozen at most), and avoid recursion over fuzzed sizes.")
        if res.stage == "graded":
            res.stage = "pass"   # a suite too slow to grade earns nothing
        return res
    finally:
        res.secs["total"] = round(time.time() - t0, 2)
        if not keep:
            shutil.rmtree(wd, ignore_errors=True)


def _per_mutant_fallback(wd, target, test_src, mutants, build_timeout, test_timeout, fuzz_env) -> list[str]:
    for f in (wd / "test").glob("M*.t.sol"):
        f.unlink()
    killed = []
    for i, m in enumerate(mutants):
        t = wd / "test" / "One.t.sol"
        t.write_text(_rewrite_import(test_src, target, f"../mut/m{i}/{target.file_name}"))
        p = _forge(["test", "--offline", "--json", "--fuzz-seed", "0x1", "--fail-fast"], wd, test_timeout, fuzz_env)
        if p.returncode != 0:
            out = p.stdout + p.stderr
            if "Compiler run failed" in out or "Error (" in out[:4000]:
                continue  # a copy that does not compile is not a kill
            killed.append(m["id"])
    return killed


def warm_template() -> None:
    """Compile forge-std once in the template so every workspace starts with its artifacts."""
    wd = TEMPLATE
    (wd / "src").mkdir(exist_ok=True)
    (wd / "test").mkdir(exist_ok=True)
    (wd / "test" / "Warm.t.sol").write_text(
        'pragma solidity ^0.8.20;\nimport "forge-std/Test.sol";\ncontract Warm is Test { function test_w() public {} }\n')
    p = _forge(["build", "--offline"], wd, 600)
    (wd / "test" / "Warm.t.sol").unlink()
    if p.returncode != 0:
        raise RuntimeError(p.stdout + p.stderr)


def source_hash(src: str) -> str:
    return hashlib.sha256(src.encode()).hexdigest()[:16]
