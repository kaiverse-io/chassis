#!/usr/bin/env python3
"""Collect deterministic coaching signals for /dev-coach (Code Mode).

Gathers codeburn metrics, .agents/memory/ files, papercuts.md, ctx correction
hits, git rework heuristic, and skill inventory + run-log counts into a single
bounded JSON summary on stdout. Uses stdlib only.
"""

from __future__ import annotations

import json
import pathlib
import re
import shutil
import subprocess
import sys


def _run(cmd: list[str], timeout: int = 10) -> tuple[int, str]:
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        return res.returncode, res.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""


def collect_codeburn() -> dict | str | None:
    if not shutil.which("codeburn"):
        return None
    rc, out = _run(["codeburn", "--json"])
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
                if line.strip().startswith("- ") or line.strip().startswith("## "):
                    papercuts.append(line.strip()[:300])
        else:
            lines = [ln.strip() for ln in p.read_text(errors="replace").splitlines() if ln.strip()]
            files.append({"file": p.name, "lines": len(lines), "preview": " | ".join(lines[:5])[:300]})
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


def collect_skills() -> dict:
    skills_dir = pathlib.Path(".agents/skills")
    if not skills_dir.is_dir():
        return {"skills": [], "run_log_present": False}

    run_counts: dict[str, int] = {}
    run_log = pathlib.Path(".agents/memory/skill-runs.jsonl")
    run_log_present = run_log.is_file()
    if run_log_present:
        for line in run_log.read_text(errors="replace").splitlines():
            try:
                entry = json.loads(line)
                sk = entry.get("skill")
                if isinstance(sk, str):
                    run_counts[sk] = run_counts.get(sk, 0) + 1
            except ValueError:
                continue

    skills = []
    for d in sorted(skills_dir.iterdir()):
        if not d.is_dir() and not d.is_symlink():
            continue
        skill_md = d / "SKILL.md"
        if not skill_md.is_file():
            continue
        text = skill_md.read_text(errors="replace")
        lines = text.splitlines()
        meta: dict[str, str] = {}
        body_lines = len(lines)
        if lines and lines[0].strip() == "---":
            end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
            if end is not None:
                body_lines = len(lines) - end - 1
                in_meta = False
                for ln in lines[1:end]:
                    if ln.strip() == "metadata:":
                        in_meta = True
                        continue
                    if in_meta:
                        if ln.startswith("  "):
                            m = re.match(r"^\s+([A-Za-z0-9_-]+):\s*(.+)$", ln)
                            if m:
                                meta[m.group(1)] = m.group(2).strip().strip("\"'")
                        else:
                            in_meta = False
        skills.append({
            "name": d.name,
            "body_lines": body_lines,
            "metadata": meta,
            "recorded_runs": run_counts.get(d.name, 0) if run_log_present else None,
        })
    return {"skills": skills, "run_log_present": run_log_present}


def main() -> int:
    payload = {
        "codeburn": collect_codeburn(),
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
