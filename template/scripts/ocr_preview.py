#!/usr/bin/env python3
"""LLM-free Alibaba OCR delegation preview: which files are reviewable, under which rules."""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys
from typing import Any

BATCH = 50


def _ocr(exe: str, args: list[str]) -> Any:
    res = subprocess.run(  # noqa: S603 -- ocr resolved via shutil.which, argv list without a shell
        [exe, "delegate", *args], capture_output=True, text=True, check=False
    )
    if res.returncode != 0:
        sys.stderr.write(res.stderr)
        raise SystemExit(f"::error::ocr delegate {args[0]} exited {res.returncode}")
    return json.loads(res.stdout)


def rule_groups(exe: str, base: str, files: list[str]) -> list[dict[str, Any]]:
    """Query rules in batches. `group_id` restarts per call, so merge on content and renumber."""
    merged: dict[tuple[str, str, str], dict[str, Any]] = {}
    for start in range(0, len(files), BATCH):
        batch = files[start : start + BATCH]
        data = _ocr(exe, ["rule", "--from", base, "--format", "json", *batch])
        for group in data.get("groups", []):
            key = tuple(str(group.get(k, "")) for k in ("pattern", "source", "rule"))
            kept = merged.setdefault((key[0], key[1], key[2]), {**group, "files": []})
            kept["files"] = list(dict.fromkeys([*kept["files"], *group.get("files", [])]))
    return [{**group, "group_id": n} for n, group in enumerate(merged.values(), 1)]


def _summary(data: dict[str, Any], groups: list[dict[str, Any]]) -> str:
    lines = [
        "### Alibaba OCR Delegation Preview (LLM-free)",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Total files | {data.get('total_files', 0)} |",
        f"| Reviewable | {data.get('reviewable_count', 0)} |",
        f"| Excluded | {data.get('excluded_count', 0)} |",
        f"| Rule groups | {len(groups)} |",
        "",
    ]
    if groups:
        lines += ["| Group | Pattern | Files |", "|---|---|---|"]
        lines += [
            f"| {g['group_id']} | `{g.get('pattern', '')}` | {len(g['files'])} |" for g in groups
        ]
        lines.append("")
    lines.append(
        "Run `/open-code-review-delegate` in a fresh agent context to complete semantic review."
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    exe = shutil.which("ocr")
    if not exe:
        print("::error::ocr not found on PATH", file=sys.stderr)
        return 1
    base = f"origin/{os.environ.get('BASE_REF', 'main')}"
    data = _ocr(exe, ["preview", "--from", base, "--format", "json"])
    files = [f["path"] for f in data.get("reviewable_files", []) if f.get("path")]
    groups = rule_groups(exe, base, files)
    print(
        f"OCR preview: total={data.get('total_files', 0)} "
        f"reviewable={data.get('reviewable_count', 0)} "
        f"excluded={data.get('excluded_count', 0)} "
        f"rule_groups={len(groups)}"
    )
    if summary_path := os.environ.get("GITHUB_STEP_SUMMARY", ""):
        with pathlib.Path(summary_path).open("a", encoding="utf-8") as fh:
            fh.write(_summary(data, groups))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
