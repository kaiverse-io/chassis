#!/usr/bin/env python3
"""Collect deterministic coaching signals for /dev-coach (Code Mode).

Gathers codeburn metrics, .agents/memory/ files, papercuts.md, ctx correction
hits, git rework heuristic, delivery signals (PR batch size, 14-day rework proxy, review
rounds and edit tax, cost per merged PR) and skill inventory + run-log counts + ablation lift
into a single bounded JSON summary on stdout. Uses stdlib only.
"""

from __future__ import annotations

import datetime
import json
import pathlib
import re
import shutil
import statistics
import subprocess
import sys

WINDOW_DAYS = 30  # delivery window
REWORK_DAYS = 14  # a re-touch of a file within this many days counts as rework
BATCH_LIMIT = 400  # changed lines per PR above which a PR is "large" (review-quality convention)
NOISE_FILES = ("uv.lock", "package-lock.json", "CHANGELOG.md")
AGENT_PR_MARKER = re.compile(r"Generated with|Claude Code|Codex|\U0001f916", re.IGNORECASE)


def _run(cmd: list[str], timeout: int = 10) -> tuple[int, str]:
    exe = shutil.which(cmd[0])
    if not exe:
        return 1, ""
    try:
        res = subprocess.run(  # noqa: S603 -- exe is resolved from hardcoded tool names via shutil.which
            [exe, *cmd[1:]],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return res.returncode, res.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""


def collect_codeburn() -> dict | str | None:
    if not shutil.which("codeburn"):
        return None
    since = (datetime.date.today() - datetime.timedelta(days=WINDOW_DAYS)).isoformat()
    # Documented upstream interface (getagentseal/codeburn): `report --format json`.
    rc, out = _run(["codeburn", "report", "--from", since, "--format", "json"], timeout=60)
    if rc != 0 or not out:
        rc, out = _run(["codeburn"])
    try:
        return json.loads(out)
    except ValueError:
        return out[:2000] if out else None


def collect_memory() -> dict:
    mem_dir = pathlib.Path(".agents/memory")
    if not mem_dir.is_dir():
        return {"files": [], "papercuts": []}
    files = []
    papercuts = []
    for p in sorted(mem_dir.glob("*.md")):
        if p.name == "papercuts.md":
            for line in p.read_text(errors="replace").splitlines():
                stripped = line.strip()
                if stripped.startswith(("- ", "## ")):
                    papercuts.append(stripped[:300])
        else:
            lines = [ln.strip() for ln in p.read_text(errors="replace").splitlines() if ln.strip()]
            preview = " | ".join(lines[:5])[:300]
            files.append({"file": p.name, "lines": len(lines), "preview": preview})
    return {"files": files, "papercuts": papercuts[:50]}


def collect_ctx() -> dict[str, list[str]] | None:
    if not shutil.which("ctx"):
        return None
    hits: dict[str, list[str]] = {}
    for phrase in ("actually", "no, don't", "I already told you"):
        rc, out = _run(["ctx", "search", phrase])
        if rc == 0 and out:
            hits[phrase] = out.splitlines()[:10]
    return hits


def collect_git_rework() -> dict:
    rc, log_out = _run(["git", "log", "--oneline", "-30"])
    if rc != 0 or not log_out:
        return {"commits": [], "rework_commits": []}
    commits = log_out.splitlines()
    rework_re = re.compile(r"\b(fix|typo|revert|oops|wip)\b", re.IGNORECASE)
    rework = [c for c in commits if rework_re.search(c.split(" ", 1)[1] if " " in c else c)]
    return {"recent_count": len(commits), "rework_commits": rework[:15]}


def _read_run_counts() -> tuple[bool, dict[str, int]]:
    run_log = pathlib.Path(".agents/memory/skill-runs.jsonl")
    if not run_log.is_file():
        return False, {}
    counts: dict[str, int] = {}
    for line in run_log.read_text(errors="replace").splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        sk = entry.get("skill")
        if isinstance(sk, str):
            counts[sk] = counts.get(sk, 0) + 1
    return True, counts


def _parse_skill_meta(skill_md: pathlib.Path) -> tuple[int, dict[str, str]]:
    lines = skill_md.read_text(errors="replace").splitlines()
    if not lines or lines[0].strip() != "---":
        return len(lines), {}
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        return len(lines), {}
    meta: dict[str, str] = {}
    in_meta = False
    for ln in lines[1:end]:
        if ln.strip() == "metadata:":
            in_meta = True
            continue
        if in_meta and ln.startswith("  "):
            m = re.match(r"^\s+([A-Za-z0-9_-]+):\s*(.+)$", ln)
            if m:
                meta[m.group(1)] = m.group(2).strip().strip("\"'")
        elif in_meta:
            in_meta = False
    return len(lines) - end - 1, meta


def collect_skills() -> dict:
    skills_dir = pathlib.Path(".agents/skills")
    if not skills_dir.is_dir():
        return {"skills": [], "run_log_present": False}

    run_log_present, run_counts = _read_run_counts()
    ablation = collect_ablation()
    skills = []
    for d in sorted(skills_dir.iterdir()):
        if not (d.is_dir() or d.is_symlink()):
            continue
        skill_md = d / "SKILL.md"
        if not skill_md.is_file():
            continue
        body_lines, meta = _parse_skill_meta(skill_md)
        skills.append(
            {
                "name": d.name,
                "body_lines": body_lines,
                "metadata": meta,
                "recorded_runs": run_counts.get(d.name, 0) if run_log_present else None,
                "ablation": ablation.get(d.name),  # None = unmeasured, not "no value"
                "prune_signals": [
                    s
                    for s, hit in (
                        ("no_recorded_runs", run_log_present and not run_counts.get(d.name, 0)),
                        ("lift_le_zero", d.name in ablation and ablation[d.name]["lift"] <= 0),
                        ("regressed_cases", bool(ablation.get(d.name, {}).get("regressions"))),
                    )
                    if hit
                ],
            }
        )
    return {"skills": skills, "run_log_present": run_log_present}


def _pct(values: list[int], q: float) -> int:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(q * len(ordered)))]


def _batch_stats(sizes: list[int]) -> dict:
    if not sizes:
        return {"count": 0}
    return {
        "count": len(sizes),
        "median_lines": int(statistics.median(sizes)),
        "p90_lines": _pct(sizes, 0.9),
        "over_limit": sum(1 for s in sizes if s > BATCH_LIMIT),
        "limit_lines": BATCH_LIMIT,
    }


def _rework_lines() -> tuple[int, int]:
    """(lines changed in the window, of which in files already changed within REWORK_DAYS)."""
    lookback = f"{WINDOW_DAYS + REWORK_DAYS} days ago"
    rc, out = _run(
        ["git", "log", f"--since={lookback}", "--numstat", "--no-merges", "--format=@%ct"],
        timeout=30,
    )
    window_start = datetime.datetime.now().timestamp() - WINDOW_DAYS * 86400
    touches: dict[str, list[tuple[int, int]]] = {}
    for block in out.split("@")[1:]:
        lines = block.strip().splitlines()
        if not lines or not lines[0].isdigit():
            continue
        ts = int(lines[0])
        for row in lines[1:]:
            parts = row.split("\t")
            if len(parts) != 3 or not (parts[0].isdigit() and parts[1].isdigit()):
                continue  # binary files report "-"
            if parts[2].endswith(NOISE_FILES):
                continue
            touches.setdefault(parts[2], []).append((ts, int(parts[0]) + int(parts[1])))
    total = rework = 0
    for entries in touches.values():
        entries.sort()
        for i, (ts, n) in enumerate(entries):
            if ts < window_start:
                continue
            total += n
            if i and ts - entries[i - 1][0] <= REWORK_DAYS * 86400:
                rework += n
    return total, rework


def collect_git_delivery() -> dict:
    """Batch size per first-parent commit (a merged PR under squash/merge) and a file-level
    14-day rework proxy. The proxy is NOT GitClear's line-level churn: it is the share of changed
    lines that land in a file already changed within REWORK_DAYS."""
    since = f"{WINDOW_DAYS} days ago"
    rc, out = _run(
        ["git", "log", "--first-parent", f"--since={since}", "--shortstat", "--format=@%H"],
        timeout=30,
    )
    if rc != 0:
        return {"available": False, "reason": "not a git repository or no history"}
    sizes: list[int] = []
    for block in out.split("@")[1:]:
        nums = [int(n) for n in re.findall(r"(\d+) (?:insertion|deletion)", block)]
        if nums:
            sizes.append(sum(nums))
    total, rework = _rework_lines()
    return {
        "available": True,
        "window_days": WINDOW_DAYS,
        "merged_commits": len(sizes),
        "batch_size": _batch_stats(sizes),
        "rework_proxy": {
            "lines_changed": total,
            "lines_in_files_retouched_within_14d": rework,
            "ratio": round(rework / total, 3) if total else None,
            "definition": "file-level proxy, not line-level churn",
        },
    }


def _parse_ts(value: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))


def collect_review_signals() -> dict:
    """Review rounds and edit tax per merged PR, from `gh` when installed and authenticated.
    Edit tax = commits pushed after the first human review; agent PRs are matched by their
    body marker (e.g. the Claude Code footer), so unmarked agent PRs count as human."""
    if not shutil.which("gh"):
        return {"available": False, "reason": "gh CLI not installed"}
    fields = "number,mergedAt,additions,deletions,reviews,commits,body"
    # --limit 50 exceeds GitHub's GraphQL 500k-node cap once commits and reviews are requested.
    cmd = ["gh", "pr", "list", "--state", "merged", "--limit", "30", "--json", fields]
    rc, out = _run(cmd, timeout=60)
    if rc != 0 or not out:
        return {"available": False, "reason": "gh pr list failed (no remote, or not authenticated)"}
    try:
        prs = json.loads(out)
    except ValueError:
        return {"available": False, "reason": "gh returned non-JSON"}
    cutoff = datetime.datetime.now(datetime.UTC) - datetime.timedelta(days=WINDOW_DAYS)
    groups: dict[str, list[dict]] = {"agent": [], "human": []}
    for pr in prs:
        if not pr.get("mergedAt") or _parse_ts(pr["mergedAt"]) < cutoff:
            continue
        reviews = [r for r in pr.get("reviews", []) if r.get("submittedAt")]
        first = min((_parse_ts(r["submittedAt"]) for r in reviews), default=None)
        after = (
            sum(1 for c in pr.get("commits", []) if first and _parse_ts(c["committedDate"]) > first)
            if first
            else 0
        )
        groups["agent" if AGENT_PR_MARKER.search(pr.get("body") or "") else "human"].append(
            {
                "size": pr.get("additions", 0) + pr.get("deletions", 0),
                "rounds": sum(1 for r in reviews if r.get("state") == "CHANGES_REQUESTED"),
                "edit_tax": after,
            }
        )

    def summary(rows: list[dict]) -> dict:
        if not rows:
            return {"count": 0}
        return {
            "count": len(rows),
            "batch_size": _batch_stats([r["size"] for r in rows]),
            "changes_requested_rounds_mean": round(sum(r["rounds"] for r in rows) / len(rows), 2),
            "commits_after_first_review_mean": round(
                sum(r["edit_tax"] for r in rows) / len(rows), 2
            ),
        }

    return {
        "available": True,
        "merged_prs": len(groups["agent"]) + len(groups["human"]),
        "agent": summary(groups["agent"]),
        "human": summary(groups["human"]),
    }


def collect_cost_per_merged(cost_report: object, merged: int | None) -> dict:
    """Spend per *merged* PR (not per attempt): codeburn's `.overview.cost` over the window
    divided by merged PRs. Null, with the reason, when either side is unmeasured."""
    cost = None
    if isinstance(cost_report, dict):
        value = (cost_report.get("overview") or {}).get("cost")
        cost = float(value) if isinstance(value, (int, float)) else None
    if cost is None:
        return {"cost_per_merged_pr": None, "reason": "codeburn missing or no .overview.cost"}
    if not merged:
        return {"cost_per_merged_pr": None, "reason": "no merged PRs in window", "cost": cost}
    return {
        "cost_per_merged_pr": round(cost / merged, 2),
        "cost": cost,
        "merged": merged,
        "window_days": WINDOW_DAYS,
    }


def collect_ablation() -> dict[str, dict]:
    """Per-skill lift from evals/dev/ (the only causal evidence; see skill-lifecycle principles).
    A skill with no fixture is *unmeasured*, never concluded to have no value."""
    script = pathlib.Path("evals/dev/ablate_skill.py")
    if not script.is_file():
        return {}
    rc, out = _run([sys.executable, str(script)], timeout=30)
    try:
        results = json.loads(out)
    except ValueError:
        return {}
    return {
        r["skill"]: {"lift": r["lift"], "regressions": r["regressions"]}
        for r in results
        if isinstance(r, dict) and "skill" in r and "lift" in r
    }


def main() -> int:
    cost_report = collect_codeburn()
    git_delivery = collect_git_delivery()
    review = collect_review_signals()
    merged = (
        review.get("merged_prs") if review.get("available") else git_delivery.get("merged_commits")
    )
    payload = {
        "codeburn": cost_report,
        "delivery": {
            "git": git_delivery,
            "review": review,
            "cost": collect_cost_per_merged(cost_report, merged),
        },
        "memory": collect_memory(),
        "ctx_corrections": collect_ctx(),
        "git_rework": collect_git_rework(),
        "skills": collect_skills(),
    }
    json.dump(payload, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
