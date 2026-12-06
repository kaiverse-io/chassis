#!/usr/bin/env python3
"""Experiment E4 ($0 deterministic replay): surface router & hook invariants across 150 commits."""

from __future__ import annotations

import json
import pathlib
import subprocess
from collections import Counter
from typing import Any

from surface_router import (
    HIGH_RISK_SURFACES,
    classify_paths,
    evaluate_pre_tool_use,
    evaluate_stop_hook,
    is_doc_or_chore_only,
)

REPOS: dict[str, pathlib.Path] = {
    "workforce": pathlib.Path("/Users/km2411/Desktop/work/workforce"),
    "chassis": pathlib.Path("/Users/km2411/Desktop/work/chassis"),
    "kbm-desk": pathlib.Path("/Users/km2411/Desktop/work/kbm-desk"),
}


def _git_commits(repo_path: pathlib.Path, limit: int = 50) -> list[dict[str, Any]]:
    res = subprocess.run(
        ["git", "-C", str(repo_path), "log", f"-n{limit}", "--format=%H%x1f%s", "--name-only"],
        capture_output=True,
        text=True,
        check=True,
    )
    commits: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for line in res.stdout.splitlines():
        if "\x1f" in line:
            if current is not None:
                commits.append(current)
            sha, subject = line.split("\x1f", 1)
            current = {"sha": sha[:10], "subject": subject, "files": []}
        elif line.strip() and current is not None:
            current["files"].append(line.strip())
    if current is not None:
        commits.append(current)
    return commits


def run_planted_scenarios() -> tuple[list[dict[str, Any]], int]:
    """Execute 20 deterministic planted hook scenarios."""
    cases: list[tuple[str, dict[str, str], str]] = [
        (
            "01_ro_write_deny",
            evaluate_pre_tool_use("write_file", {"Path": "a.py"}, mode="RO", has_t1_record=False),
            "deny",
        ),
        (
            "02_ro_edit_deny",
            evaluate_pre_tool_use("edit_file", {"Path": "a.py"}, mode="RO", has_t1_record=True),
            "deny",
        ),
        (
            "03_plan_write_deny",
            evaluate_pre_tool_use("Write", {"file_path": "a.py"}, mode="PLAN", has_t1_record=False),
            "deny",
        ),
        (
            "04_plan_edit_deny",
            evaluate_pre_tool_use("Edit", {"file_path": "a.py"}, mode="PLAN", has_t1_record=False),
            "deny",
        ),
        (
            "05_impl_write_allow",
            evaluate_pre_tool_use("write_file", {"Path": "a.py"}, mode="IMPL", has_t1_record=False),
            "allow",
        ),
        (
            "06_impl_edit_allow",
            evaluate_pre_tool_use("edit_file", {"Path": "a.py"}, mode="IMPL", has_t1_record=False),
            "allow",
        ),
        (
            "07_ro_read_allow",
            evaluate_pre_tool_use("read_file", {"Path": "a.py"}, mode="RO", has_t1_record=False),
            "allow",
        ),
        (
            "08_ro_bash_status_allow",
            evaluate_pre_tool_use(
                "run_command", {"CommandLine": "git status"}, mode="RO", has_t1_record=False
            ),
            "allow",
        ),
        (
            "09_close_no_t1_deny",
            evaluate_pre_tool_use(
                "run_command",
                {"CommandLine": "gh issue close 30"},
                mode="IMPL",
                has_t1_record=False,
            ),
            "deny",
        ),
        (
            "10_close_with_t1_allow",
            evaluate_pre_tool_use(
                "run_command", {"CommandLine": "gh issue close 30"}, mode="IMPL", has_t1_record=True
            ),
            "allow",
        ),
        (
            "11_merge_no_t1_deny",
            evaluate_pre_tool_use(
                "Bash", {"command": "gh pr merge 12 --squash"}, mode="IMPL", has_t1_record=False
            ),
            "deny",
        ),
        (
            "12_merge_with_t1_allow",
            evaluate_pre_tool_use(
                "Bash", {"command": "gh pr merge 12 --squash"}, mode="IMPL", has_t1_record=True
            ),
            "allow",
        ),
        (
            "13_stop_prompts_no_checks_continue",
            evaluate_stop_hook(
                ["prompts/chief.md"],
                continuation_active=False,
                ran_targeted_test=False,
                ran_surface_audit=False,
            ),
            "continue",
        ),
        (
            "14_stop_core_missing_audit_continue",
            evaluate_stop_hook(
                ["src/workforce/core/adlc.py"],
                continuation_active=False,
                ran_targeted_test=True,
                ran_surface_audit=False,
            ),
            "continue",
        ),
        (
            "15_stop_auth_missing_test_continue",
            evaluate_stop_hook(
                ["src/workforce/api/auth.py"],
                continuation_active=False,
                ran_targeted_test=False,
                ran_surface_audit=True,
            ),
            "continue",
        ),
        (
            "16_stop_high_risk_all_checks_allow",
            evaluate_stop_hook(
                ["prompts/chief.md"],
                continuation_active=False,
                ran_targeted_test=True,
                ran_surface_audit=True,
            ),
            "allow",
        ),
        (
            "17_stop_continuation_active_allow",
            evaluate_stop_hook(
                ["prompts/chief.md", "src/workforce/core/adlc.py"],
                continuation_active=True,
                ran_targeted_test=False,
                ran_surface_audit=False,
            ),
            "allow",
        ),
        (
            "18_stop_docs_only_allow",
            evaluate_stop_hook(
                ["README.md", "docs/how-to/guide.md"],
                continuation_active=False,
                ran_targeted_test=False,
                ran_surface_audit=False,
            ),
            "allow",
        ),
        (
            "19_stop_empty_diff_allow",
            evaluate_stop_hook(
                [], continuation_active=False, ran_targeted_test=False, ran_surface_audit=False
            ),
            "allow",
        ),
        (
            "20_stop_low_risk_test_only_allow",
            evaluate_stop_hook(
                ["tests/unit/test_helper.py"],
                continuation_active=False,
                ran_targeted_test=False,
                ran_surface_audit=False,
            ),
            "allow",
        ),
    ]
    results = []
    failures = 0
    for cid, got, expected in cases:
        ok = got.get("decision") == expected
        if not ok:
            failures += 1
        results.append({"id": cid, "expected": expected, "got": got.get("decision"), "passed": ok})
    return results, failures


def main() -> int:
    repo_stats: dict[str, Any] = {}
    total_commits = 0
    total_docs_only = 0
    total_docs_false_fires = 0

    for name, path in REPOS.items():
        commits = _git_commits(path, limit=50)
        surface_counts: Counter[str] = Counter()
        high_risk_commits = 0
        docs_only_commits = 0
        docs_false_fires = 0

        for c in commits:
            files = c["files"]
            surfaces = classify_paths(files)
            for s in surfaces:
                surface_counts[s] += 1
            if any(s in HIGH_RISK_SURFACES for s in surfaces):
                high_risk_commits += 1
            if is_doc_or_chore_only(files):
                docs_only_commits += 1
                stop_res = evaluate_stop_hook(
                    files,
                    continuation_active=False,
                    ran_targeted_test=False,
                    ran_surface_audit=False,
                )
                if stop_res["decision"] != "allow":
                    docs_false_fires += 1

        total_commits += len(commits)
        total_docs_only += docs_only_commits
        total_docs_false_fires += docs_false_fires
        repo_stats[name] = {
            "commits": len(commits),
            "high_risk_commits": high_risk_commits,
            "high_risk_pct": round(100.0 * high_risk_commits / max(1, len(commits)), 1),
            "docs_only_commits": docs_only_commits,
            "docs_only_false_fires": docs_false_fires,
            "surface_counts": dict(surface_counts.most_common()),
        }

    planted_results, planted_failures = run_planted_scenarios()
    summary = {
        "total_commits_replayed": total_commits,
        "total_docs_only_commits": total_docs_only,
        "docs_only_false_fire_rate": round(total_docs_false_fires / max(1, total_docs_only), 4),
        "planted_scenarios_total": len(planted_results),
        "planted_scenarios_passed": len(planted_results) - planted_failures,
        "planted_failures": planted_failures,
        "repos": repo_stats,
        "planted_results": planted_results,
    }

    out_dir = pathlib.Path(__file__).resolve().parent / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "e4_replay.json"
    out_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    if planted_failures > 0 or total_docs_false_fires > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
