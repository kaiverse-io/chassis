#!/usr/bin/env python3
"""Anti-drift parity gate verifying stamped pyproject.toml and .importlinter floors."""

from __future__ import annotations

import argparse
import math
import pathlib
import re
import sys
import tomllib

_REQUIRED_RUFF_RULES = frozenset(
    {
        "E",
        "W",
        "F",
        "I",
        "S",
        "C901",
        "UP",
        "B",
        "N",
        "RUF",
        "PGH",
        "BLE",
        "TID",
        "ERA",
        "T20",
        "PT",
        "SIM",
        "PIE",
    }
)
_REQUIRED_MYPY_ERROR_CODES = frozenset(
    {
        "ignore-without-code",
        "redundant-expr",
        "truthy-bool",
        "truthy-iterable",
        "possibly-undefined",
        "unused-awaitable",
        "mutable-override",
        "exhaustive-match",
    }
)
_REQUIRED_BANNED_APIS = frozenset(
    {
        "os.environ",
        "os.getenv",
        "subprocess.run",
        "subprocess.Popen",
        "subprocess.call",
        "subprocess.check_output",
        "time.sleep",
        "asyncio.sleep",
        "requests",
    }
)
_REQUIRED_PROTECTED_BASE = frozenset(
    {
        "OUTCOMES.md",
        "docs/explanation/customers.md",
        "CONSTITUTION.md",
    }
)
_PY_VER_RE = re.compile(r"(\d+\.\d+)")
_WAIVER_RE = re.compile(r"#\s*parity-waiver:\s*ADR-\d+", re.IGNORECASE)
_RUNTIME_AGENT_RE = re.compile(
    r"^\s*has_runtime_agent:\s*true\s*(?:#.*)?$", re.MULTILINE | re.IGNORECASE
)
_HAS_CLI_RE = re.compile(r"^\s*has_cli:\s*true\s*(?:#.*)?$", re.MULTILINE | re.IGNORECASE)
_VALID_BAN_REL_IMPORTS = frozenset({"parents", "all"})
_TID_SUPPRESSIONS = frozenset({"TID", "TID2", "TID25", "TID251"})
_BROAD_PER_FILE_GLOBS = frozenset({"*", "**", "src/**", "src/**/*.py", "**/*.py", "*.py"})
_MYPY_STRICT_BOOLS = (
    "disallow_untyped_defs",
    "disallow_incomplete_defs",
    "check_untyped_defs",
    "no_implicit_optional",
    "warn_return_any",
)


def _strip_toml_comment(line: str) -> str:
    quote: str | None = None
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if quote == '"' and ch == "\\":
            escaped = True
            continue
        if quote is not None:
            if ch == quote:
                quote = None
            continue
        if ch in ('"', "'"):
            quote = ch
        elif ch == "#":
            return line[:idx]
    return line


def _parse_toml_header(line: str) -> str | None:
    cleaned = _strip_toml_comment(line).strip()
    if cleaned.startswith("[[") and cleaned.endswith("]]"):
        return cleaned[2:-2].strip()
    if cleaned.startswith("[") and cleaned.endswith("]"):
        return cleaned[1:-1].strip()
    return None


def _extract_toml_section(raw_text: str, header: str) -> str:
    """Return raw TOML text belonging to [header], [[header]], and sub-tables."""
    captured: list[str] = []
    active = False
    prefix = f"{header}."
    for line in raw_text.splitlines():
        name = _parse_toml_header(line)
        if name is not None:
            active = name == header or name.startswith(prefix)
            if active:
                captured.append(line)
            continue
        if active:
            captured.append(line)
    return "\n".join(captured)


def _check_mypy_codes(mypy_cfg: dict[str, object], raw_text: str) -> list[str]:
    section = _extract_toml_section(raw_text, "tool.mypy")
    if _WAIVER_RE.search(section):
        return []
    errors: list[str] = []
    raw_codes = mypy_cfg.get("enable_error_code", [])
    enabled = {str(item) for item in raw_codes} if isinstance(raw_codes, list) else set()
    missing = sorted(_REQUIRED_MYPY_ERROR_CODES - enabled)
    if missing:
        errors.append(
            "::error file=pyproject.toml::[tool.mypy] enable_error_code missing chassis baseline "
            f"codes: {', '.join(missing)} (add them back or cite '# parity-waiver: ADR-NNN')."
        )
    for key in _MYPY_STRICT_BOOLS:
        if mypy_cfg.get(key) is False:
            errors.append(
                f"::error file=pyproject.toml::[tool.mypy] {key} = false weakens strict = true "
                "(remove or cite '# parity-waiver: ADR-NNN')."
            )
    overrides = mypy_cfg.get("overrides", [])
    if isinstance(overrides, list):
        for entry in overrides:
            if isinstance(entry, dict) and entry.get("ignore_errors") is True:
                mod = entry.get("module", "<unknown>")
                errors.append(
                    f"::error file=pyproject.toml::[[tool.mypy.overrides]] ignores errors for "
                    f"{mod!r} (remove or cite '# parity-waiver: ADR-NNN')."
                )
    return errors


def _check_tidy_imports(ruff_cfg: dict[str, object], raw_text: str) -> list[str]:
    section = _extract_toml_section(raw_text, "tool.ruff.lint.flake8-tidy-imports")
    if _WAIVER_RE.search(section):
        return []
    errors: list[str] = []
    lint_cfg = ruff_cfg.get("lint", {})
    lint_dict = lint_cfg if isinstance(lint_cfg, dict) else {}
    ignored_raw = lint_dict.get("ignore", [])
    ignored = {str(item) for item in ignored_raw} if isinstance(ignored_raw, list) else set()
    suppressed = sorted(_TID_SUPPRESSIONS & ignored)
    if suppressed:
        errors.append(
            "::error file=pyproject.toml::[tool.ruff.lint] ignore disables banned-api "
            f"enforcement ({', '.join(suppressed)}) — remove or cite '# parity-waiver: ADR-NNN'."
        )
    pfi = lint_dict.get("per-file-ignores", {})
    if isinstance(pfi, dict):
        for pat, rules in pfi.items():
            if str(pat) in _BROAD_PER_FILE_GLOBS and isinstance(rules, list):
                bad = sorted(_TID_SUPPRESSIONS & {str(r) for r in rules})
                if bad:
                    errors.append(
                        f"::error file=pyproject.toml::[tool.ruff.lint.per-file-ignores] "
                        f"{pat!r} broadly disables banned-api ({', '.join(bad)})."
                    )
    tidy = lint_dict.get("flake8-tidy-imports", {})
    if not isinstance(tidy, dict):
        tidy = {}
    if tidy.get("ban-relative-imports") not in _VALID_BAN_REL_IMPORTS:
        errors.append(
            "::error file=pyproject.toml::[tool.ruff.lint.flake8-tidy-imports] "
            "ban-relative-imports must be 'parents' or 'all' (or cite '# parity-waiver: ADR-NNN')."
        )
    banned = tidy.get("banned-api", {})
    present = set(banned.keys()) if isinstance(banned, dict) else set()
    missing = sorted(_REQUIRED_BANNED_APIS - present)
    if missing:
        errors.append(
            "::error file=pyproject.toml::[tool.ruff.lint.flake8-tidy-imports.banned-api] "
            f"missing baseline keys: {', '.join(missing)} "
            "(add them back or cite '# parity-waiver: ADR-NNN')."
        )
    return errors


def _check_mutation_floor(data: dict[str, object], raw_text: str) -> list[str]:
    project = data.get("project", {})
    pkg = (
        str(project.get("name", "")).strip().replace("-", "_") if isinstance(project, dict) else ""
    )
    if not pkg:
        return []
    section = _extract_toml_section(raw_text, f"tool.{pkg}.anti_slop")
    if _WAIVER_RE.search(section):
        return []
    tool = data.get("tool", {})
    pkg_cfg = tool.get(pkg, {}) if isinstance(tool, dict) else {}
    anti_slop = pkg_cfg.get("anti_slop") if isinstance(pkg_cfg, dict) else None
    if not isinstance(anti_slop, dict) or "min_diff_mutation_score" not in anti_slop:
        return []
    raw = anti_slop["min_diff_mutation_score"]
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return [
            f"::error file=pyproject.toml::[tool.{pkg}.anti_slop] "
            f"min_diff_mutation_score must be a number in [0.75, 1.0] (got {raw!r})."
        ]
    val = float(raw)
    if not math.isfinite(val) or val < 0.75 or val > 1.0:
        return [
            f"::error file=pyproject.toml::[tool.{pkg}.anti_slop] "
            f"min_diff_mutation_score ({raw!r}) below chassis floor 0.75 "
            "(raise it or cite '# parity-waiver: ADR-NNN')."
        ]
    return []


def _check_agent_cli(root: pathlib.Path, data: dict[str, object], raw_text: str) -> list[str]:
    project = data.get("project", {})
    pkg = (
        str(project.get("name", "")).strip().replace("-", "_") if isinstance(project, dict) else ""
    )
    if not pkg:
        return []
    answers = root / ".copier-answers.yml"
    answers_text = (
        answers.read_text(encoding="utf-8", errors="replace") if answers.is_file() else ""
    )
    has_cli = bool(
        (answers_text and _HAS_CLI_RE.search(answers_text))
        or (root / "src" / pkg / "agent_cli").is_dir()
    )
    has_runtime = bool(
        (answers_text and _RUNTIME_AGENT_RE.search(answers_text))
        or (root / "src" / pkg / "agent_contract").is_dir()
    )
    tool = data.get("tool", {})
    pkg_cfg = tool.get(pkg, {}) if isinstance(tool, dict) else {}
    cli_cfg = pkg_cfg.get("agent_cli") if isinstance(pkg_cfg, dict) else None
    if not isinstance(cli_cfg, dict):
        if has_cli:
            return [
                f"::error file=pyproject.toml::missing [tool.{pkg}.agent_cli] table "
                "(required when has_cli=true)."
            ]
        return []
    section = _extract_toml_section(raw_text, f"tool.{pkg}.agent_cli")
    if _WAIVER_RE.search(section):
        return []
    required = set(_REQUIRED_PROTECTED_BASE)
    if has_runtime:
        required.update({"prompts", f"src/{pkg}/agent_contract"})
    raw_paths = cli_cfg.get("protected_paths", [])
    present = {str(item) for item in raw_paths} if isinstance(raw_paths, list) else set()
    missing = sorted(required - present)
    if missing:
        return [
            f"::error file=pyproject.toml::[tool.{pkg}.agent_cli] protected_paths missing: "
            f"{', '.join(missing)} (add them back or cite '# parity-waiver: ADR-NNN')."
        ]
    return []


def _check_py_versions(
    data: dict[str, object], ruff_cfg: dict[str, object], mypy_cfg: dict[str, object]
) -> list[str]:
    project = data.get("project", {})
    req_py = str(project.get("requires-python", "")) if isinstance(project, dict) else ""
    req_m = _PY_VER_RE.search(req_py)
    if not req_m:
        return []
    errors: list[str] = []
    major_minor = req_m.group(1)
    mypy_py = str(mypy_cfg.get("python_version", ""))
    if mypy_py and mypy_py != major_minor:
        errors.append(
            f"::error file=pyproject.toml::mypy python_version ({mypy_py}) != "
            f"requires-python ({major_minor})."
        )
    ruff_target = str(ruff_cfg.get("target-version", "")).lstrip("py")
    expected_ruff = major_minor.replace(".", "")
    if ruff_target and ruff_target != expected_ruff:
        errors.append(
            f"::error file=pyproject.toml::ruff target-version (py{ruff_target}) != "
            f"requires-python (py{expected_ruff})."
        )
    return errors


def _check_pyproject(root: pathlib.Path) -> list[str]:
    pp = root / "pyproject.toml"
    if not pp.is_file():
        return []
    raw_text = pp.read_text(encoding="utf-8")
    data = tomllib.loads(raw_text)
    tool = data.get("tool", {})
    ruff_cfg = tool.get("ruff", {}) if isinstance(tool, dict) else {}
    mypy_cfg = tool.get("mypy", {}) if isinstance(tool, dict) else {}
    lint_cfg = ruff_cfg.get("lint", {}) if isinstance(ruff_cfg, dict) else {}
    select_raw = lint_cfg.get("select", []) if isinstance(lint_cfg, dict) else []
    selected = {str(item) for item in select_raw} if isinstance(select_raw, list) else set()
    errors: list[str] = []
    missing_ruff = sorted(_REQUIRED_RUFF_RULES - selected)
    if missing_ruff:
        errors.append(
            "::error file=pyproject.toml::ruff lint.select dropped chassis baseline rules: "
            f"{', '.join(missing_ruff)} — reconcile during copier update."
        )
    for key in ("strict", "warn_unreachable", "warn_unused_ignores"):
        if mypy_cfg.get(key) is not True:
            errors.append(
                f"::error file=pyproject.toml::[tool.mypy] {key} must be true (anti-drift floor)."
            )
    errors.extend(_check_mypy_codes(mypy_cfg, raw_text))
    errors.extend(_check_tidy_imports(ruff_cfg, raw_text))
    errors.extend(_check_mutation_floor(data, raw_text))
    errors.extend(_check_agent_cli(root, data, raw_text))
    errors.extend(_check_py_versions(data, ruff_cfg, mypy_cfg))
    return errors


def _check_importlinter(root: pathlib.Path) -> list[str]:
    il = root / ".importlinter"
    if not il.is_file():
        return []
    text = il.read_text(encoding="utf-8", errors="replace")
    if _WAIVER_RE.search(text):
        return []
    if "exclude_type_checking_imports = False" not in text:
        return [
            "::error file=.importlinter::missing 'exclude_type_checking_imports = False' "
            "(add it back or cite '# parity-waiver: ADR-NNN')."
        ]
    return []


def check_parity(root: pathlib.Path) -> list[str]:
    return [*_check_pyproject(root), *_check_importlinter(root)]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=pathlib.Path, default=pathlib.Path("."))
    args = ap.parse_args(argv)
    errors = check_parity(args.root.resolve())
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print("Chassis parity gate passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
