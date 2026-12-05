"""Turn Solidity contracts into InvariantGym targets.

A target is one self-contained file (flattened with ``forge flatten``) plus Gambit mutants of the named
contracts only (dependencies stay intact). Mutants are deduplicated by optimized runtime bytecode, which drops
mutants identical to the original or to each other, the cheap half of equivalent-mutant filtering. The other
half, dropping mutants no strong reference suite kills, is ``invariantgym.calibrate``.

usage: python -m invariantgym.build_targets --manifest corpus/manifest.json --corpus corpus --out targets
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

GAMBIT = os.environ.get("INVARIANTGYM_GAMBIT", shutil.which("gambit") or os.path.expanduser("~/.cargo/bin/gambit"))
SOLC_DIR = Path(os.environ.get("SVM_DIR", os.path.expanduser("~/.local/share/svm")))
FORGE = shutil.which("forge") or "forge"


def solc_path(version: str) -> str:
    exe = SOLC_DIR / version / f"solc-{version}"
    if not exe.exists():
        raise RuntimeError(f"solc {version} not installed under {SOLC_DIR} (forge build once with that version)")
    return str(exe)


def flatten(corpus: Path, rel_path: str, solc_version: str, lic: str = "MIT") -> str:
    p = subprocess.run([FORGE, "flatten", rel_path], cwd=corpus, capture_output=True, text=True, timeout=120)
    if p.returncode != 0:
        raise RuntimeError(f"forge flatten {rel_path}: {p.stderr[-500:]}")
    src = p.stdout
    # One exact pragma, so forge, solc and Gambit all compile the same thing.
    src = re.sub(r"^\s*pragma\s+solidity\s+[^;]+;\s*$", "", src, flags=re.M)
    src = re.sub(r"^\s*//\s*SPDX-License-Identifier:[^\n]*$", "", src, flags=re.M)
    body = re.sub(r"\n{3,}", "\n\n", src).strip()
    return f"// SPDX-License-Identifier: {lic}\npragma solidity {solc_version};\n\n{body}\n"


def runtime_hash(solc: str, path: Path) -> str | None:
    p = subprocess.run([solc, "--optimize", "--metadata-hash", "none", "--bin-runtime", str(path)],
                       capture_output=True, text=True, timeout=180)
    if p.returncode != 0:
        return None
    bins = re.findall(r"Binary of the runtime part:\s*\n([0-9a-f]*)", p.stdout)
    return hashlib.sha256("|".join(bins).encode()).hexdigest()


GAMBIT_N = int(os.environ.get("INVARIANTGYM_GAMBIT_N", "0"))  # >0: Gambit's own deterministic downsample (seed 0)
# "source": dedupe mutants by their comment-free source instead of runtime bytecode. Needed when the file under
# test is a library or abstract contract: nothing deployable uses it, so every mutant has the original bytecode.
DEDUP = os.environ.get("INVARIANTGYM_DEDUP", "runtime")


def source_key(path: Path) -> str:
    s = re.sub(r"/\*.*?\*/|//[^\n]*", "", path.read_text(), flags=re.S)
    return hashlib.sha256(re.sub(r"\s+", " ", s).encode()).hexdigest()


def mutate(src: str, file_name: str, contracts: list[str], solc: str) -> tuple[list[dict], int]:
    with tempfile.TemporaryDirectory(prefix="igym_mut_") as td:
        td = Path(td)
        (td / "src").mkdir()
        (td / "src" / file_name).write_text(src)
        orig = runtime_hash(solc, td / "src" / file_name)
        if orig is None:
            raise RuntimeError(f"{file_name}: flattened source does not compile")
        if DEDUP == "source":
            orig = source_key(td / "src" / file_name)
        seen = {orig}
        out, n_raw = [], 0
        for c in contracts:
            od = f"gambit_{c}"
            p = subprocess.run([GAMBIT, "mutate", "--filename", f"src/{file_name}", "--outdir", od, "--solc", solc,
                                "--contract", c, "--no_overwrite"] + (["-n", str(GAMBIT_N)] if GAMBIT_N else []), cwd=td, capture_output=True, text=True, timeout=900)
            res = td / od / "gambit_results.json"
            if p.returncode != 0 or not res.exists():
                raise RuntimeError(f"gambit {file_name}:{c}: {(p.stdout + p.stderr)[-400:]}")
            rows = json.loads(res.read_text())
            n_raw += len(rows)
            for r in rows:
                h = runtime_hash(solc, td / od / r["name"])
                if h is not None and DEDUP == "source":
                    h = source_key(td / od / r["name"])
                if h is None or h in seen:
                    continue
                seen.add(h)
                line = re.search(r"@@ -(\d+)", r.get("diff", ""))
                out.append({"id": f"{c}.{r['id']}", "contract": c, "op": r["description"],
                            "line": int(line.group(1)) + 3 if line else 0,
                            "source": (td / od / r["name"]).read_text(), "diff": r.get("diff", "")})
    return out, n_raw


def find_source_file(corpus: Path, entry_path: str, contract: str) -> Path | None:
    """The original file defining ``contract``: next to the entry, else anywhere in the corpus (vendor first)."""
    entry = (corpus / entry_path).resolve()
    pat = re.compile(r"^\s*(?:abstract\s+)?(?:contract|library)\s+" + re.escape(contract) + r"\b", re.M)
    roots = [entry.parent, corpus / "vendor", corpus / "src"]
    for root in roots:
        for f in sorted(root.rglob("*.sol")):
            if any(part in ("test", "tests", "mocks", "lib", "node_modules") for part in f.parts):
                continue
            try:
                if pat.search(f.read_text(errors="ignore")):
                    return f
            except OSError:
                continue
    return None


def prompt_files(corpus: Path, entry: dict) -> list[dict]:
    """What the model reads: the entry file and the original files of every mutated contract, as in their repo."""
    files, seen = [], set()
    cands = [(corpus / entry["path"]).resolve()] + [find_source_file(corpus, entry["path"], c) for c in entry["mutate"]]
    for f in cands:
        if f is None or f in seen:
            continue
        seen.add(f)
        rel = str(f).split("/vendor/", 1)[-1] if "/vendor/" in str(f) else str(f.relative_to(corpus.resolve()))
        files.append({"path": rel, "source": f.read_text()})
    return files


def build(entry: dict, corpus: Path, max_mutants: int) -> dict:
    v = entry["solc"]
    solc = solc_path(v)
    src = flatten(corpus, entry["path"], v, entry.get("license", "MIT"))
    file_name = entry.get("file_name") or Path(entry["path"]).name
    mutants, n_raw = mutate(src, file_name, entry["mutate"], solc)
    if len(mutants) > max_mutants:
        mutants.sort(key=lambda m: hashlib.sha256((entry["id"] + m["id"]).encode()).hexdigest())
        mutants = sorted(mutants[:max_mutants], key=lambda m: m["line"])
    return {"target_id": entry["id"], "family": entry["family"], "split": entry["split"], "file_name": file_name,
            "source": src, "prompt_files": prompt_files(corpus, entry), "spec": entry.get("spec", ""), "mutate": entry["mutate"], "solc": v,
            "origin": entry.get("origin", ""), "license": entry.get("license", "MIT"),
            "n_gambit": n_raw, "mutants": mutants}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-mutants", type=int, default=150)
    ap.add_argument("--only", default="")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 4) // 2))
    a = ap.parse_args()
    lib = Path(a.corpus) / "lib"   # forge-std lives in template/lib; linked at run time, the repo holds no symlinks
    if not lib.exists() and not lib.is_symlink():
        lib.symlink_to(Path(os.path.relpath(Path(__file__).resolve().parents[1] / "template" / "lib", Path(a.corpus).resolve())))
    entries = json.loads(Path(a.manifest).read_text())
    if a.only:
        keep = set(a.only.split(","))
        entries = [e for e in entries if e["id"] in keep]
    corpus = Path(a.corpus).resolve()

    def one(e):
        try:
            t = build(e, corpus, a.max_mutants)
        except Exception as ex:  # noqa: BLE001
            return e["id"], None, str(ex)
        d = Path(a.out) / t["split"]
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{t['target_id']}.json").write_text(json.dumps(t))
        return e["id"], t, None

    with cf.ThreadPoolExecutor(a.jobs) as ex:
        for tid, t, err in ex.map(one, entries):
            if err:
                print(f"[fail] {tid}: {err}", flush=True)
            else:
                print(f"[ok] {tid} ({t['split']}): {t['n_gambit']} gambit -> {len(t['mutants'])} kept, "
                      f"{t['source'].count(chr(10))} lines", flush=True)


if __name__ == "__main__":
    main()
