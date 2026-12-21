"""Operator-only agent definition: prompts and policy the agent must not rewrite.

The operator commits a manifest in ``sha256sum`` format (so ``sha256sum -c`` also verifies it).
At startup the runtime calls ``require_intact``; any changed, missing, unlisted, malformed, cyclic,
broken, non-regular, or symlink-escaping entry refuses to start.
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


def _resolve_checked(
    candidate: Path,
    rel: str,
    resolved_root: Path,
    problems: list[str],
) -> Path | None:
    is_link = candidate.is_symlink()
    try:
        resolved = candidate.resolve(strict=True)
    except (OSError, RuntimeError):
        loose = candidate.resolve(strict=False)
        if is_link and not loose.is_relative_to(resolved_root):
            problems.append(f"symlink escapes root: {rel}")
        elif is_link:
            problems.append(f"broken symlink: {rel}")
        elif not loose.is_relative_to(resolved_root):
            problems.append(f"path escapes root: {rel}")
        return None
    if not resolved.is_relative_to(resolved_root):
        label = "symlink escapes root" if is_link else "path escapes root"
        problems.append(f"{label}: {rel}")
        return None
    return resolved


def _ancestor_realpaths(target: Path, resolved_root: Path) -> set[str]:
    return {str(anc) for anc in (target, *target.parents) if anc.is_relative_to(resolved_root)}


def _walk_tree(
    cur_dir: Path,
    rel_prefix: Path,
    resolved_root: Path,
    ancestors: set[str],
    visited_dirs: set[str],
    found: dict[str, str],
    problems: list[str],
) -> None:
    try:
        entries = sorted(os.scandir(cur_dir), key=lambda e: e.name)
    except OSError as exc:
        problems.append(f"unreadable directory {rel_prefix.as_posix()}: {exc}")
        return
    for entry in entries:
        child = cur_dir / entry.name
        rel_path = rel_prefix / entry.name
        rel_str = rel_path.as_posix()
        resolved = _resolve_checked(child, rel_str, resolved_root, problems)
        if resolved is None:
            continue
        if resolved.is_dir():
            real_key = str(resolved)
            if real_key in ancestors:
                problems.append(f"symlink cycle: {rel_str}")
                continue
            if real_key in visited_dirs:
                problems.append(f"duplicate symlinked directory: {rel_str}")
                continue
            visited_dirs.add(real_key)
            _walk_tree(
                child,
                rel_path,
                resolved_root,
                ancestors | {real_key},
                visited_dirs,
                found,
                problems,
            )
        elif resolved.is_file():
            found[rel_str] = hashlib.sha256(resolved.read_bytes()).hexdigest()
        else:
            problems.append(f"non-regular file: {rel_str}")


def _relative_entry_path(root: Path, resolved_root: Path, entry: str) -> Path:
    raw = Path(entry)
    if raw.is_absolute():
        try:
            return raw.relative_to(root)
        except ValueError:
            try:
                return raw.resolve(strict=False).relative_to(resolved_root)
            except ValueError as exc:
                raise DefinitionTampered(f"path escapes root: {entry}") from exc
    lexical = root / raw
    if not lexical.is_symlink() and not lexical.resolve(strict=False).is_relative_to(resolved_root):
        raise DefinitionTampered(f"path escapes root: {entry}")
    try:
        return Path(os.path.normpath(raw.as_posix()))
    except ValueError as exc:
        raise DefinitionTampered(f"path escapes root: {entry}") from exc


def _collect_files(root: Path, paths: Iterable[str]) -> tuple[dict[str, str], list[str]]:
    resolved_root = root.resolve()
    found: dict[str, str] = {}
    problems: list[str] = []
    for entry in paths:
        rel_path = _relative_entry_path(root, resolved_root, entry)
        rel_str = rel_path.as_posix()
        if rel_str.startswith("../") or rel_str == "..":
            raise DefinitionTampered(f"path escapes root: {entry}")
        target = root / rel_path
        if not target.exists() and not target.is_symlink():
            continue
        resolved = _resolve_checked(target, rel_str, resolved_root, problems)
        if resolved is None:
            continue
        if resolved.is_dir():
            ancs = _ancestor_realpaths(resolved, resolved_root)
            _walk_tree(
                target,
                rel_path,
                resolved_root,
                ancs,
                set(ancs),
                found,
                problems,
            )
        elif resolved.is_file():
            found[rel_str] = hashlib.sha256(resolved.read_bytes()).hexdigest()
        else:
            problems.append(f"non-regular file: {rel_str}")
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
    """Raise ``DefinitionTampered`` if any manifest or filesystem integrity check fails."""
    problems = verify(root, paths, manifest)
    if problems:
        raise DefinitionTampered("; ".join(problems))


def read_verified_bytes(root: Path, rel_path: str, manifest: Path) -> bytes:
    """Read a single file once and verify its SHA-256 matches ``manifest`` (no TOCTOU)."""
    if not manifest.is_file():
        raise DefinitionTampered(f"missing manifest: {manifest}")
    expected: dict[str, str] = {}
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, sep, rel = line.partition("  ")
        if sep and _HEX64_RE.match(digest) and rel:
            expected[rel] = digest
    resolved_root = root.resolve()
    norm_rel = _relative_entry_path(root, resolved_root, rel_path).as_posix()
    if norm_rel not in expected:
        raise DefinitionTampered(f"unlisted: {norm_rel}")
    problems: list[str] = []
    resolved = _resolve_checked(root / norm_rel, norm_rel, resolved_root, problems)
    if resolved is None or problems:
        raise DefinitionTampered("; ".join(problems) or f"unreadable: {norm_rel}")
    if not resolved.is_file():
        raise DefinitionTampered(f"non-regular file: {norm_rel}")
    data = resolved.read_bytes()
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected[norm_rel]:
        raise DefinitionTampered(f"changed: {norm_rel}")
    return data
