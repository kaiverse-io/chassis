#!/usr/bin/env python3
"""Verify formal model freshness (covers_sha256 / sync_commit), Quint invariants, and charts."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

MODEL_DIRS = ("specs", "docs/models")
MODEL_SUFFIXES = (".qnt", ".tla", ".lean", ".fsm.json")
_HEADER_RE = re.compile(
    r"^\s*(?:#|//|\\\*|--|\(\*+|\*)\s*(covers|sync_commit|covers_sha256|invariants|main|chart_file)\s*:\s*(.+?)\s*(?:\*\))?\s*$"
)
_SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_QUINT_INV_RE = re.compile(
    r"^\s*(?:pure\s+)?val\s+(inv_[A-Za-z0-9_]+|AllInvariants|[A-Za-z0-9_]+Inv)\s*(?::[^=]+)?="
    r"|^\s*invariant\s+([A-Za-z0-9_]+)\s*(?::[^=]+)?=",
    re.MULTILINE,
)


def _parse_headers(text: str) -> dict[str, str]:
    headers: dict[str, str] = {}
    for line in text.splitlines()[:40]:
        if m := _HEADER_RE.match(line):
            headers[m.group(1)] = m.group(2).strip()
    return headers


def _clean_mmd(text: str) -> str:
    return re.sub(r"[\r\n]+|-->|:", " ", text).strip()


def _clean_state(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", text.strip())


def compile_fsm_mermaid(spec: dict[str, object]) -> str:
    """Deterministically compile a JSON FSM spec into Mermaid stateDiagram-v2."""
    initial = _clean_state(str(spec.get("initial") or ""))
    lines = ["stateDiagram-v2"]
    if initial:
        lines.append(f"    [*] --> {initial}")
    raw_transitions = spec.get("transitions")
    if isinstance(raw_transitions, list):
        for item in raw_transitions:
            if not isinstance(item, dict):
                continue
            src = _clean_state(str(item.get("from") or ""))
            dst = _clean_state(str(item.get("to") or ""))
            action = _clean_mmd(str(item.get("action") or ""))
            guard = _clean_mmd(str(item.get("guard") or ""))
            if not src or not dst:
                continue
            label = f"{action} [{guard}]" if (action and guard) else (action or guard)
            arrow = f"    {src} --> {dst}: {label}" if label else f"    {src} --> {dst}"
            lines.append(arrow)
    terminals = spec.get("terminal")
    if isinstance(terminals, list):
        for term in terminals:
            lines.append(f"    {_clean_state(str(term))} --> [*]")
    return "\n".join(lines) + "\n"


def _check_git_sync(root: Path, model_rel: str, sync_commit: str, covers: list[str]) -> list[str]:
    if not _SHA_RE.match(sync_commit):
        return [f"{model_rel}: invalid sync_commit {sync_commit!r} (expected 7-40 hex git SHA)"]
    git_exe = shutil.which("git")
    if not git_exe:
        return [f"{model_rel}: git is required to verify sync_commit {sync_commit}"]
    if not (root / ".git").exists():
        return [f"{model_rel}: missing .git repository; cannot verify sync_commit {sync_commit}"]
    cat = subprocess.run(  # noqa: S603 -- git resolved via shutil.which
        [git_exe, "-C", str(root), "cat-file", "-t", sync_commit],
        capture_output=True,
        text=True,
        check=False,
    )
    if cat.returncode != 0 or cat.stdout.strip() != "commit":
        return [f"{model_rel}: sync_commit {sync_commit} does not exist in git history"]
    anc = subprocess.run(  # noqa: S603 -- git resolved via shutil.which
        [git_exe, "-C", str(root), "merge-base", "--is-ancestor", sync_commit, "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    if anc.returncode != 0:
        return [f"{model_rel}: sync_commit {sync_commit} is not an ancestor of HEAD"]
    diff = subprocess.run(  # noqa: S603 -- git resolved via shutil.which
        [
            git_exe,
            "--literal-pathspecs",
            "-C",
            str(root),
            "diff",
            "--name-only",
            sync_commit,
            "--",
            *covers,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if diff.returncode != 0:
        detail = diff.stderr.strip() or f"exit code {diff.returncode}"
        return [f"{model_rel}: git diff failed for sync_commit {sync_commit}: {detail}"]
    untracked = subprocess.run(  # noqa: S603 -- git resolved via shutil.which
        [
            git_exe,
            "--literal-pathspecs",
            "-C",
            str(root),
            "ls-files",
            "--others",
            "--exclude-standard",
            "--",
            *covers,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if untracked.returncode != 0:
        detail = untracked.stderr.strip() or f"exit code {untracked.returncode}"
        return [f"{model_rel}: git ls-files failed for sync_commit {sync_commit}: {detail}"]
    drifted_list = sorted(
        {
            *diff.stdout.strip().splitlines(),
            *untracked.stdout.strip().splitlines(),
        }
    )
    if drifted_list:
        drifted = ", ".join(drifted_list)
        return [
            f"{model_rel}: covered code changed since sync_commit {sync_commit} ({drifted}) — "
            "re-verify the model (including able-to-fail mutation check) and advance sync_commit"
        ]
    return []


def _collect_dir_files(root_res: Path, entry: str, cand: Path, files: dict[str, Path]) -> None:
    for child in sorted(cand.rglob("*")):
        if child.is_symlink():
            raise ValueError(f"covered directory {entry!r} contains symlink {child.name!r}")
        if not child.is_file() or "__pycache__" in child.parts or child.suffix == ".pyc":
            continue
        child_res = child.resolve()
        if not child_res.is_relative_to(root_res):
            raise ValueError(f"covered child {child} escapes repository root")
        files[child_res.relative_to(root_res).as_posix()] = child_res


def _collect_covered_files(root: Path, covers: list[str]) -> list[tuple[str, Path]]:
    root_res = root.resolve()
    files: dict[str, Path] = {}
    for entry in sorted(set(covers)):
        raw_cand = root / entry
        if raw_cand.is_symlink():
            raise ValueError(f"covered path {entry!r} must not be a symlink")
        cand = raw_cand.resolve()
        if not cand.is_relative_to(root_res):
            raise ValueError(f"covered path {entry!r} escapes repository root")
        if cand.is_file():
            files[cand.relative_to(root_res).as_posix()] = cand
        elif cand.is_dir():
            _collect_dir_files(root_res, entry, cand, files)
    return sorted(files.items())


def compute_covers_sha256(root: Path, covers: list[str]) -> str:
    """Compute a squash-safe SHA-256 over sorted covered files (path + length + bytes)."""
    hasher = hashlib.sha256()
    for rel_posix, fpath in _collect_covered_files(root, covers):
        raw = fpath.read_bytes()
        hasher.update(f"{rel_posix}\0{len(raw)}\0".encode())
        hasher.update(raw)
        hasher.update(b"\n")
    return hasher.hexdigest()


def _check_covers_hash(root: Path, model_rel: str, expected: str, covers: list[str]) -> list[str]:
    if not _SHA256_RE.match(expected):
        return [
            f"{model_rel}: invalid covers_sha256 {expected!r} (expected 64 lowercase hex chars)"
        ]
    try:
        actual = compute_covers_sha256(root, covers)
    except ValueError as exc:
        return [f"{model_rel}: {exc}"]
    if actual != expected:
        return [
            f"{model_rel}: covered files changed (expected covers_sha256 {expected[:12]}..., "
            f"actual {actual[:12]}...) — re-verify model and update covers_sha256 via "
            "`python3 scripts/check_formal_models.py --print-hashes`"
        ]
    return []


def _verify_quint_model(
    mpath: Path, rel: str, hdrs: dict[str, str], *, require_quint: bool
) -> list[str]:
    quint_exe = shutil.which("quint")
    if not quint_exe:
        if require_quint:
            return [f"{rel}: quint executable not found on PATH (--require-quint)"]
        return []
    errors: list[str] = []
    qres = subprocess.run(  # noqa: S603 -- quint resolved via shutil.which
        [quint_exe, "typecheck", str(mpath)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if qres.returncode != 0:
        detail = (qres.stderr.strip() or qres.stdout.strip()).splitlines()[:3]
        return [f"{rel}: quint typecheck failed: {' | '.join(detail)}"]
    if "invariants" in hdrs:
        invariants = [i.strip() for i in hdrs["invariants"].split(",") if i.strip()]
        if not invariants:
            return [f"{rel}: explicit `invariants:` header is empty"]
    else:
        text = mpath.read_text(encoding="utf-8", errors="replace")
        invariants = list(
            dict.fromkeys(g1 or g2 for g1, g2 in _QUINT_INV_RE.findall(text) if (g1 or g2))
        )
        if not invariants:
            return [
                f"{rel}: no Quint invariants found (declare `val inv_*`, `AllInvariants`, "
                "`*Inv`, `invariant <name>`, or `// invariants: ...`)"
            ]
    main_mod = hdrs.get("main", "").strip()
    for inv in invariants:
        cmd = [
            quint_exe,
            "run",
            "--backend=typescript",
            "--max-samples=200",
            "--max-steps=20",
            f"--invariant={inv}",
        ]
        if main_mod:
            cmd.append(f"--main={main_mod}")
        cmd.append(str(mpath))
        rres = subprocess.run(  # noqa: S603 -- quint resolved via shutil.which
            cmd,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if rres.returncode != 0:
            lines = (rres.stderr.strip() or rres.stdout.strip()).splitlines()
            tail = " | ".join(lines[:4]) if lines else f"exit code {rres.returncode}"
            errors.append(f"{rel}: quint invariant `{inv}` failed: {tail}")
    return errors


def _parse_fsm_json(
    root: Path, rel: str, text: str, *, write_charts: bool
) -> tuple[list[str], str, str, list[str]]:
    try:
        data = json.loads(text)
    except ValueError as exc:
        return [], "", "", [f"{rel}: invalid JSON FSM spec: {exc}"]
    if not isinstance(data, dict):
        return [], "", "", [f"{rel}: FSM spec must be a JSON object"]
    raw_covers = data.get("covers")
    covers = [str(c) for c in raw_covers] if isinstance(raw_covers, list) else []
    sync_commit = str(data.get("sync_commit") or "").strip()
    covers_sha256 = str(data.get("covers_sha256") or "").strip()
    chart_rel = str(data.get("chart_file") or f"{rel[:-9]}.mmd").strip()
    root_res = root.resolve()
    chart_path = (root / chart_rel).resolve()
    allowed_dirs = tuple((root_res / d).resolve() for d in MODEL_DIRS)
    if (
        not chart_path.is_relative_to(root_res)
        or chart_path.suffix != ".mmd"
        or not any(chart_path.is_relative_to(d) for d in allowed_dirs)
    ):
        return (
            covers,
            sync_commit,
            covers_sha256,
            [f"{rel}: chart_file {chart_rel!r} must be a .mmd file under {MODEL_DIRS}"],
        )
    errs: list[str] = []
    rendered = compile_fsm_mermaid(data)
    if write_charts:
        cover_errs = _validate_covers(root, rel, covers)
        if cover_errs:
            return covers, sync_commit, covers_sha256, cover_errs
        chart_path.parent.mkdir(parents=True, exist_ok=True)
        chart_path.write_text(rendered, encoding="utf-8")
    elif not chart_path.is_file() or chart_path.read_text(encoding="utf-8") != rendered:
        errs.append(
            f"{rel}: compiled statechart {chart_rel} is missing or out of date — "
            "run `python3 scripts/check_formal_models.py --write-charts` (never hand-draw)"
        )
    return covers, sync_commit, covers_sha256, errs


def _extract_model_covers(mpath: Path, text: str) -> list[str]:
    if mpath.name.endswith(".fsm.json"):
        data = json.loads(text)
        raw_covers = data.get("covers") if isinstance(data, dict) else []
        return [str(c) for c in raw_covers] if isinstance(raw_covers, list) else []
    hdrs = _parse_headers(text)
    return [c.strip() for c in hdrs.get("covers", "").split(",") if c.strip()]


def _validate_covers(root: Path, rel: str, covers: list[str]) -> list[str]:
    if not covers:
        return [f"{rel}: missing `covers:` declaration naming guarded src/ paths"]
    code_prefixes = ("src/", "scripts/", "infra/", "tests/")
    root_res = root.resolve()
    errors: list[str] = []
    resolved_rels: list[str] = []
    for c in covers:
        cand = (root / c).resolve()
        if not cand.is_relative_to(root_res):
            errors.append(f"{rel}: covered path {c!r} escapes repository root")
        elif not cand.exists():
            errors.append(f"{rel}: covered path {c!r} does not exist")
        else:
            resolved_rels.append(cand.relative_to(root_res).as_posix())
    if errors:
        return errors
    if not any(r.startswith(code_prefixes) for r in resolved_rels):
        return [f"{rel}: `covers:` must include at least one code path under {code_prefixes}"]
    return []


def _check_one_model(
    root: Path, mpath: Path, *, write_charts: bool, require_quint: bool
) -> list[str]:
    rel = mpath.relative_to(root).as_posix()
    text = mpath.read_text(encoding="utf-8", errors="replace")
    errors: list[str] = []
    if mpath.name.endswith(".fsm.json"):
        covers, sync_commit, covers_sha256, errs = _parse_fsm_json(
            root, rel, text, write_charts=write_charts
        )
        if errs and not covers and not sync_commit and not covers_sha256:
            return errs
        errors.extend(errs)
    else:
        hdrs = _parse_headers(text)
        covers = [c.strip() for c in hdrs.get("covers", "").split(",") if c.strip()]
        sync_commit = hdrs.get("sync_commit", "")
        covers_sha256 = hdrs.get("covers_sha256", "")
        if mpath.suffix == ".tla" and not mpath.with_suffix(".cfg").is_file():
            cfg_name = mpath.with_suffix(".cfg").name
            errors.append(f"{rel}: TLA+ model requires sibling {cfg_name}")
        if mpath.suffix == ".qnt":
            errors.extend(_verify_quint_model(mpath, rel, hdrs, require_quint=require_quint))
    cover_errs = _validate_covers(root, rel, covers)
    if cover_errs:
        errors.extend(cover_errs)
        return errors
    if covers_sha256:
        errors.extend(_check_covers_hash(root, rel, covers_sha256, covers))
    elif sync_commit:
        errors.extend(_check_git_sync(root, rel, sync_commit, covers))
    else:
        errors.append(
            f"{rel}: missing `covers_sha256:` (preferred, squash-safe) "
            "or `sync_commit:` declaration"
        )
    return errors


def _discover_models(root: Path) -> list[Path]:
    return [
        p
        for dname in MODEL_DIRS
        if (mdir := root / dname).is_dir()
        for p in sorted(mdir.rglob("*"))
        if p.is_file() and any(p.name.endswith(sfx) for sfx in MODEL_SUFFIXES)
    ]


def check_models(
    root: Path, *, write_charts: bool = False, require_quint: bool = False
) -> list[str]:
    return [
        err
        for mpath in _discover_models(root)
        for err in _check_one_model(
            root, mpath, write_charts=write_charts, require_quint=require_quint
        )
    ]


def _print_hashes(root: Path) -> int:
    for mpath in _discover_models(root):
        rel = mpath.relative_to(root).as_posix()
        text = mpath.read_text(encoding="utf-8", errors="replace")
        try:
            covers = _extract_model_covers(mpath, text)
        except ValueError as exc:
            print(f"::error::{rel}: {exc}", file=sys.stderr)
            return 1
        if covers and all((root / c).exists() for c in covers):
            print(f"{rel}\t{compute_covers_sha256(root, covers)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=Path("."))
    ap.add_argument(
        "--write-charts",
        "--compile",
        dest="write_charts",
        action="store_true",
        help="Compile .fsm.json -> .mmd charts",
    )
    ap.add_argument(
        "--print-hashes",
        action="store_true",
        help="Print squash-safe covers_sha256 hashes for discovered models",
    )
    ap.add_argument(
        "--require-quint",
        action="store_true",
        help="Fail closed if .qnt models exist and quint is not on PATH",
    )
    args = ap.parse_args(argv)
    root = args.root.resolve()
    if args.print_hashes:
        return _print_hashes(root)
    errors = check_models(root, write_charts=args.write_charts, require_quint=args.require_quint)
    if errors:
        for err in errors:
            print(f"::error::{err}", file=sys.stderr)
        return 1
    print(_pass_summary(root), flush=True)
    return 0


def _pass_summary(root: Path) -> str:
    models = _discover_models(root)
    line = f"Formal models check passed: {len(models)} models"
    quint_models = sum(m.suffix == ".qnt" for m in models)
    if quint_models and not shutil.which("quint"):
        line += f"; invariants of {quint_models} .qnt models were not run (quint not on PATH)"
    return line + "."


if __name__ == "__main__":
    sys.exit(main())
