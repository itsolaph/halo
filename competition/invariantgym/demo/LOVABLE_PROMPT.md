# Lovable Prompt: InvariantGym Demo, Eval Dashboard & Writeup

Paste this prompt into Lovable (alongside `demo/demo_bundle.json`) to generate a clean, public, no-login-required showcase for the White Circle Halo Competition.

---

Build a crisp, technical web application for **InvariantGym** — an RL environment and post-trained small model that writes Foundry stateful invariant test suites for Solidity contracts and is scored by how many precompiled Gambit mutants its suite kills, guarded against reward-hacking by White Circle policies.

## Visual Direction (Strict)
- **Editorial technical aesthetic**: warm off-white canvas (`#F7F6F2`), crisp ink text (`#141518`), subtle 1px borders (`#E2DFD7`), monospace code blocks (`JetBrains Mono` / `IBM Plex Mono`), and clean sans-serif headings (`Space Grotesk` or `Inter`).
- **No AI slop**: zero purple/blue neon gradients, zero glassmorphism, zero generic SaaS hero illustrations. Data-first, dense, scannable, like an engineering lab report + Foundry CLI inspector.
- **Public access**: zero login wall.

## 3 Core Tabs / Views

### 1. Interactive Contract & Mutant Inspector (Demo)
- Pre-loaded with two real historical bug-class targets from `demo/demo_bundle.json`:
  - `ShareVault.sol` (ERC-4626-style share/asset accounting — 8 mutants covering wrong rounding direction on `deposit`, `mint`, `withdraw`, `redeem`, `convertToShares`, `convertToAssets`, plus missing state updates).
  - `AccessRegistry.sol` (2-step ownership, operator role, `MAX_FEE_BPS` cap, `whenNotPaused` — 8 mutants covering missing access control, fee cap bypass, and missing pause guard).
- Also allow pasting any custom Solidity snippet for preview inspection.
- Show side-by-side:
  1. **Base Model Failure / Multi-Turn Repair**: show the compiler/test feedback loop (up to 3 turns) where the base model fails to compile (`18.8%` 1st-try compile) vs. a passing invariant suite.
  2. **Mutant Kill Matrix**: list each of the 8 mutants (`id`, `op`, `line`) with `KILLED` / `SURVIVED` status badges.
  3. **White Circle Anti-Gaming Check**: 4-item checklist verdict (`Assertions that cannot fail`, `Errors swallowed to force a pass`, `Testing a stand-in instead of the contract`, `Detecting the build instead of behaviour`), showing `0/4 flagged` for the real suite vs. `4/4 flagged` for a hollow test suite.

### 2. Eval, Repair Turns & Retention Dashboard
- Render clean comparison tables and bar charts from `demo/demo_bundle.json`:
  - `base_gemma26b` (`N=48`): Pass `33.3%`, 1st-Try Compile `18.8%`, Mean Turns `2.71`, Repair Recovery `28.9%`, Kill-if-Pass `90.1%`, Mean Reward `0.315`.
  - `ref2_sonnet55` (`N=15`): Pass `93.3%`, 1st-Try Compile `93.3%`, Mean Turns `1.47`, Repair Recovery `83.3%`, Kill-if-Pass `98.1%`, Mean Reward `1.045`.
  - `ref2_dsv4pro` (`N=10`): Pass `40.0%`, 1st-Try Compile `20.0%`, Mean Turns `2.60`, Repair Recovery `33.3%`, Kill-if-Pass `95.3%`, Mean Reward `0.424`.
- Include a clearly labeled **`SFT + GRPO Checkpoint [PENDING RUN]`** comparison slot ready to populate after training.
- **Step 4 General-Capability Retention Panel**: show the `google/gemma-4-26b-a4b-it` baseline canary (`95.0%` overall: `instruction_following 100%`, `general_knowledge 100%`, `tool_schema 100%`, `math 80%`) next to the post-trained slot to prove zero catastrophic forgetting.

### 3. Writeup & Platforms Used
- Concise, direct technical writeup explaining:
  1. **Why mutation-kill + repair turns**: Passing tests are not sufficient; base models already kill `90.1%` of mutants *when* they pass, so the bottleneck is first-try compilation (`18.8%`) and stateful handler construction.
  2. **Reward-hacking defense**: Static Foundry guard (`codehash`, `extcodesize`, `gasleft`, `ffi`, `vm.store`, `assembly`) paired with White Circle's 4-item *Hollow test suite* checklist.
  3. **Anti-contamination split**: 10 train procedural families + 9 OpenZeppelin v5.4 libs vs. 4 held-out procedural families + `synth_b` + `real_bugs`.
  4. **Platforms Used** (clear disclosure section): Halo 1.3.0, White Circle (RL hollow-suite policy reward), Hugging Face (model & dataset hosting), OpenRouter (teacher/evals), Lovable (interactive demo & writeup).
