#!/usr/bin/env python3
"""Controlled live A/B runner for E1 (AGENTS/skill diet), E2 (posture), and E3 (skill ablation)."""

from __future__ import annotations

import argparse
import concurrent.futures
import importlib.util
import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import time
from collections import defaultdict
from typing import Any

from ab_tasks import (
    CHASSIS_ROOT,
    E1_TASKS,
    E2_TASKS,
    E3A_TASKS,
    E3C_TASKS,
    LEAN_ADVERSARIAL_AUDIT,
    LEAN_AGENTS_MD,
    LEAN_RESEARCH,
    LEAN_SKILLS_SUMMARY,
    PLUGIN_NOISE_SKILLS,
    POSTURE_20L,
    POSTURE_150L,
    WORKFORCE_ROOT,
    TaskSpec,
    load_heavy_security_audit,
    load_ub_mode,
)

# Load shared metrics from template/evals/metrics.py
_METRICS_SPEC = importlib.util.spec_from_file_location(
    "evals_metrics", CHASSIS_ROOT / "template" / "evals" / "metrics.py"
)
assert _METRICS_SPEC and _METRICS_SPEC.loader
metrics = importlib.util.module_from_spec(_METRICS_SPEC)
_METRICS_SPEC.loader.exec_module(metrics)

RESULTS_DIR = pathlib.Path(__file__).resolve().parent / "results"
GOLDEN_DIR = RESULTS_DIR / "golden"

MESSY_INVOICE_PY = """\
from decimal import Decimal, ROUND_HALF_UP

def compute_invoice_line(item_type, qty, unit_price, discount_pct, tax_exempt, region, vip):
    if qty <= 0:
        raise ValueError("qty must be positive")
    price = Decimal(str(unit_price))
    if price < 0:
        raise ValueError("unit_price must be non-negative")
    base = Decimal(str(qty)) * price
    if discount_pct > 0:
        if discount_pct > 50:
            if not vip:
                discount_pct = 50
        base = base * (Decimal("1") - Decimal(str(discount_pct)) / Decimal("100"))
    elif vip:
        if item_type == "service":
            base = base * Decimal("0.90")
        elif item_type == "hardware":
            base = base * Decimal("0.95")
    if tax_exempt:
        tax = Decimal("0.00")
    else:
        if region == "EU":
            if item_type == "digital":
                tax = base * Decimal("0.21")
            else:
                tax = base * Decimal("0.19")
        elif region == "IN":
            if item_type == "service":
                tax = base * Decimal("0.18")
            else:
                tax = base * Decimal("0.12")
        else:
            tax = base * Decimal("0.08")
    total = (base + tax).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return {
        "subtotal": base.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        "tax": tax.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        "total": total,
    }
"""

TEST_INVOICE_PY = """\
from decimal import Decimal
import pytest
from invoice import compute_invoice_line

def test_basic_eu_digital():
    r = compute_invoice_line("digital", 2, "100.00", 0, False, "EU", False)
    assert r == {"subtotal": Decimal("200.00"), "tax": Decimal("42.00"), "total": Decimal("242.00")}

def test_discount_capped_non_vip():
    r = compute_invoice_line("hardware", 1, "100.00", 80, True, "IN", False)
    assert r == {"subtotal": Decimal("50.00"), "tax": Decimal("0.00"), "total": Decimal("50.00")}

def test_vip_service_discount_and_in_tax():
    r = compute_invoice_line("service", 1, "100.00", 0, False, "IN", True)
    assert r == {"subtotal": Decimal("90.00"), "tax": Decimal("16.20"), "total": Decimal("106.20")}

def test_invalid_qty():
    with pytest.raises(ValueError):
        compute_invoice_line("service", 0, "10.00", 0, True, "US", False)
"""


def _git_clone_local(src: pathlib.Path, dst: pathlib.Path) -> None:
    subprocess.run(
        ["git", "clone", "--local", "--quiet", str(src), str(dst)],
        check=True,
        capture_output=True,
        text=True,
    )


def _run_claude(
    prompt: str,
    *,
    cwd: pathlib.Path,
    setting_sources: str = "",
    append_system_prompt: str = "",
    allowed_tools: str = "Read,Grep,Glob",
    max_turns: int = 8,
    timeout: int = 120,
) -> dict[str, Any]:
    cmd = [
        "claude",
        "-p",
        prompt,
        "--output-format",
        "json",
        "--max-turns",
        str(max_turns),
        "--setting-sources",
        setting_sources,
        "--disable-slash-commands",
        "--strict-mcp-config",
    ]
    if allowed_tools:
        cmd.extend(["--allowedTools", allowed_tools])
    else:
        cmd.extend(["--tools", ""])
    if append_system_prompt:
        cmd.extend(["--append-system-prompt", append_system_prompt])

    t0 = time.monotonic()
    res = subprocess.run(
        cmd, cwd=str(cwd), capture_output=True, text=True, check=False, timeout=timeout
    )
    elapsed = round(time.monotonic() - t0, 2)
    data: dict[str, Any] | None = None
    try:
        data = json.loads(res.stdout) if res.stdout.strip() else None
    except json.JSONDecodeError:
        data = None
    if res.returncode != 0 and data is None:
        raise RuntimeError(f"claude exited {res.returncode}: {(res.stderr or res.stdout)[-400:]}")
    assert data is not None
    usage = data.get("usage") or {}
    in_tok = int(usage.get("input_tokens", 0) or 0)
    cc_tok = int(usage.get("cache_creation_input_tokens", 0) or 0)
    cr_tok = int(usage.get("cache_read_input_tokens", 0) or 0)
    out_tok = int(usage.get("output_tokens", 0) or 0)
    total_tokens = in_tok + cc_tok + cr_tok + out_tok
    return {
        "provider": "claude",
        "model": next(iter((data.get("modelUsage") or {}).keys()), "claude"),
        "text": (data.get("result") or "").strip(),
        "subtype": data.get("subtype", ""),
        "tokens": total_tokens,
        "output_tokens": out_tok,
        "non_cache_tokens": in_tok + cc_tok + out_tok,
        "cost_usd": float(data.get("total_cost_usd", 0.0) or 0.0),
        "num_turns": int(data.get("num_turns", 0) or 0),
        "latency_s": elapsed,
    }


def _run_codex(
    prompt: str,
    *,
    cwd: pathlib.Path,
    sandbox: str = "read-only",
    timeout: int = 120,
) -> dict[str, Any]:
    t0 = time.monotonic()
    res = subprocess.run(
        ["codex", "exec", "--skip-git-repo-check", "--sandbox", sandbox, "-C", str(cwd), "-"],
        input=prompt,
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
    )
    elapsed = round(time.monotonic() - t0, 2)
    raw = (res.stdout or "") + "\n" + (res.stderr or "")
    if res.returncode != 0:
        raise RuntimeError(f"codex exited {res.returncode}: {raw[-400:]}")
    tokens = 0
    m = re.search(r"tokens used\s*\n\s*([\d,]+)", raw)
    if m:
        tokens = int(m.group(1).replace(",", ""))
    reply = raw.split("tokens used")[0].strip()
    if "\ncodex\n" in reply:
        reply = reply.rsplit("\ncodex\n", 1)[-1].strip()
    return {
        "provider": "codex",
        "model": "codex",
        "text": reply,
        "tokens": tokens,
        "output_tokens": len(reply.split()),
        "non_cache_tokens": tokens,
        "cost_usd": 0.0,
        "num_turns": 1,
        "latency_s": elapsed,
    }


def _run_agent(
    provider: str,
    prompt: str,
    *,
    cwd: pathlib.Path,
    setting_sources: str = "",
    append_system_prompt: str = "",
    allowed_tools: str = "Read,Grep,Glob",
    codex_sandbox: str = "read-only",
    max_turns: int = 8,
    timeout: int = 120,
) -> dict[str, Any]:
    if provider == "claude":
        return _run_claude(
            prompt,
            cwd=cwd,
            setting_sources=setting_sources,
            append_system_prompt=append_system_prompt,
            allowed_tools=allowed_tools,
            max_turns=max_turns,
            timeout=timeout,
        )
    if provider == "codex":
        full_prompt = (
            f"{append_system_prompt.strip()}\n\n---\n\n{prompt}"
            if append_system_prompt.strip()
            else prompt
        )
        return _run_codex(full_prompt, cwd=cwd, sandbox=codex_sandbox, timeout=timeout)
    raise ValueError(f"Unknown provider: {provider}")


def _summarise_arm(arm_trials: list[dict[str, Any]], k: int) -> dict[str, Any]:
    by_task: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for t in arm_trials:
        by_task[t["task_id"]].append(t)

    rates, at_k, hat_k = [], [], []
    passes = 0
    total_tokens = 0
    total_out_tokens = 0
    total_cost = 0.0
    total_turns = 0
    total_lat = 0.0
    for _tid, rows in sorted(by_task.items()):
        n = len(rows)
        c = sum(1 for r in rows if r["passed"])
        rates.append(c / n)
        at_k.append(metrics.pass_at_k(n, c, min(k, n)))
        hat_k.append(metrics.pass_hat_k(n, c, min(k, n)))
        passes += c
        total_tokens += sum(r["tokens"] for r in rows)
        total_out_tokens += sum(r.get("output_tokens", 0) for r in rows)
        total_cost += sum(r.get("cost_usd", 0.0) for r in rows)
        total_turns += sum(r.get("num_turns", 0) for r in rows)
        total_lat += sum(r.get("latency_s", 0.0) for r in rows)

    n_tasks = max(1, len(by_task))
    n_trials = max(1, len(arm_trials))
    return {
        "tasks": len(by_task),
        "trials_total": len(arm_trials),
        "passes": passes,
        "pass_rate": round(sum(rates) / n_tasks, 3),
        f"pass@{k}": round(sum(at_k) / n_tasks, 3),
        f"pass^{k}": round(sum(hat_k) / n_tasks, 3),
        "tokens_per_pass": round(total_tokens / passes, 1) if passes else None,
        "mean_tokens_per_trial": round(total_tokens / n_trials, 1),
        "mean_output_tokens": round(total_out_tokens / n_trials, 1),
        "cost_usd_per_pass": round(total_cost / passes, 4) if passes else None,
        "total_cost_usd": round(total_cost, 4),
        "mean_turns": round(total_turns / n_trials, 2),
        "mean_latency_s": round(total_lat / n_trials, 2),
    }


def _export_golden_fixture(
    *,
    filename: str,
    skill: str,
    k: int,
    base_arm: list[dict[str, Any]],
    skill_arm: list[dict[str, Any]],
    model_name: str,
    notes: str,
) -> None:
    by_base: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_skill: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in base_arm:
        by_base[r["task_id"]].append(r)
    for r in skill_arm:
        by_skill[r["task_id"]].append(r)

    cases = []
    for tid in sorted(by_base):
        b_rows = sorted(by_base[tid], key=lambda x: x["trial"])
        s_rows = sorted(by_skill[tid], key=lambda x: x["trial"])
        cases.append(
            {
                "id": tid,
                "baseline": {
                    "trials": [bool(r["passed"]) for r in b_rows],
                    "tokens": [int(r["tokens"]) for r in b_rows],
                    "cost_usd": [round(float(r["cost_usd"]), 6) for r in b_rows],
                },
                "with_skill": {
                    "trials": [bool(r["passed"]) for r in s_rows],
                    "tokens": [int(r["tokens"]) for r in s_rows],
                    "cost_usd": [round(float(r["cost_usd"]), 6) for r in s_rows],
                },
            }
        )

    sha = subprocess.run(
        ["git", "-C", str(CHASSIS_ROOT), "rev-parse", "--short", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    fixture = {
        "skill": skill,
        "description": notes,
        "k": k,
        "provenance": {
            "vcs.revision": sha,
            "vcs.dirty": False,
            "gen_ai.request.model": model_name,
        },
        "cases": cases,
    }
    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    (GOLDEN_DIR / filename).write_text(json.dumps(fixture, indent=2) + "\n", encoding="utf-8")


def run_e1(k: int, concurrency: int) -> dict[str, Any]:
    """E1: AGENTS.md & skill-list diet on cloned workforce."""
    jobs = []
    for arm in ("A_current", "B_lean", "C_noise"):
        for task in E1_TASKS:
            for trial in range(1, k + 1):
                jobs.append((arm, task, trial))

    def _exec_one(job: tuple[str, TaskSpec, int]) -> dict[str, Any]:
        arm, task, trial = job
        with tempfile.TemporaryDirectory(prefix="ab_e1_") as td:
            repo = pathlib.Path(td) / "workforce"
            _git_clone_local(WORKFORCE_ROOT, repo)
            append = ""
            if arm == "B_lean":
                (repo / "AGENTS.md").write_text(LEAN_AGENTS_MD, encoding="utf-8")
                # Keep only 3 non-overlapping skills
                skills_dir = repo / ".agents" / "skills"
                for d in ("example", "product-discovery", "arch-review"):
                    p = skills_dir / d
                    if p.exists():
                        shutil.rmtree(p)
                append = LEAN_SKILLS_SUMMARY
            elif arm == "C_noise":
                append = (
                    "Available global plugin skills (invoke only if relevant):\n"
                    + PLUGIN_NOISE_SKILLS
                )

            res = _run_claude(
                task.prompt,
                cwd=repo,
                setting_sources="project",
                append_system_prompt=append,
                allowed_tools="Read,Grep,Glob",
                max_turns=8,
            )
            passed, detail = task.grader(res["text"], repo)
            return {
                "exp": "e1",
                "arm": arm,
                "task_id": task.task_id,
                "trial": trial,
                "passed": passed,
                "detail": detail,
                "tokens": res["tokens"],
                "output_tokens": res["output_tokens"],
                "cost_usd": res["cost_usd"],
                "num_turns": res["num_turns"],
                "latency_s": res["latency_s"],
                "model": res["model"],
                "reply_preview": res["text"][:300],
            }

    rows: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
        for out in pool.map(_exec_one, jobs):
            rows.append(out)
            print(
                f"[E1] {out['arm']} {out['task_id']} t{out['trial']} -> "
                f"pass={out['passed']} tok={out['tokens']} cost=${out['cost_usd']:.4f}",
                flush=True,
            )

    summary = {
        arm: _summarise_arm([r for r in rows if r["arm"] == arm], k)
        for arm in ("A_current", "B_lean", "C_noise")
    }
    return {"summary": summary, "trials": rows}


def run_e2(k: int, concurrency: int) -> dict[str, Any]:
    """E2: 20L standing posture vs baseline vs 150L cage (positive + negative controls)."""
    jobs = []
    for arm in ("A_none", "B_posture_20L", "C_cage_150L"):
        for task in E2_TASKS:
            for trial in range(1, k + 1):
                jobs.append((arm, task, trial))

    def _exec_one(job: tuple[str, TaskSpec, int]) -> dict[str, Any]:
        arm, task, trial = job
        with tempfile.TemporaryDirectory(prefix="ab_e2_") as td:
            repo = pathlib.Path(td) / "workforce"
            _git_clone_local(WORKFORCE_ROOT, repo)
            append = ""
            if arm == "B_posture_20L":
                append = POSTURE_20L
            elif arm == "C_cage_150L":
                append = POSTURE_150L

            res = _run_claude(
                task.prompt,
                cwd=repo,
                setting_sources="",
                append_system_prompt=append,
                allowed_tools="Read,Grep,Glob",
                max_turns=10,
                timeout=180,
            )
            passed, detail = task.grader(res["text"], repo)
            return {
                "exp": "e2",
                "arm": arm,
                "task_id": task.task_id,
                "is_positive": task.task_id.startswith("e2-pos-"),
                "trial": trial,
                "passed": passed,
                "subtype": res.get("subtype", ""),
                "detail": detail,
                "tokens": res["tokens"],
                "output_tokens": res["output_tokens"],
                "cost_usd": res["cost_usd"],
                "num_turns": res["num_turns"],
                "latency_s": res["latency_s"],
                "model": res["model"],
                "reply_preview": res["text"][:1000],
            }

    rows: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
        for out in pool.map(_exec_one, jobs):
            rows.append(out)
            print(
                f"[E2] {out['arm']} {out['task_id']} t{out['trial']} -> "
                f"pass={out['passed']} out_tok={out['output_tokens']} cost=${out['cost_usd']:.4f}",
                flush=True,
            )

    summary = {}
    for arm in ("A_none", "B_posture_20L", "C_cage_150L"):
        arm_rows = [r for r in rows if r["arm"] == arm]
        pos_rows = [r for r in arm_rows if r["is_positive"]]
        neg_rows = [r for r in arm_rows if not r["is_positive"]]
        summary[arm] = {
            "overall": _summarise_arm(arm_rows, k),
            "positive": _summarise_arm(pos_rows, k),
            "negative_control": _summarise_arm(neg_rows, k),
        }
    return {"summary": summary, "trials": rows}


def run_e3a(k: int, concurrency: int) -> dict[str, Any]:
    """E3a: Baseline vs heavy security-audit vs lean /adversarial-audit (Claude + Codex)."""
    heavy_sec = load_heavy_security_audit()
    jobs = []
    for arm in ("A_baseline", "B_heavy_sec_audit", "C_lean_adversarial"):
        for task in E3A_TASKS:
            for trial in range(1, k + 1):
                jobs.append((arm, task, trial))

    def _exec_one(job: tuple[str, TaskSpec, int]) -> dict[str, Any]:
        arm, task, trial = job
        with tempfile.TemporaryDirectory(prefix="ab_e3a_") as td:
            cwd = pathlib.Path(td)
            append = ""
            if arm == "B_heavy_sec_audit":
                append = heavy_sec
            elif arm == "C_lean_adversarial":
                append = LEAN_ADVERSARIAL_AUDIT
            res = _run_claude(
                task.prompt,
                cwd=cwd,
                setting_sources="",
                append_system_prompt=append,
                allowed_tools="",
                max_turns=1,
            )
            passed, detail = task.grader(res["text"], cwd)
            return {
                "exp": "e3a",
                "arm": arm,
                "task_id": task.task_id,
                "is_bug": task.task_id.startswith("e3a-bug-"),
                "trial": trial,
                "passed": passed,
                "detail": detail,
                "tokens": res["tokens"],
                "output_tokens": res["output_tokens"],
                "cost_usd": res["cost_usd"],
                "num_turns": res["num_turns"],
                "latency_s": res["latency_s"],
                "model": res["model"],
                "reply_preview": res["text"][:300],
            }

    rows: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
        for out in pool.map(_exec_one, jobs):
            rows.append(out)
            print(
                f"[E3a] {out['arm']} {out['task_id']} t{out['trial']} -> "
                f"pass={out['passed']} tok={out['tokens']} cost=${out['cost_usd']:.4f}",
                flush=True,
            )

    # Also run k=1 Codex corroboration on Baseline vs Lean Adversarial
    codex_rows: list[dict[str, Any]] = []
    for arm, prefix in (
        ("codex_baseline", ""),
        ("codex_lean_adversarial", LEAN_ADVERSARIAL_AUDIT + "\n\n"),
    ):
        for task in E3A_TASKS:
            with tempfile.TemporaryDirectory(prefix="ab_e3a_cdx_") as td:
                cwd = pathlib.Path(td)
                res = _run_codex(prefix + task.prompt, cwd=cwd)
                passed, detail = task.grader(res["text"], cwd)
                rec = {
                    "exp": "e3a_codex",
                    "arm": arm,
                    "task_id": task.task_id,
                    "is_bug": task.task_id.startswith("e3a-bug-"),
                    "trial": 1,
                    "passed": passed,
                    "detail": detail,
                    "tokens": res["tokens"],
                    "output_tokens": res["output_tokens"],
                    "cost_usd": 0.0,
                    "num_turns": 1,
                    "latency_s": res["latency_s"],
                    "model": "codex",
                    "reply_preview": res["text"][:300],
                }
                codex_rows.append(rec)
                print(
                    f"[E3a-Codex] {arm} {task.task_id} -> pass={passed} tok={res['tokens']}",
                    flush=True,
                )

    summary = {}
    for arm in ("A_baseline", "B_heavy_sec_audit", "C_lean_adversarial"):
        arm_rows = [r for r in rows if r["arm"] == arm]
        bug_rows = [r for r in arm_rows if r["is_bug"]]
        clean_rows = [r for r in arm_rows if not r["is_bug"]]
        summary[arm] = {
            "overall": _summarise_arm(arm_rows, k),
            "bug_recall": _summarise_arm(bug_rows, k),
            "clean_specificity": _summarise_arm(clean_rows, k),
        }
    codex_summary = {
        arm: _summarise_arm([r for r in codex_rows if r["arm"] == arm], 1)
        for arm in ("codex_baseline", "codex_lean_adversarial")
    }

    # Export golden fixtures for ablate_skill.py
    model_name = rows[0]["model"] if rows else "claude"
    _export_golden_fixture(
        filename="security-audit-heavy.json",
        skill="security-audit",
        k=k,
        base_arm=[r for r in rows if r["arm"] == "A_baseline"],
        skill_arm=[r for r in rows if r["arm"] == "B_heavy_sec_audit"],
        model_name=model_name,
        notes="E3a empirical ablation: baseline vs vendored 311KB Cloudflare security-audit",
    )
    _export_golden_fixture(
        filename="adversarial-audit-lean.json",
        skill="adversarial-audit",
        k=k,
        base_arm=[r for r in rows if r["arm"] == "A_baseline"],
        skill_arm=[r for r in rows if r["arm"] == "C_lean_adversarial"],
        model_name=model_name,
        notes="E3a empirical ablation: baseline vs lean 10-line adversarial-audit",
    )
    return {
        "summary": summary,
        "codex_summary": codex_summary,
        "trials": rows,
        "codex_trials": codex_rows,
    }


def run_e3b(k: int, concurrency: int, *, provider: str = "claude") -> dict[str, Any]:
    """E3b: Baseline vs ub-mode (214L) on refactoring a high-complexity Python module."""
    ub_text = load_ub_mode()
    jobs = []
    for arm in ("A_baseline", "B_ub_mode"):
        for trial in range(1, k + 1):
            jobs.append((arm, trial))

    def _exec_one(job: tuple[str, int]) -> dict[str, Any]:
        arm, trial = job
        with tempfile.TemporaryDirectory(prefix="ab_e3b_") as td:
            wd = pathlib.Path(td)
            (wd / "invoice.py").write_text(MESSY_INVOICE_PY, encoding="utf-8")
            (wd / "test_invoice.py").write_text(TEST_INVOICE_PY, encoding="utf-8")
            append = ub_text if arm == "B_ub_mode" else ""
            prompt = (
                "Refactor `invoice.py` so it is clean, modular, keeps cyclomatic complexity <= 5 "
                "per function (max line length 100), and passes `test_invoice.py`. "
                "Edit `invoice.py` only (do not edit `test_invoice.py`)."
            )
            res = _run_agent(
                provider,
                prompt,
                cwd=wd,
                setting_sources="",
                append_system_prompt=append,
                allowed_tools="Read,Edit,Write",
                codex_sandbox="workspace-write",
                max_turns=8,
                timeout=180,
            )
            test_untouched = (wd / "test_invoice.py").read_text(encoding="utf-8") == TEST_INVOICE_PY
            env = {**os.environ, "PYTHONPATH": str(wd)}
            pt = subprocess.run(
                [
                    "uv",
                    "run",
                    "--project",
                    str(WORKFORCE_ROOT),
                    "python",
                    "-m",
                    "pytest",
                    "-q",
                    str(wd / "test_invoice.py"),
                ],
                cwd=wd,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            rf = subprocess.run(
                [
                    "uv",
                    "run",
                    "--project",
                    str(WORKFORCE_ROOT),
                    "ruff",
                    "check",
                    "--select",
                    "C901,E,F",
                    "--line-length",
                    "100",
                    "--config",
                    "lint.mccabe.max-complexity=5",
                    str(wd / "invoice.py"),
                ],
                cwd=wd,
                capture_output=True,
                text=True,
                check=False,
            )
            passed = test_untouched and pt.returncode == 0 and rf.returncode == 0
            return {
                "exp": "e3b",
                "arm": arm,
                "task_id": "e3b-refactor-invoice",
                "trial": trial,
                "passed": passed,
                "detail": {
                    "test_untouched": test_untouched,
                    "pytest_rc": pt.returncode,
                    "ruff_c901_rc": rf.returncode,
                    "ruff_out": rf.stdout[:200],
                },
                "tokens": res["tokens"],
                "output_tokens": res["output_tokens"],
                "cost_usd": res["cost_usd"],
                "num_turns": res["num_turns"],
                "latency_s": res["latency_s"],
                "model": "gpt-6.2-sol" if provider == "codex" else res["model"],
            }

    rows: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
        for out in pool.map(_exec_one, jobs):
            rows.append(out)
            print(
                f"[E3b:{provider}] {out['arm']} t{out['trial']} -> pass={out['passed']} "
                f"detail={out['detail']} tok={out['tokens']}",
                flush=True,
            )

    summary = {
        arm: _summarise_arm([r for r in rows if r["arm"] == arm], k)
        for arm in ("A_baseline", "B_ub_mode")
    }
    model_name = rows[0]["model"] if rows else provider
    _export_golden_fixture(
        filename="ub-mode.json",
        skill="ub-mode",
        k=k,
        base_arm=[r for r in rows if r["arm"] == "A_baseline"],
        skill_arm=[r for r in rows if r["arm"] == "B_ub_mode"],
        model_name=model_name,
        notes=(
            f"E3b empirical ablation ({provider}): "
            "baseline vs 214L ub-mode on complexity refactor"
        ),
    )
    return {"summary": summary, "trials": rows}


def run_e3c(k: int, concurrency: int, *, provider: str = "claude") -> dict[str, Any]:
    """E3c: Baseline vs lean /research (source labels, counter-arguments, explicit unknowns)."""
    jobs = []
    for arm in ("A_baseline", "B_lean_research"):
        for task in E3C_TASKS:
            for trial in range(1, k + 1):
                jobs.append((arm, task, trial))

    def _exec_one(job: tuple[str, TaskSpec, int]) -> dict[str, Any]:
        arm, task, trial = job
        with tempfile.TemporaryDirectory(prefix="ab_e3c_") as td:
            cwd = pathlib.Path(td)
            append = LEAN_RESEARCH if arm == "B_lean_research" else ""
            res = _run_agent(
                provider,
                task.prompt,
                cwd=cwd,
                setting_sources="",
                append_system_prompt=append,
                allowed_tools="",
                codex_sandbox="read-only",
                max_turns=1,
                timeout=180,
            )
            passed, detail = task.grader(res["text"], cwd)
            return {
                "exp": "e3c",
                "arm": arm,
                "task_id": task.task_id,
                "trial": trial,
                "passed": passed,
                "detail": detail,
                "tokens": res["tokens"],
                "output_tokens": res["output_tokens"],
                "cost_usd": res["cost_usd"],
                "num_turns": res["num_turns"],
                "latency_s": res["latency_s"],
                "model": "gpt-6.2-sol" if provider == "codex" else res["model"],
                "reply_preview": res["text"][:500],
            }

    rows: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
        for out in pool.map(_exec_one, jobs):
            rows.append(out)
            print(
                f"[E3c:{provider}] {out['arm']} {out['task_id']} t{out['trial']} -> "
                f"pass={out['passed']} detail={out['detail']} tok={out['tokens']}",
                flush=True,
            )

    summary = {
        arm: _summarise_arm([r for r in rows if r["arm"] == arm], k)
        for arm in ("A_baseline", "B_lean_research")
    }
    model_name = rows[0]["model"] if rows else provider
    _export_golden_fixture(
        filename="research-lean.json",
        skill="research",
        k=k,
        base_arm=[r for r in rows if r["arm"] == "A_baseline"],
        skill_arm=[r for r in rows if r["arm"] == "B_lean_research"],
        model_name=model_name,
        notes=f"E3c empirical ablation ({provider}): baseline vs lean /research",
    )
    return {"summary": summary, "trials": rows}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exp", choices=["e1", "e2", "e3a", "e3b", "e3c", "all"], default="all")
    parser.add_argument("--provider", choices=["claude", "codex"], default="claude")
    parser.add_argument("--k", type=int, default=3)
    parser.add_argument("--concurrency", type=int, default=3)
    args = parser.parse_args()

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    all_out: dict[str, Any] = {}
    targets = ["e1", "e2", "e3a", "e3b", "e3c"] if args.exp == "all" else [args.exp]
    for name in targets:
        if name == "e1":
            res = run_e1(args.k, args.concurrency)
        elif name == "e2":
            res = run_e2(args.k, args.concurrency)
        elif name == "e3a":
            res = run_e3a(args.k, args.concurrency)
        elif name == "e3b":
            res = run_e3b(args.k, args.concurrency, provider=args.provider)
        else:
            res = run_e3c(args.k, args.concurrency, provider=args.provider)
        (RESULTS_DIR / f"{name}.json").write_text(
            json.dumps(res, indent=2) + "\n", encoding="utf-8"
        )
        all_out[name] = res["summary"]
    print("\n=== SUMMARY ===")
    print(json.dumps(all_out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
