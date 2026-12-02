"""Operator-only agent definition: prompts and policy the agent must not rewrite.

The operator commits a manifest in ``sha256sum`` format (so ``sha256sum -c`` also verifies it).
At startup the runtime calls ``require_intact``; any changed, missing or unlisted file refuses to
start. The agent's write tools must not be able to reach these paths either (see the contract doc).
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from pathlib import Path


class DefinitionTampered(RuntimeError):  # noqa: N818 -- reads as a domain event
    """The agent definition on disk does not match the operator's manifest."""


def _files(root: Path, paths: Iterable[str]) -> dict[str, str]:
    found: dict[str, str] = {}
    for entry in paths:
        target = root / entry
        candidates = (
            sorted(p for p in target.rglob("*") if p.is_file()) if target.is_dir() else [target]
        )
        for path in candidates:
            if path.is_file():
                found[path.relative_to(root).as_posix()] = hashlib.sha256(
                    path.read_bytes()
                ).hexdigest()
    return found


def render_manifest(root: Path, paths: Iterable[str]) -> str:
    """Manifest text for ``paths`` (files or directories under ``root``), sha256sum format."""
    return "".join(f"{digest}  {rel}\n" for rel, digest in sorted(_files(root, paths).items()))


def verify(root: Path, paths: Iterable[str], manifest: Path) -> list[str]:
    """Problems found; empty means the definition matches the manifest exactly."""
    expected: dict[str, str] = {}
    for line in manifest.read_text(encoding="utf-8").splitlines():
        digest, _, rel = line.partition("  ")
        if digest and rel:
            expected[rel] = digest
    actual = _files(root, paths)
    problems = [f"missing: {rel}" for rel in sorted(expected.keys() - actual.keys())]
    problems += [f"unlisted: {rel}" for rel in sorted(actual.keys() - expected.keys())]
    problems += [
        f"changed: {rel}"
        for rel in sorted(expected.keys() & actual.keys())
        if expected[rel] != actual[rel]
    ]
    return problems


def require_intact(root: Path, paths: Iterable[str], manifest: Path) -> None:
    problems = verify(root, paths, manifest)
    if problems:
        raise DefinitionTampered("; ".join(problems))
