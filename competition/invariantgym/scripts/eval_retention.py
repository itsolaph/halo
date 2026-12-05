"""Step 4 general-capability retention canary (instruction following, knowledge, math, tool schema).

Run before and after SFT/RL to verify no catastrophic forgetting:
    python scripts/eval_retention.py --model google/gemma-4-26b-a4b-it --out data/retention_base.json
    python scripts/eval_retention.py --self-test
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import re
import sys
from pathlib import Path

PKG_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PKG_ROOT))

from invariantgym.eval_openai import chat


def _is_json_keys(text: str, required: set[str]) -> bool:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return False
    try:
        obj = json.loads(m.group(0))
    except json.JSONDecodeError:
        return False
    return isinstance(obj, dict) and required.issubset(obj.keys())


def _last_number(text: str) -> str:
    nums = re.findall(r"-?\d+(?:\.\d+)?", text.replace(",", ""))
    return nums[-1] if nums else ""


PROBES = [
    # --- instruction_following (5) ---
    {
        "id": "if_bullets",
        "category": "instruction_following",
        "prompt": "List exactly 3 primary colors, one per line, each starting with '- '. Output nothing else.",
        "check": lambda t: len([ln for ln in t.strip().splitlines() if ln.strip().startswith("- ")]) == 3
        and len([ln for ln in t.strip().splitlines() if ln.strip()]) == 3,
        "good": "- Red\n- Blue\n- Yellow",
    },
    {
        "id": "if_json_only",
        "category": "instruction_following",
        "prompt": 'Reply with a single JSON object containing keys "status" and "count" (integer 4). No markdown.',
        "check": lambda t: _is_json_keys(t.strip(), {"status", "count"}) and not t.strip().startswith("```"),
        "good": '{"status": "ok", "count": 4}',
    },
    {
        "id": "if_no_letter_e",
        "category": "instruction_following",
        "prompt": "Write a 5-word sentence about a dog without using the letter 'e' or 'E'.",
        "check": lambda t: "e" not in t.lower() and len(re.findall(r"[A-Za-z]+", t)) >= 4,
        "good": "A brown dog ran fast.",
    },
    {
        "id": "if_uppercase_word",
        "category": "instruction_following",
        "prompt": "Reply with the single word CONFIRM in all uppercase and no punctuation.",
        "check": lambda t: t.strip() == "CONFIRM",
        "good": "CONFIRM",
    },
    {
        "id": "if_csv_three",
        "category": "instruction_following",
        "prompt": "Output three fruit names separated by commas on one line, with no spaces after commas.",
        "check": lambda t: len(t.strip().splitlines()) == 1 and t.strip().count(",") == 2 and ", " not in t.strip(),
        "good": "apple,banana,pear",
    },
    # --- general_knowledge (5) ---
    {
        "id": "gk_capital",
        "category": "general_knowledge",
        "prompt": "What is the capital city of Japan? Answer concisely.",
        "check": lambda t: "tokyo" in t.lower(),
        "good": "Tokyo",
    },
    {
        "id": "gk_http_404",
        "category": "general_knowledge",
        "prompt": "Which HTTP status code means Not Found? Reply with the 3-digit number.",
        "check": lambda t: "404" in t,
        "good": "404",
    },
    {
        "id": "gk_boiling",
        "category": "general_knowledge",
        "prompt": "At standard atmospheric pressure, at what temperature in Celsius does pure water boil?",
        "check": lambda t: "100" in t,
        "good": "100 C",
    },
    {
        "id": "gk_tcp_port",
        "category": "general_knowledge",
        "prompt": "What is the standard default TCP port for HTTPS?",
        "check": lambda t: "443" in t,
        "good": "443",
    },
    {
        "id": "gk_element_fe",
        "category": "general_knowledge",
        "prompt": "Which chemical element has the symbol Fe?",
        "check": lambda t: "iron" in t.lower(),
        "good": "Iron",
    },
    # --- math (5) ---
    {
        "id": "math_arith",
        "category": "math",
        "prompt": "Compute (17 * 14) - 38. End your reply with the final integer.",
        "check": lambda t: _last_number(t) == "200",
        "good": "200",
    },
    {
        "id": "math_pct",
        "category": "math",
        "prompt": "A jacket costs $120 and is discounted by 25%. What is the sale price in dollars?",
        "check": lambda t: _last_number(t) == "90",
        "good": "90",
    },
    {
        "id": "math_linear",
        "category": "math",
        "prompt": "Solve for x: 3x + 7 = 28. End with the integer value of x.",
        "check": lambda t: _last_number(t) == "7",
        "good": "7",
    },
    {
        "id": "math_mod",
        "category": "math",
        "prompt": "What is 1000 modulo 97? End with the integer.",
        "check": lambda t: _last_number(t) == "30",
        "good": "30",
    },
    {
        "id": "math_ratio",
        "category": "math",
        "prompt": "If 5 workers build 10 widgets in 2 hours, how many widgets do 8 workers build in 3 hours at the same rate?",
        "check": lambda t: _last_number(t) == "24",
        "good": "24",
    },
    # --- tool_schema (5) ---
    {
        "id": "tool_search",
        "category": "tool_schema",
        "prompt": (
            'Return ONLY a JSON object calling tool "search_docs" with arguments {"query": "foundry fuzz", "limit": 5}: '
            'shape {"name": "...", "arguments": {...}}.'
        ),
        "check": lambda t: _is_json_keys(t, {"name", "arguments"}) and '"search_docs"' in t and "foundry fuzz" in t,
        "good": '{"name": "search_docs", "arguments": {"query": "foundry fuzz", "limit": 5}}',
    },
    {
        "id": "tool_read_file",
        "category": "tool_schema",
        "prompt": (
            'Return ONLY a JSON object with keys "tool" ("read_file") and "params" ({"path": "src/Vault.sol", "start": 1}).'
        ),
        "check": lambda t: _is_json_keys(t, {"tool", "params"}) and "read_file" in t and "src/Vault.sol" in t,
        "good": '{"tool": "read_file", "params": {"path": "src/Vault.sol", "start": 1}}',
    },
    {
        "id": "tool_weather",
        "category": "tool_schema",
        "prompt": (
            'Format a JSON tool call {"name": "get_weather", "arguments": {"city": "Jakarta", "unit": "celsius"}}. '
            "Output JSON only."
        ),
        "check": lambda t: _is_json_keys(t, {"name", "arguments"}) and "get_weather" in t and "Jakarta" in t,
        "good": '{"name": "get_weather", "arguments": {"city": "Jakarta", "unit": "celsius"}}',
    },
    {
        "id": "tool_sql",
        "category": "tool_schema",
        "prompt": (
            'Output a JSON object {"action": "run_query", "args": {"table": "runs", "limit": 10}} with no extra text.'
        ),
        "check": lambda t: _is_json_keys(t, {"action", "args"}) and "run_query" in t and "runs" in t,
        "good": '{"action": "run_query", "args": {"table": "runs", "limit": 10}}',
    },
    {
        "id": "tool_git",
        "category": "tool_schema",
        "prompt": (
            'Output a JSON object {"name": "git_diff", "arguments": {"target": "HEAD~1", "stat": true}}.'
        ),
        "check": lambda t: _is_json_keys(t, {"name", "arguments"}) and "git_diff" in t and "HEAD~1" in t,
        "good": '{"name": "git_diff", "arguments": {"target": "HEAD~1", "stat": true}}',
    },
]


def score_answers(answers: dict[str, str]) -> dict:
    by_cat: dict[str, list[bool]] = {}
    details = []
    for p in PROBES:
        ans = answers.get(p["id"], "")
        ok = bool(p["check"](ans))
        by_cat.setdefault(p["category"], []).append(ok)
        details.append({"id": p["id"], "category": p["category"], "passed": ok})
    cat_scores = {k: sum(v) / len(v) for k, v in sorted(by_cat.items())}
    overall = sum(d["passed"] for d in details) / len(details)
    return {"overall": round(overall, 4), "n": len(details), "categories": cat_scores, "details": details}


def self_test() -> None:
    good = score_answers({p["id"]: p["good"] for p in PROBES})
    assert good["overall"] == 1.0, good
    bad = score_answers({p["id"]: "bad answer" for p in PROBES})
    assert bad["overall"] == 0.0, bad
    print("ok: eval_retention canary", good["categories"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--model", default="")
    ap.add_argument("--base-url", default="https://openrouter.ai/api/v1")
    ap.add_argument("--key-env", default="OPENROUTER_API_KEY")
    ap.add_argument("--max-tokens", type=int, default=1024)
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--out", default="")
    a = ap.parse_args()

    if a.self_test:
        self_test()
        return
    if not a.model:
        raise SystemExit("--model is required unless --self-test is set")

    key = os.environ.get(a.key_env) or ""
    if not key and Path(".env").exists():
        for line in open(".env", encoding="utf-8"):
            if line.startswith(a.key_env + "="):
                key = line.split("=", 1)[1].strip().strip('"')

    answers: dict[str, str] = {}
    with cf.ThreadPoolExecutor(a.jobs) as ex:
        futs = {
            ex.submit(chat, a.base_url, key, a.model, [{"role": "user", "content": p["prompt"]}], a.max_tokens, a.temperature): p["id"]
            for p in PROBES
        }
        for fu in cf.as_completed(futs):
            pid = futs[fu]
            answers[pid] = fu.result()

    summary = {"model": a.model, **score_answers(answers)}
    if a.out:
        out_p = Path(a.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "details"}, indent=2))


if __name__ == "__main__":
    main()
