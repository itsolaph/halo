"""Build the system-prompt addition for the prompted-baseline arm (Stage C).

Question it answers: is ck12's gain just what a better prompt would give the base model? The base model gets
the same task prompt plus (1) written advice on what high-kill suites do and (2) one complete worked example.

The example is picked by a rule, not by hand: among the 236 task rows of the SFT set, the first-shot rows
with kill rate 1.0, shortest test file first. The target is a training family (multiset_counter), so it
tells the model nothing about the evaluation families.

  python3 selfdistill/make_prompted_baseline.py   # writes invariantgym/prompts/strong_baseline.md
"""
import ast
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SFT = os.path.join(ROOT, "dataset_ck12", "data", "train.jsonl")
OUT = os.path.join(ROOT, "invariantgym", "prompts", "strong_baseline.md")

ADVICE = """How strong suites for this grader are written (follow it):
- First make sure the file compiles and passes. A suite that fails on the correct contract scores zero, so
  never assert something you have not checked against the code. Read every function before writing a test.
- Then aim at mutants. Each broken copy flips one operator, drops one check or assignment, or deletes one
  statement. For every `require`/`if ... revert`, write a test that hits the failing side with vm.expectRevert
  and one that sits exactly on the boundary (==, max, max+1, zero, empty). For every state change, assert the
  exact resulting values with assertEq, not just that the call succeeded. Check return values of view
  functions after each mutation, and check events with vm.expectEmit where the contract emits them.
- Add a stateful invariant with a small handler that calls the mutating functions with bound() inputs and
  keeps a simple reference model (counts, sums, a mirror array or mapping) that the invariant compares
  against the contract. Keep handler work small.
- Add a few fuzz tests for round trips and arithmetic (add then remove, encode then decode, ordering).
- Use only forge-std and the contract's own import. No cheatcodes outside expectRevert, expectEmit, prank,
  warp, roll, deal, bound, assume, label.

Below is one complete example: a contract of a different kind than the one you will get, and a suite for it
that passed and caught every broken copy."""


def main():
    rows = [json.loads(x) for x in open(SFT)]
    cands = []
    for r in rows:
        if r["kind"] != "first_shot" or float(r["kill_rate"] or 0) < 1.0:
            continue
        msgs = ast.literal_eval(r["messages"]) if isinstance(r["messages"], str) else r["messages"]
        code = re.findall(r"```solidity\s*\n(.*?)```", msgs[-1]["content"], re.S)
        if code:
            cands.append((len(code[-1]), r["target_id"], msgs, code[-1]))
    cands.sort(key=lambda c: (c[0], c[1]))
    n, tid, msgs, suite = cands[0]
    user = next(m["content"] for m in msgs if m["role"] == "user")
    contract = re.findall(r"```solidity\s*\n(.*?)```", user, re.S)[0]
    text = (f"{ADVICE}\n\nExample contract ({tid}):\n```solidity\n{contract.strip()}\n```\n\n"
            f"Example suite (kill rate 1.0):\n```solidity\n{suite.strip()}\n```\n")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "w").write(text)
    print(f"example {tid}: suite {n} chars; {len(cands)} candidates; wrote {OUT} ({len(text)} chars)")


if __name__ == "__main__":
    main()
