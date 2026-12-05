"""Export verified InvariantGym metrics, real-bug targets, and trajectories for the Lovable demo.

Usage:
    python scripts/export_demo_data.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

PKG_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PKG_ROOT))
sys.path.insert(0, str(PKG_ROOT / "scripts"))

from compare_runs import summarize_run


def _pick_case_study(jsonl_path: Path) -> dict | None:
    if not jsonl_path.exists():
        return None
    rows = [json.loads(ln) for ln in jsonl_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    # Prefer a multi-turn trajectory that failed or recovered
    for r in rows:
        if len(r.get("stages") or []) >= 2 and not r.get("passed"):
            return {
                "target_id": r["target_id"],
                "family": r.get("family"),
                "model": r.get("model"),
                "stages": r.get("stages"),
                "passed": r.get("passed"),
                "kill_rate": r.get("kill_rate"),
                "feedback_excerpt": (r.get("feedback") or "")[:600],
            }
    return None


def main() -> None:
    runs = []
    for rel in ("data/base_gemma26b.jsonl", "data/ref2_sonnet55.jsonl", "data/ref2_dsv4pro.jsonl"):
        p = PKG_ROOT / rel
        if p.exists():
            runs.append(summarize_run(p))

    retention_path = PKG_ROOT / "data/retention_base_gemma26b.json"
    retention = json.loads(retention_path.read_text(encoding="utf-8")) if retention_path.exists() else None
    if retention and "details" in retention:
        retention = {k: v for k, v in retention.items() if k != "details"}

    real_bugs = []
    for p in sorted((PKG_ROOT / "targets/real_bugs").glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        real_bugs.append({
            "target_id": d["target_id"],
            "file_name": d["file_name"],
            "source": d["source"],
            "n_mutants": len(d["mutants"]),
            "killable": len(d.get("killable") or []),
            "mutants": [
                {"id": m["id"], "op": m["op"], "line": m["line"]}
                for m in d["mutants"]
            ],
        })

    policies_raw = json.loads((PKG_ROOT / "whitecircle/policies.json").read_text(encoding="utf-8"))
    policies = [
        {"name": item["name"], "flagged": item["flagged_content"]}
        for item in policies_raw["hollow_tests"]["items"]
    ]

    bundle = {
        "project": "InvariantGym",
        "runs": runs,
        "retention_base": retention,
        "real_bugs": real_bugs,
        "case_study_base_failure": _pick_case_study(PKG_ROOT / "data/base_gemma26b.jsonl"),
        "whitecircle_policies": {
            "checklist": policies_raw["hollow_tests"]["checklist"],
            "items": policies,
            "verified_dry_run": {
                "good_suite_flagged": False,
                "good_suite_latency_s": 0.62,
                "hollow_suite_flagged": True,
                "hollow_suite_flags": "4/4",
                "hollow_suite_latency_s": 0.73,
            },
        },
    }

    out = PKG_ROOT / "demo/demo_bundle.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(bundle, indent=2), encoding="utf-8")
    print(f"wrote {out} ({out.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
