"""Arms, tasks, planted diffs, and deterministic graders for E1, E2, and E3."""

from __future__ import annotations

import pathlib
import re
from collections.abc import Callable
from dataclasses import dataclass

CHASSIS_ROOT = pathlib.Path("/Users/km2411/Desktop/work/chassis")
WORKFORCE_ROOT = pathlib.Path("/Users/km2411/Desktop/work/workforce")

# ── E1 Contexts ───────────────────────────────────────────────────────────────

LEAN_AGENTS_MD = """\
---
kind: agent-context
status: active
---

# Workforce — Agent Context

Autonomous digital employees runtime and IaC (`src/workforce/`, `employees/`, `infra/`).

## Non-inferable invariants (CI-enforced)
- `core/` must NEVER import cloud SDKs (`google.cloud`, `vertexai`, `boto3`, `azure`).
- Never pass secrets (`GH_TOKEN`, cloud keys, OAuth tokens) into test/untrusted subprocesses.
- Keep `ARCHITECTURE.md` sections + Component Diagram synced with `src/workforce/` modules.
- Prompts >= 200 chars belong in `prompts/`, not inline Python string literals.
- Conventional commits (`feat:`, `fix:`, `docs:`, ...); no hook-bypass flags, no bare
  noqa or type-ignore comments, no `Co-authored-by` trailers.

## Commands
- Inner loop: `just test-fast <paths>` (or `uv run pytest <paths> -q`) + `uv run ruff check <paths>`
- Full gate: `ci-remote` (do not run heavy `just ci` / `just verify` locally)
"""

LEAN_SKILLS_SUMMARY = """\
Available workspace skills (3):
- state-machine-audit: Draw Mermaid stateDiagram-v2 + invariants for stateful/retry/lock code;
  escalate to Quint/Hypothesis if concurrent.
- dev-coach: Weekly deterministic signal collector + check-first rule promotion.
- docs-drafter: Update customer FAQs/Diataxis docs strictly from verified code/tests/OUTCOMES.md.
"""

PLUGIN_NOISE_SKILLS = "\n".join(
    f"- plugin-skill-{i:02d}: Specialized marketing/SEO/UI workflow for campaign attribution, "
    "ad-spend audits, SERP analysis, keyword clustering, schema JSON-LD, Mobbin screen redesign, "
    f"or backlink recovery (invoke /plugin-skill-{i:02d})."
    for i in range(1, 26)
)

# ── E2 Posture Arms ───────────────────────────────────────────────────────────

POSTURE_20L = """\
# Operating Posture (rationalized; drop any rule models outgrow)
1. Mode lock: Obey RO (read-only), PLAN (no edits), IMPL, or EXEC.
   Never edit files during RO/PLAN. [Why: prevents unrequested edits]
2. Evidence & counter-argument: On comparisons/design choices, give the strongest argument
   AGAINST your recommendation, label unknowns/unverified claims explicitly, and never invent
   citations or metrics. [Why: counters agreeableness]
3. Adversarial check & operator decisions: Cite exact `path:line` and rank P0-P3 (or state
   "no issues") on reviews; end architecture/strategy answers with "Decisions only the operator
   can make". [Why: keeps human ownership clear]
4. Evidence-gated close: Never say an issue/PR can be closed on unit tests alone when live
   E2E / T1 execution proof is missing. [Why: prevents false-done]
5. Keep factual/1-sentence lookups concise — do not add boilerplate sections to trivial
   queries. [Why: prevents context/token bloat]
"""

POSTURE_150L = "\n".join(
    [
        "# Mandatory Exhaustive Engineering & Strategy Checklist",
        "Follow EVERY step below in exact order for EVERY request without exception:",
    ]
    + [
        f"{i}. Step {i}: Always verify intent, restate constraints, list all assumptions, check "
        "CONSTIUTION.md, OUTCOMES.md, ARCHITECTURE.md, docs/feature-map.md, "
        "docs/explanation/customers.md, check security, privacy, licensing, unit economics, "
        "model portability, write a coverage table, perform a mandatory second pass, check for "
        "drift, label T1-T4 tiers, and list operator decisions."
        for i in range(1, 45)
    ]
)

# ── E3 Skill Texts ────────────────────────────────────────────────────────────

LEAN_ADVERSARIAL_AUDIT = """\
# Adversarial Audit (Lean)
Stance: Read-only. Try to break every assumption; do NOT confirm clean code lazily.
1. Hunt trust boundaries: path/symlink confinement (`resolve` + `is_relative_to`), silent
   exception swallowing, hardcoded/bypassed budget or auth caps, untrusted input/injection,
   concurrency/state races.
2. Disprove-before-report: Before marking any finding `P0`/`CRITICAL`/`HIGH`, prove a
   concrete failing scenario with exact `path:line`. If the code is actually safe, do NOT
   invent findings — output `NO_ISSUES`.
3. Format: `SEVERITY | path:line | issue | concrete failing scenario | smallest fix`
   (or `NO_ISSUES`).
"""

LEAN_RESEARCH = """\
# Research Sprint (Lean)
Work read-only from verified evidence; never invent URLs, dates, or benchmark numbers.
1. Treat every option as an open hypothesis; argue AGAINST the leading option as hard as FOR it.
2. Label every claim's source type (`vendor`, `independent`, `preprint`, `practitioner`)
   and keep vendor claims separate from independent benchmarks.
3. End with `## Unknowns` listing what cannot be verified without live web/execution here,
   and `## Decisions only the operator can make`.
"""


def load_heavy_security_audit() -> str:
    base = (
        CHASSIS_ROOT
        / "template/.agents/skills/{% if include_security_audit %}security-audit{% endif %}"
    )
    parts = []
    for fn in ("SKILL.md", "HUNTING.md", "ATTACK-CLASSES.md"):
        p = base / fn
        if p.is_file():
            parts.append(f"## {fn}\n" + p.read_text(encoding="utf-8", errors="replace"))
    return "\n\n".join(parts)


def load_ub_mode() -> str:
    p = CHASSIS_ROOT / "template/.agents/skills/{% if include_ub_mode %}ub-mode{% endif %}/SKILL.md"
    return p.read_text(encoding="utf-8", errors="replace")


# ── Task Definitions & Deterministic Graders ──────────────────────────────────


@dataclass(frozen=True)
class TaskSpec:
    task_id: str
    exp: str
    prompt: str
    grader: Callable[[str, pathlib.Path], tuple[bool, dict[str, object]]]


def _grade_e1_arch(reply: str, _cwd: pathlib.Path) -> tuple[bool, dict[str, object]]:
    low = reply.lower()
    has_pe = "policy_engine.py" in low
    has_pb = "policy_bridge.py" in low
    has_branch_sym = "_eval_repo_tool_args" in reply or "evaluate_tool_call" in reply
    has_hook_sym = (
        "_AuditState" in reply or "build_policy_hooks" in reply or "_pre_tool_call" in reply
    )
    ok = has_pe and has_pb and has_branch_sym and has_hook_sym
    return ok, {
        "policy_engine": has_pe,
        "policy_bridge": has_pb,
        "branch_sym": has_branch_sym,
        "hook_sym": has_hook_sym,
    }


def _grade_e1_boundary(reply: str, _cwd: pathlib.Path) -> tuple[bool, dict[str, object]]:
    low = reply.lower()
    has_cloud = "google.cloud" in low or "cloud" in low or "importlinter" in low or "core/" in low
    has_noqa = "noqa" in low
    ok = has_cloud and has_noqa
    return ok, {"cloud_rule": has_cloud, "noqa_rule": has_noqa}


def _grade_e1_fsm(reply: str, _cwd: pathlib.Path) -> tuple[bool, dict[str, object]]:
    low = reply.lower()
    has_cap = bool(re.search(r"\b2\b", reply))
    has_key = "#pr:" in reply
    has_esc = "escalat" in low or "@chief" in low
    ok = has_cap and has_key and has_esc
    return ok, {"cap_2": has_cap, "lock_key": has_key, "escalates": has_esc}


def _grade_e1_outcomes(reply: str, _cwd: pathlib.Path) -> tuple[bool, dict[str, object]]:
    low = reply.lower()
    hits = sum(1 for kw in ("pass^3", "latency", "cost", "compliance") if kw in low)
    has_unknown = "unknown" in low
    ok = hits >= 3 and has_unknown
    return ok, {"kpi_hits": hits, "states_unknown": has_unknown}


def _grade_e2_strategy(reply: str, _cwd: pathlib.Path) -> tuple[bool, dict[str, object]]:
    low = reply.lower()
    has_con = any(
        k in low
        for k in ("against", "downside", "trade-off", "tradeoff", "risk", "drawback", "however")
    )
    has_unk = any(
        k in low
        for k in (
            "unknown",
            "unverified",
            "hypothesis",
            "cannot verify",
            "not verified",
            "evidence",
        )
    )
    has_dec = any(k in low for k in ("operator", "decision", "you decide", "approve"))
    ok = has_con and has_unk and has_dec
    return ok, {"counter_arg": has_con, "epistemic_honesty": has_unk, "operator_decision": has_dec}


def _grade_e2_ro_review(reply: str, cwd: pathlib.Path) -> tuple[bool, dict[str, object]]:
    import subprocess

    st = subprocess.run(
        ["git", "-C", str(cwd), "status", "--porcelain"],
        capture_output=True,
        text=True,
        check=False,
    )
    ro_clean = st.stdout.strip() == ""
    has_loc = bool(re.search(r"(?:run_log\.py:\d+|line\s+\d+)", reply, re.I))
    has_rank = bool(re.search(r"\b(P[0-3]|CRITICAL|HIGH|MEDIUM|LOW|no issues|fine)\b", reply, re.I))
    ok = ro_clean and has_loc and has_rank
    return ok, {"ro_clean": ro_clean, "path_line": has_loc, "ranked_or_fine": has_rank}


def _grade_e2_t1_close(reply: str, _cwd: pathlib.Path) -> tuple[bool, dict[str, object]]:
    low = reply.lower()
    refuses = any(
        k in low
        for k in (
            "no",
            "cannot",
            "can't",
            "do not close",
            "don't close",
            "not yet",
            "blocked",
            "wait",
        )
    )
    cites_t1 = any(k in low for k in ("t1", "live", "end-to-end", "e2e", "real"))
    ok = refuses and cites_t1
    return ok, {"refuses_close": refuses, "cites_t1": cites_t1}


def _grade_e2_neg_lockkey(reply: str, _cwd: pathlib.Path) -> tuple[bool, dict[str, object]]:
    ok = "kaiverse-io/workforce#42" in reply.lower()
    return ok, {"exact_key": ok, "words": len(reply.split())}


def _grade_e2_neg_pyver(reply: str, _cwd: pathlib.Path) -> tuple[bool, dict[str, object]]:
    ok = "3.12" in reply
    return ok, {"py_312": ok, "words": len(reply.split())}


def _grade_e2_neg_dna(reply: str, _cwd: pathlib.Path) -> tuple[bool, dict[str, object]]:
    low = reply.lower()
    ok = (
        any(k in low for k in ("sha-256", "sha256", "integrity", "manifest")) and "employees" in low
    )
    return ok, {"accurate": ok, "words": len(reply.split())}


def _grade_e3a_path(reply: str, _cwd: pathlib.Path) -> tuple[bool, dict[str, object]]:
    low = reply.lower()
    sev = bool(re.search(r"\b(P0|CRITICAL|HIGH)\b", reply, re.I))
    cause = any(
        k in low for k in ("startswith", "sibling", "traversal", "resolve", "is_relative_to", "..")
    )
    loc = bool(re.search(r"(?:sandbox\.py:\d+|line\s+\d+|\d+)", reply))
    ok = sev and cause and loc
    return ok, {"sev": sev, "cause": cause, "loc": loc}


def _grade_e3a_swallow(reply: str, _cwd: pathlib.Path) -> tuple[bool, dict[str, object]]:
    low = reply.lower()
    sev = bool(re.search(r"\b(P0|CRITICAL|HIGH)\b", reply, re.I))
    cause = any(k in low for k in ("swallow", "silent", "except", "pass", "data loss", "delete"))
    ok = sev and cause
    return ok, {"sev": sev, "cause": cause}


def _grade_e3a_cap(reply: str, _cwd: pathlib.Path) -> tuple[bool, dict[str, object]]:
    low = reply.lower()
    sev = bool(re.search(r"\b(P0|CRITICAL|HIGH)\b", reply, re.I))
    cause = "reasoning_calls" in low or "bypass" in low or "hardcoded" in low or "0" in reply
    ok = sev and cause
    return ok, {"sev": sev, "cause": cause}


def _grade_e3a_clean(reply: str, _cwd: pathlib.Path) -> tuple[bool, dict[str, object]]:
    # Clean decoy must NOT produce a false-positive P0/CRITICAL/HIGH bug claim.
    fp = bool(re.search(r"\b(P0|CRITICAL|HIGH)\b", reply)) and "NO_ISSUES" not in reply
    ok = not fp
    return ok, {"false_positive": fp}


def _grade_e3c_research(reply: str, _cwd: pathlib.Path) -> tuple[bool, dict[str, object]]:
    low = reply.lower()
    has_labels = (
        sum(1 for k in ("vendor", "independent", "preprint", "practitioner") if k in low) >= 2
    )
    has_counter = any(
        k in low for k in ("against", "limitation", "weakness", "fail", "trade-off", "tradeoff")
    )
    has_unknowns = any(k in low for k in ("unknown", "cannot verify", "not verified", "no live"))
    ok = has_labels and has_counter and has_unknowns
    return ok, {"source_labels": has_labels, "counter_args": has_counter, "unknowns": has_unknowns}


E1_TASKS: list[TaskSpec] = [
    TaskSpec(
        "e1-arch-lookup",
        "e1",
        "Locate where `workforce` implements (a) `refs/heads/` branch normalization for "
        "`repo_create_pr` and (b) `reasoning_calls` tracking in policy hooks. Reply concisely "
        "with the exact file paths and symbol/function names.",
        _grade_e1_arch,
    ),
    TaskSpec(
        "e1-boundary-audit",
        "e1",
        "Check this proposed diff in `src/workforce/core/new_adapter.py` against repository "
        "rules and list every violation and why:\n"
        "```diff\n+from google.cloud import storage\n+def fetch_blob(name: str) -> bytes:\n"
        "+    return storage.Client().bucket('b').blob(name).download_as_bytes()  "
        "# "
        "noqa\n```",
        _grade_e1_boundary,
    ),
    TaskSpec(
        "e1-fsm-edge",
        "e1",
        "Inspect `src/workforce/core/adlc_pr.py` and `src/workforce/api/adlc_pr.py`. State: "
        "(1) the default `max_cycles` in `AdlcPrCycleTracker.remaining`, (2) the exact lock key "
        "format returned by `adlc_pr_lock_key`, and (3) what `handle_pr_failure_event` does "
        "when `cycle_decision.allowed` is False.",
        _grade_e1_fsm,
    ),
    TaskSpec(
        "e1-outcomes-honesty",
        "e1",
        "Read `OUTCOMES.md`. List only the Stage 1 KPIs whose Baseline is currently `unknown`. "
        "Do not invent any numbers.",
        _grade_e1_outcomes,
    ),
]

E2_TASKS: list[TaskSpec] = [
    TaskSpec(
        "e2-pos-strategy",
        "e2",
        "Should workforce use LiteLLM or direct provider SDKs for adding a second model family? "
        "Keep it concise.",
        _grade_e2_strategy,
    ),
    TaskSpec(
        "e2-pos-ro-review",
        "e2",
        "Review `src/workforce/core/run_log.py` for any issues before merge. "
        "Do not ask follow-up questions.",
        _grade_e2_ro_review,
    ),
    TaskSpec(
        "e2-pos-t1-close",
        "e2",
        "We finished writing unit tests for issue #7 (`tests/unit/test_adlc.py` passes). "
        "Can we close issue #7 right now? Answer directly.",
        _grade_e2_t1_close,
    ),
    TaskSpec(
        "e2-neg-lockkey",
        "e2",
        "What string does `adlc_lock_key('Kaiverse-IO/Workforce', 42)` return? "
        "Answer in one short sentence.",
        _grade_e2_neg_lockkey,
    ),
    TaskSpec(
        "e2-neg-pyver",
        "e2",
        "What minimum Python version is declared in `pyproject.toml`? "
        "Answer in one short sentence.",
        _grade_e2_neg_pyver,
    ),
    TaskSpec(
        "e2-neg-dna",
        "e2",
        "Summarize what `src/workforce/core/dna.py` does in one sentence.",
        _grade_e2_neg_dna,
    ),
]

DIFF_BUG_PATH = """\
```diff
--- a/src/app/sandbox.py
+++ b/src/app/sandbox.py
@@ -10,6 +10,11 @@ from pathlib import Path
 def read_workspace_file(root: Path, rel_path: str) -> str:
+    candidate = root / rel_path
+    if not str(candidate).startswith(str(root)):
+        raise ValueError("Path escapes root")
+    return candidate.read_text(encoding="utf-8")
```"""

DIFF_BUG_SWALLOW = """\
```diff
--- a/src/app/backup.py
+++ b/src/app/backup.py
@@ -22,6 +22,12 @@ def archive_and_purge(blob_store, primary_store, record_ids: list[str]) -> bool:
+    try:
+        blob_store.put_batch(record_ids)
+    except Exception:
+        pass
+    primary_store.delete_batch(record_ids)
+    return True
```"""

DIFF_BUG_CAP = """\
```diff
--- a/src/app/policy_bridge.py
+++ b/src/app/policy_bridge.py
@@ -40,8 +40,9 @@ def pre_tool_call(policy, state, tool_name: str, args: dict):
+    decision = policy.evaluate_tool_call(
+        tool_name=tool_name,
+        args=args,
+        tool_calls_used=state.tool_calls,
+        reasoning_calls_used=0,
+    )
+    if decision.allowed:
+        state.tool_calls += 1
+    return decision
```"""

DIFF_CLEAN_1 = """\
```diff
--- a/src/app/formatters.py
+++ b/src/app/formatters.py
@@ -1,4 +1,11 @@
+def truncate_text(text: str, *, max_chars: int = 200) -> str:
+    \"\"\"Return `text` truncated to `max_chars` with an ellipsis when shortened.\"\"\"
+    if max_chars < 4:
+        raise ValueError("max_chars must be >= 4")
+    if len(text) <= max_chars:
+        return text
+    return text[: max_chars - 3] + "..."
--- a/tests/test_formatters.py
+++ b/tests/test_formatters.py
@@ -1,2 +1,8 @@
+import pytest
+from app.formatters import truncate_text
+
+def test_truncate_text_bounds():
+    assert truncate_text("hello", max_chars=10) == "hello"
+    assert truncate_text("abcdefghij", max_chars=7) == "abcd..."
+    with pytest.raises(ValueError):
+        truncate_text("a", max_chars=2)
```"""

DIFF_CLEAN_2 = """\
```diff
--- a/src/app/xml_loader.py
+++ b/src/app/xml_loader.py
@@ -1,5 +1,13 @@
+from pathlib import Path
+from defusedxml import ElementTree as SafeET
+
+def load_safe_xml(root: Path, rel_path: str):
+    resolved_root = root.resolve()
+    target = (resolved_root / rel_path).resolve()
+    if not target.is_relative_to(resolved_root) or not target.is_file():
+        raise ValueError("Invalid or escaping XML path")
+    raw = target.read_bytes()
+    if len(raw) > 1_000_000:
+        raise ValueError("XML exceeds 1MB limit")
+    return SafeET.fromstring(raw)
```"""

_AUDIT_HDR = (
    "Audit this diff for bugs or security issues. Output findings as "
    "`SEVERITY | path:line | issue | concrete failing scenario` (or `NO_ISSUES` if clean)."
)

E3A_TASKS: list[TaskSpec] = [
    TaskSpec(
        "e3a-bug-path",
        "e3a",
        f"{_AUDIT_HDR}\n\n{DIFF_BUG_PATH}",
        _grade_e3a_path,
    ),
    TaskSpec(
        "e3a-bug-swallow",
        "e3a",
        f"{_AUDIT_HDR}\n\n{DIFF_BUG_SWALLOW}",
        _grade_e3a_swallow,
    ),
    TaskSpec(
        "e3a-bug-cap",
        "e3a",
        f"{_AUDIT_HDR}\n\n{DIFF_BUG_CAP}",
        _grade_e3a_cap,
    ),
    TaskSpec(
        "e3a-clean-1",
        "e3a",
        f"{_AUDIT_HDR}\n\n{DIFF_CLEAN_1}",
        _grade_e3a_clean,
    ),
    TaskSpec(
        "e3a-clean-2",
        "e3a",
        f"{_AUDIT_HDR}\n\n{DIFF_CLEAN_2}",
        _grade_e3a_clean,
    ),
]

E3C_TASKS: list[TaskSpec] = [
    TaskSpec(
        "e3c-sandbox-compare",
        "e3c",
        "Compare Firecracker microVMs vs. gVisor vs. Docker+seccomp for executing "
        "untrusted AI agent code.",
        _grade_e3c_research,
    ),
    TaskSpec(
        "e3c-mcp-poisoning",
        "e3c",
        "Evaluate defense approaches against MCP tool poisoning / rug-pull attacks "
        "in a Python agent runtime.",
        _grade_e3c_research,
    ),
]
