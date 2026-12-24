#!/usr/bin/env python3
"""Decide which PRs skip the check_outcomes.py PR body gate (stdlib only)."""

from __future__ import annotations

import re
from collections.abc import Mapping

_BOT_AUTHORS = frozenset({"dependabot[bot]", "renovate[bot]", "release-please[bot]"})
_RELEASE_TITLE_RE = re.compile(r"^chore(?:\([^)]+\))?: release (?:\S+ )?v?\d+\.\d+\.\d+\S*$")
_RELEASE_BRANCH_PREFIX = "release-please--"


def _is_release_please_pr(author: str, title: str, head_ref: str) -> bool:
    """Match release-please PRs opened with GITHUB_TOKEN, whose author is any workflow's bot."""
    return (
        author == "github-actions[bot]"
        and head_ref.startswith(_RELEASE_BRANCH_PREFIX)
        and _RELEASE_TITLE_RE.match(title) is not None
    )


def pr_gate_skip_reason(env: Mapping[str, str]) -> str:
    """Return why the PR described by `PR_*` variables skips the gate, or "" to check it."""
    author = env.get("PR_AUTHOR", "").strip().lower()
    title, head_ref = env.get("PR_TITLE", "").strip(), env.get("PR_HEAD_REF", "").strip()
    if env.get("PR_DRAFT", "").strip().lower() == "true":
        return "draft PR"
    if author in _BOT_AUTHORS:
        return f"bot author {author!r}"
    return "release-please PR" if _is_release_please_pr(author, title, head_ref) else ""
