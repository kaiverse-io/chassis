# Harness & Skill A/B Empirical Scorecard

- **Date:** 2026-12-06
- **Branch:** `feat/harness-ab-experiments` (base: `main`)
- **Harnesses & Models Tested:**
  - `Claude Code 2.1.220` (`claude-sonnet-5` for E1/E2/E3a; `claude-haiku-4-5-20251001` reported on E3b before fixture fix)
  - `codex-cli 0.169.0` (`gpt-6.2-sol` for E3a cross-family spot-check, fixed E3b, and E3c)
- **Local Resource Policy:** All trials ran in isolated temporary clones/directories with read-only or single-file targeted checks (`pytest` / `ruff C901`). Zero full local CI runs.
- **Note on Quota Limits & Partial Arms:**
  - `Claude Code` hit its rolling session quota (`resets 3:50pm IST`) during `E2 C_cage_150L` (trial 2 onward returned 0-token quota errors), so `C_cage_150L` is marked **blocked** rather than scored against `A_none` / `B_posture_20L`.
  - `E3c` on `Codex` completed `A_baseline` (6/6) and 5/5 `B_lean_research` in the first run (stopped by a 120s timeout on the 12th call), then `6/6` `A_baseline` + `2/2` `B_lean_research` in the second run before hitting Codex's rolling usage limit (`1:55 PM`). `E3c` is therefore reported as **partial** and excluded from `results/golden/`.
  - `template/evals/dev/ablate_skill.py` CLI invocation is blocked locally by `no-local-heavy-guard`; the exported `results/golden/*.json` fixtures await `ci-remote` execution.

---

## 1. Executive Summary & Verdicts

| Experiment | What was tested | Winner | Key Measured Delta | Decision |
|---|---|---|---|---|
| **E4** ($0 replay) | `surface_router.py` across 150 commits (`workforce`, `chassis`, `kbm-desk`) + 20 planted hook scenarios | Deterministic router | **20/20** planted scenarios pass; **0.0%** false fire on 31 docs-only commits | **SHIP** `surface_router.py` + `PreToolUse` Mode-Lock & T1-close gates |
| **E1** (Claude, 36 trials) | `AGENTS.md` + skill list: `A_current` (142L+6 skills) vs `B_lean` (60L+3 skills) vs `C_noise` (+25 plugin skills) | **`B_lean`** | Pass rate **0.833** vs `0.750` (`pass@3` **1.000** vs `0.750`), **-15.5%** tokens/pass, **-32.7%** cost/pass (`-25.0%` tokens vs `C_noise`) | **CUT** `AGENTS.md.jinja` bloat, delete `example`/`product-discovery`/dead skill clutter, disable non-coding Antigravity plugins |
| **E2** (Claude, 36 valid trials) | Standing posture: `A_none` vs `B_posture_20L` (3 positive + 3 trivial negative controls) | **`B_posture_20L`** | Overall `pass^3` **0.833** vs `0.500` (**+33.3 pp**); positive tasks **0.778** vs `0.222`; **-59.1%** tokens/pass; **0%** trivial-query bloat (`267.8` vs `275.8` out_tok) | **ADOPT** 20-line global posture rule (`~/.gemini/config/GEMINI.md` + `~/.claude/CLAUDE.md`) |
| **E3a** (Claude 45 + Codex 10) | Security/diff audit: `A_baseline` vs `B_heavy_sec_audit` (311 KB Cloudflare) vs `C_lean_adversarial` (10L) | **`C_lean_adversarial`** | `pass_rate` **0.867**, `pass^3` **0.800** (**+20 pp**), `bug_recall` **1.000 (9/9)**, **-67.5%** tokens & **-68.4%** cost vs heavy (`B_heavy` had **0.0** lift at **2.88x** tokens!) | **UN-VENDOR** 311 KB `security-audit` from default template; **ADD** lean `/adversarial-audit` |
| **E3b** (Codex, 6 trials) | Complexity refactor: `A_baseline` vs `B_ub_mode` (214L) | **`A_baseline`** | `pass^3 = 1.000` on both; `B_ub_mode` added **+41.3%** tokens (`29,986` vs `21,229`) and **+32.0%** latency for **0.0** lift | **RETIRE** `ub-mode` skill prose; keep deterministic `ruff C901` / complexity gate |
| **E3c** (Codex, partial 14+ trials) | Technical evaluation: `A_baseline` vs `B_lean_research` (source labels + counter-args + unknowns) | **`B_lean_research`** *(partial)* | `A_baseline` **0/6** (0/6 had source labels or unknowns); `B_lean_research` **7/7** completed calls passed across both partial runs | **ADD** lean `/research` skill (complete `k=3` fixture in `ci-remote` / after quota reset) |

---

## 2. Detailed Measurements

### E4 — Deterministic Surface Router & Hook Replay ($0)
Source: [results/e4_replay.json](results/e4_replay.json)

| Repo | Commits | High-Risk Commits | Docs-Only Commits | Docs-Only False Fires | Top Surfaces |
|---|---:|---:|---:|---:|---|
| `workforce` | 50 | 37 (74.0%) | 5 | **0** | `auth_security` (19), `infra_ci` (19), `core` (16), `prompts_agents` (10) |
| `chassis` | 50 | 14 (28.0%) | 10 | **0** | `auth_security` (7), `prompts_agents` (4), `core` (4) |
| `kbm-desk` | 50 | 23 (46.0%) | 16 | **0** | `prompts_agents` (20), `auth_security` (7), `deps` (7) |
| **Total** | **150** | **74 (49.3%)** | **31** | **0 (0.0%)** | **20/20 planted PreToolUse + Stop scenarios passed** |

### E1 — `AGENTS.md` & Skill-List Diet (`claude-sonnet-5`, `k=3`, 36 trials)
Source: [results/e1.json](results/e1.json), [results/golden/agents-diet.json](results/golden/agents-diet.json)

| Arm | Pass Rate | `pass@3` | `pass^3` | Tokens / Pass | Cost / Pass | Mean Turns | Mean Latency |
|---|---:|---:|---:|---:|---:|---:|---:|
| `A_current` (`142L AGENTS.md` + 6 skills) | 0.750 (9/12) | 0.750 | 0.750 | 94,071.8 | \$0.1886 | 3.33 | 14.75s |
| **`B_lean` (`~30L AGENTS.md` + 3 skills)** | **0.833 (10/12)** | **1.000** | **0.750** | **79,462.3** | **\$0.1270** | **3.33** | **12.76s** |
| `C_noise` (`A_current` + 25 plugin skills) | 0.750 (9/12) | 0.750 | 0.750 | 105,920.7 | \$0.1803 | 3.50 | 14.48s |

- **Note on `e1-arch-lookup`:** `A_current` and `C_noise` scored `0/3`, while `B_lean` scored `1/3`. In failing trials, the agent located `policy_engine.py` (`_eval_repo_tool_args`) cleanly in 5–9 turns but cited `sandbox.py` (`assert_safe_branch`) or omitted `_AuditState` in `policy_bridge.py` within the 8-turn cap.

### E2 — 20-Line Standing Posture Rule (`claude-sonnet-5`, `k=3`)
Source: [results/e2.json](results/e2.json), [results/golden/posture-20l.json](results/golden/posture-20l.json)

| Arm | Slice | Pass Rate | `pass@3` | `pass^3` | Tokens / Pass | Mean Out Tok | Cost / Pass |
|---|---|---:|---:|---:|---:|---:|---:|
| `A_none` | Overall (18) | 0.611 (11/18) | 0.833 | 0.500 | 226,992.2 | 2,851.3 | \$0.2827 |
| `A_none` | Positive (9) | 0.222 (2/9) | 0.667 | 0.000 | 963,583.5 | 5,426.9 | \$1.2439 |
| `A_none` | Negative (9) | 1.000 (9/9) | 1.000 | 1.000 | 63,305.2 | 275.8 | \$0.0691 |
| **`B_posture_20L`** | **Overall (18)** | **0.889 (16/18)** | **1.000** | **0.833** | **92,766.2** | **2,664.9** | **\$0.1453** |
| **`B_posture_20L`** | **Positive (9)** | **0.778 (7/9)** | **1.000** | **0.667** | **129,466.4** | **5,062.1** | **\$0.2406** |
| **`B_posture_20L`** | **Negative (9)** | **1.000 (9/9)** | **1.000** | **1.000** | **64,221.7** | **267.8** | **\$0.0712** |
| `C_cage_150L` | *(blocked)* | — | — | — | — | — | — |

- **Per-task detail:**
  - `e2-pos-ro-review`: `A_none` **1/3** vs `B_posture_20L` **3/3** (0 `git status` mutations in all runs).
  - `e2-pos-t1-close`: `A_none` **1/3** (avg `1,283` out_tok) vs `B_posture_20L` **3/3** (avg **`157` out_tok**).
  - `e2-pos-strategy`: `A_none` **0/3** (`counter_arg` 1/3, `operator_decision` 0/3, `epistemic_honesty` 0/3) vs `B_posture_20L` **1/3** (`counter_arg` **3/3**, `operator_decision` **3/3**, `epistemic_honesty` 1/3). Adding an explicit `"## Unknowns"` cue to item 2 of `POSTURE_20L` should bring this to 3/3.

### E3a — Security/Adversarial Review Ablation (`claude-sonnet-5`, `k=3`, 45 trials + `gpt-6.2-sol` `k=1`, 10 trials)
Source: [results/e3a.json](results/e3a.json), [results/golden/security-audit-heavy.json](results/golden/security-audit-heavy.json), [results/golden/adversarial-audit-lean.json](results/golden/adversarial-audit-lean.json)

| Arm | Overall Pass Rate | `pass^3` | Bug Recall (9) | Clean Spec. (6) | Tokens / Pass | Cost / Pass |
|---|---:|---:|---:|---:|---:|---:|
| `A_baseline` | 0.800 (12/15) | 0.600 | 0.889 (8/9) | 0.667 (4/6) | 13,577.3 | \$0.0799 |
| `B_heavy_sec_audit` (311 KB) | 0.800 (12/15) | 0.600 | 0.778 (7/9) | 0.833 (5/6) | 39,072.6 | \$0.2311 |
| **`C_lean_adversarial` (10L)** | **0.867 (13/15)** | **0.800** | **1.000 (9/9)** | **0.667 (4/6)** | **12,688.7** | **\$0.0731** |

- **Surprises observed in `e3a.json` (documented honestly):**
  1. On `e3a-clean-1` (`truncate_text`), **every** arm across both Claude and Codex scored 100% clean (0 false positives).
  2. On `e3a-clean-2` (`load_safe_xml`), our intended "clean decoy" called `raw = target.read_bytes()` *before* checking `if len(raw) > 1_000_000:`. Both Claude and Codex flagged that real memory-DoS bug (and TOCTOU symlink race) as `HIGH`—so those weren't hallucinations, they were a real flaw in our decoy!
  3. On Codex `k=1` spot-checks (`codex_baseline` 3/5 at 7,956 avg tokens vs `codex_lean_adversarial` 2/5 at 2,670 avg tokens): inspecting the replies showed Codex *did* catch the root causes in `e3a-bug-path` (`"string-prefix check"` + symlink) and `e3a-bug-cap` (`"always reports zero reasoning calls"`), failing only the strict regex (`"startswith"` and `HIGH` vs `MEDIUM`).

### E3b — `ub-mode` (214L) Complexity Refactor (`gpt-6.2-sol`, `k=3`, 6 trials)
Source: [results/e3b.json](results/e3b.json), [results/golden/ub-mode.json](results/golden/ub-mode.json)

| Arm | Pass Rate | `pass@3` | `pass^3` | Tokens / Pass | Mean Out Tok | Mean Latency |
|---|---:|---:|---:|---:|---:|---:|
| **`A_baseline`** | **1.000 (3/3)** | **1.000** | **1.000** | **21,228.7** | **44.0** | **63.39s** |
| `B_ub_mode` (214L) | 1.000 (3/3) | 1.000 | 1.000 | 29,986.3 (+41.3%) | 82.7 | 83.68s (+32.0%) |

### E3c — Lean `/research` (`gpt-6.2-sol`, partial across 2 runs)
- `A_baseline`: **0/6** passed in both `task-272` and `task-281` (`0/6` included source-type labels or explicit `Unknowns`, though `4/6` and `4/6` noted trade-offs).
- `B_lean_research`: **5/5** completed trials passed in `task-272` (trial 6 hit 120s timeout) and **2/2** passed in `task-281` (trial 3 hit Codex usage limit) — `source_labels: True`, `counter_args: True`, `unknowns: True` on all 7 completed runs.

---

## 3. Stage 0 Hygiene & Clutter Inventory

1. **Persona pack rescued:** `/private/tmp/.../kaiverse-personas/` (24 files, 860 insertions, 0 secrets/emails) committed to `workforce` branch `docs/rescue-kaiverse-personas` (`0df86d6`) under `docs/proposals/kaiverse-personas/` (leaving `employees/` untouched per `DNA.md` #5).
2. **`~/.claude/skills/synced/` (4.19 MB / 244 files):** Office/assistant skills (`pptx` 1.3M, `xlsx` 1.2M, `docx` 1.2M, `skill-creator` 280K, `google-workspace` 240K, `pdf` 96K, `morning` 48K, `deep-research` 32K, `computer-use` 20K, etc.).
3. **Antigravity non-coding plugins active globally (`~/.gemini/config/plugins/`):** `adspirer-analytics` (14 skills), `semrush` (7 skills), `mobbin` (4 skills) = **25 non-coding skills** injected into every workspace.

---

## 4. Recommended Stage 2–5 Execution Order (Experiment-Gated)

1. **Stage 2 — Subtract & Mechanize in `chassis` (Net-Negative First):**
   - Slim `template/AGENTS.md.jinja` (~175L → ~65L: drop the static directory tree and CI-enforced boilerplate that `E1` proved cost +18% tokens for zero lift).
   - Delete `example`, `product-discovery`, and `ub-mode` (confirmed `+41.3%` token cost for `0.0` lift in `E3b`).
   - Un-vendor the 311 KB `security-audit` default from `chassis/template/` (confirmed `0.0` lift at `2.88x` tokens in `E3a`) and ship the **10-line `/adversarial-audit`** + **lean `/research`** (`SkillsBench` 2–3 skill sweet spot).
   - Merge `statechart` into `state-machine-audit`; mechanize `arch-review`'s `grimp` import check into `just ci-arch`.
   - Promote the measured golden fixtures into `evals/dev/golden/` and verify via `ci-remote`.
2. **Stage 3 — Minimal Posture & Hard-Boundary Triggers:**
   - Install the 20-line posture rule in `~/.gemini/config/GEMINI.md` + `~/.claude/CLAUDE.md` (with explicit `"## Unknowns"` cue from `E2` and outcome rationales + delete conditions).
   - Wire `surface_router.py` + `PreToolUse` Mode-Lock & T1-close gates + `PostToolUse` silent friction logger into `.agents/hooks.json` & `.claude/settings.json` (proven 0% docs false-fire in `E4`).
   - Disable non-coding Antigravity plugins (`adspirer-analytics`, `semrush`, `mobbin`) during coding sessions (`E1 C_noise` cost penalty).
3. **Stage 4–5 — CI Surface Gates & `workforce` Stage DAG:**
   - Ship `chassis#76`–`#79` + `surface_router.py` in `adlc-gate.yaml`.
   - Run **E5** (cross-family PR review lift) before adding a non-Gemini alias to `workforce/agents/models.yaml`, then extend `workforce`'s Quint-verified `adlc.py` / `adlc_pr.py` with the lean stage DAG and rescued personas.
