#!/usr/bin/env python3
"""Anti-drift parity gate verifying stamped pyproject.toml and .importlinter floors."""

from __future__ import annotations

import argparse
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
_RUNTIME_AGENT_RE = re.compile(r"^\s*has_runtime_agent:\s*(?:true|True)\s*(?:#.*)?$", re.MULTILINE)
_HAS_CLI_RE = re.compile(r"^\s*has_cli:\s*(?:true|True)\s*(?:#.*)?$", re.MULTILINE)
_VALID_BAN_REL_IMPORTS = frozenset({"parents", "all"})
_TID_SUPPRESSIONS = frozenset({"TID", "TID251"})


def _extract_toml_section(raw_text: str, header: str) -> str:
    """Return raw TOML text belonging to [header] and its sub-tables."""
    lines = raw_text.splitlines()
    captured: list[str] = []
    active = False
    prefix = f"{header}."
    exact = f"[{header}]"
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            name = stripped[1:-1].strip()
            active = stripped == exact or name.startswith(prefix)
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
    raw_codes = mypy_cfg.get("enable_error_code", [])
    enabled = {str(item) for item in raw_codes} if isinstance(raw_codes, list) else set()
    missing = sorted(_REQUIRED_MYPY_ERROR_CODES - enabled)
    if missing:
        return [
            "::error file=pyproject.toml::[tool.mypy] enable_error_code missing chassis baseline "
            f"codes: {', '.join(missing)} (add them back or cite '# parity-waiver: ADR-NNN')."
        ]
    return []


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
    has_cli = bool(answers_text and _HAS_CLI_RE.search(answers_text))
    has_runtime = bool(answers_text and _RUNTIME_AGENT_RE.search(answers_text))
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
