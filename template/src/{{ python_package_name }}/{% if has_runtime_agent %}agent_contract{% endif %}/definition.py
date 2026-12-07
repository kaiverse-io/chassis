"""Operator-only agent definition: prompts and policy the agent must not rewrite.

The operator commits a manifest in ``sha256sum`` format (so ``sha256sum -c`` also verifies it).
At startup the runtime calls ``require_intact``; any changed, missing, unlisted, malformed, or
symlink-escaping entry refuses to start.
"""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Iterable
from pathlib import Path

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


class DefinitionTampered(RuntimeError):  # noqa: N818 -- reads as a domain event
    """The agent definition on disk does not match the operator's manifest."""


def _record_path(
    candidate: Path, rel: str, resolved_root: Path, found: dict[str, str], problems: list[str]
) -> None:
    resolved = candidate.resolve()
    if not resolved.is_relative_to(resolved_root):
        problems.append(f"symlink escapes root: {rel}")
    elif resolved.is_file():
        found[rel] = hashlib.sha256(resolved.read_bytes()).hexdigest()


def _walk_symlink_dir(
    sub: Path, srel: str, resolved_root: Path, found: dict[str, str], problems: list[str]
) -> None:
    if not sub.resolve().is_relative_to(resolved_root):
        problems.append(f"symlink escapes root: {srel}")
        return
    for s_dp, _, s_files in os.walk(sub, followlinks=True):
        for sf in sorted(s_files):
            sp = Path(s_dp) / sf
            _record_path(
                sp, (Path(srel) / sp.relative_to(sub)).as_posix(), resolved_root, found, problems
            )


def _walk_dir(
    target: Path, root: Path, resolved_root: Path, found: dict[str, str], problems: list[str]
) -> None:
    for dirpath, dirnames, filenames in os.walk(target, followlinks=False):
        dp = Path(dirpath)
        kept: list[str] = []
        for dname in sorted(dirnames):
            sub = dp / dname
            if sub.is_symlink():
                _walk_symlink_dir(
                    sub, sub.relative_to(root).as_posix(), resolved_root, found, problems
                )
            else:
                kept.append(dname)
        dirnames[:] = kept
        for fname in sorted(filenames):
            fp = dp / fname
            _record_path(fp, fp.relative_to(root).as_posix(), resolved_root, found, problems)


def _collect_files(root: Path, paths: Iterable[str]) -> tuple[dict[str, str], list[str]]:
    resolved_root = root.resolve()
    found: dict[str, str] = {}
    problems: list[str] = []
    for entry in paths:
        target = root / entry
        if target.is_symlink() and not target.resolve().is_relative_to(resolved_root):
            problems.append(f"symlink escapes root: {entry}")
        elif target.is_dir():
            _walk_dir(target, root, resolved_root, found, problems)
        elif target.exists() or target.is_symlink():
            _record_path(
                target, target.relative_to(root).as_posix(), resolved_root, found, problems
            )
    return found, problems


def render_manifest(root: Path, paths: Iterable[str]) -> str:
    """Manifest text for ``paths`` (files or directories under ``root``), sha256sum format."""
    files, problems = _collect_files(root, paths)
    if problems:
        raise DefinitionTampered("; ".join(problems))
    return "".join(f"{digest}  {rel}\n" for rel, digest in sorted(files.items()))


def verify(root: Path, paths: Iterable[str], manifest: Path) -> list[str]:
    """Problems found; empty means the definition matches the manifest exactly."""
    if not manifest.is_file():
        return [f"missing manifest: {manifest}"]
    expected: dict[str, str] = {}
    problems: list[str] = []
    for idx, line in enumerate(manifest.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        digest, sep, rel = line.partition("  ")
        if not sep or not _HEX64_RE.match(digest) or not rel or rel in expected:
            problems.append(f"malformed manifest line {idx}")
            continue
        expected[rel] = digest
    if not expected and not problems:
        problems.append("empty manifest")
    actual, walk_problems = _collect_files(root, paths)
    problems.extend(walk_problems)
    problems.extend(f"missing: {rel}" for rel in sorted(expected.keys() - actual.keys()))
    problems.extend(f"unlisted: {rel}" for rel in sorted(actual.keys() - expected.keys()))
    problems.extend(
        f"changed: {rel}"
        for rel in sorted(expected.keys() & actual.keys())
        if expected[rel] != actual[rel]
    )
    return problems


def require_intact(root: Path, paths: Iterable[str], manifest: Path) -> None:
    problems = verify(root, paths, manifest)
    if problems:
        raise DefinitionTampered("; ".join(problems))
