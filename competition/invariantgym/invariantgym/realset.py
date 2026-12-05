"""Pick the real-contract transfer set by fixed rules, so no contract is hand-chosen.

Rules (written before any model saw these contracts; PREREG_stageC.md repeats them):
  1. Candidates: every .sol file under the vendored OpenZeppelin v5.4.0 `contracts/{access,finance,token,utils}`
     and solmate `src/`. Skipped: paths with mocks/, interfaces/, vendor/, test/, files whose name is an
     interface (I + capital letter), and files that define no contract or library of their own.
  2. Contracts under test = every `contract`, `abstract contract` and `library` the file itself defines.
     Files sharing a contract name with the training corpus (the nine OpenZeppelin libraries in
     corpus/manifest.json) are skipped.
  3. The original file must be at most 400 lines and the flattened bundle must compile with solc 0.8.28.
  4. Gambit mutants (its own deterministic downsample to 60 per contract) that compile, deduplicated by
     comment-free source (many files are libraries or abstract contracts, whose mutants leave every deployable
     bytecode unchanged, so bytecode dedup would drop them all); the target needs at least 8 mutants.
     Tests reach libraries and abstract contracts the usual way: `using L for ...` or a harness contract
     that inherits the abstract one, written inside the test file.
  5. Order the eligible files by sha256 of their path and keep the first 100.
No calibration: every distinct mutant counts, so equivalent mutants (which no test can kill) stay in. That
lowers both models' kill rates by the same mutants; the paired difference is the number to read.

  python -m invariantgym.realset select --out targets/transfer      # writes manifest + targets
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import hashlib
import json
import os
import re
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
CORPUS = HERE / "corpus"
ROOTS = [("vendor/openzeppelin-contracts/contracts", ("access", "finance", "token", "utils"), "openzeppelin",
          "OpenZeppelin/openzeppelin-contracts v5.4.0 (MIT)"),
         ("vendor/solmate/src", None, "solmate", "transmissions11/solmate (AGPL-3.0-only)")]
SKIP_PARTS = {"mocks", "interfaces", "vendor", "test", "tests"}
MAX_LINES, MIN_MUTANTS, KEEP = 400, 8, 100
DEF = re.compile(r"^\s*(?:abstract\s+)?(contract|library)\s+(\w+)", re.M)


def candidates() -> list[dict]:
    train_names = {c for e in json.loads((CORPUS / "manifest.json").read_text()) for c in e["mutate"]}
    out = []
    for root, subs, fam, origin in ROOTS:
        base = CORPUS / root
        for f in sorted(base.rglob("*.sol")):
            rel = f.relative_to(base)
            if subs and rel.parts[0] not in subs:
                continue
            if SKIP_PARTS & set(rel.parts[:-1]) or re.match(r"I[A-Z]", f.name):
                continue
            src = re.sub(r"/\*.*?\*/|//[^\n]*", "", f.read_text(), flags=re.S)
            names = [n for _, n in DEF.findall(src)]
            if not names or set(names) & train_names:
                continue
            path = str(f.relative_to(CORPUS))
            lic = "AGPL-3.0-only" if fam == "solmate" else "MIT"
            out.append({"id": "real_" + fam[:2] + "_" + re.sub(r"\W", "_", str(rel.with_suffix("")).lower()),
                        "family": fam, "split": "transfer", "path": path, "mutate": names, "solc": "0.8.28",
                        "license": lic, "origin": f"{origin}, file {rel}"})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["select"])
    ap.add_argument("--out", default=str(HERE / "targets" / "transfer"))
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args()
    os.environ.setdefault("INVARIANTGYM_GAMBIT_N", "60")
    os.environ.setdefault("INVARIANTGYM_DEDUP", "source")
    from . import build_targets as bt
    lib = CORPUS / "lib"
    if not lib.exists() and not lib.is_symlink():
        lib.symlink_to(os.path.relpath(HERE / "template" / "lib", CORPUS))

    cands = sorted(candidates(), key=lambda e: hashlib.sha256(e["path"].encode()).hexdigest())
    print(f"{len(cands)} candidate files", flush=True)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    log = {"candidates": len(cands), "rejected": {}, "kept": []}

    def one(e):
        try:
            n = (CORPUS / e["path"]).read_text().count("\n")
            if n > MAX_LINES:
                return e, None, f"{n} lines > {MAX_LINES}"
            t = bt.build(e, CORPUS, 10 ** 6)
        except Exception as ex:  # noqa: BLE001 - recorded as a rejection reason
            return e, None, str(ex)[:200]
        if len(t["mutants"]) < MIN_MUTANTS:
            return e, None, f"{len(t['mutants'])} distinct mutants < {MIN_MUTANTS}"
        t["killable"] = [m["id"] for m in t["mutants"]]   # no calibration: every distinct mutant counts
        return e, t, None

    # walk the hash order in batches until KEEP files are eligible; later files are never looked at
    i = 0
    while len(log["kept"]) < KEEP and i < len(cands):
        batch = cands[i:i + a.jobs * 3]
        i += len(batch)
        with cf.ThreadPoolExecutor(a.jobs) as ex:
            for e, t, err in ex.map(one, batch):
                if err:
                    log["rejected"][e["path"]] = err
                    print(f"[skip] {e['path']}: {err}", flush=True)
                elif len(log["kept"]) < KEEP:
                    (out / f"{t['target_id']}.json").write_text(json.dumps(t))
                    log["kept"].append({"id": t["target_id"], "path": e["path"], "mutants": len(t["mutants"]),
                                        "lines": t["source"].count("\n")})
                    print(f"[ok {len(log['kept'])}] {e['path']}: {len(t['mutants'])} mutants", flush=True)
    log["looked_at"] = i
    (out.parent / "transfer_selection.json").write_text(json.dumps(log, indent=1))
    print(f"kept {len(log['kept'])} of {i} files looked at ({len(cands)} candidates)")


if __name__ == "__main__":
    main()
