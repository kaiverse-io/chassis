#!/usr/bin/env bash
# Fast (--skip-tasks, zero extra uv sync) Copier option matrix, validator negative checks,
# multi-flag `all_on` combination check, and `scripts/check_doc_truth.py` truthfulness check:
# 1. `all_on` stamp: all 9 boolean opt-ins = true, license=MIT, author_email="", python_version=3.13,
#    coverage_fail_under=80, derived python_package_name from "Demo Service" -> demo_service.
#    Verifies valid TOML, JSON, JSONC (.devcontainer/devcontainer.json), YAML (all 6 workflows),
#    Python ASTs, check_anti_slop.py, check_mcp_and_skills.py, check_doc_truth.py, MIT LICENSE
#    (no leading blank line), .importlinter `(agent_contract) : (agent_cli)` independent sibling
#    separator, and empty `author_email` handling in pyproject.toml.
# 2. Pure default `Apache-2.0` stamp: verifies Apache-2.0 LICENSE (no leading blank line) and SPDX
#    string in pyproject.toml, absence of `/var/run/docker.sock` and `pnpm-cache` by default, and
#    check_doc_truth.py pass.
# 3. `copier.yml` validator negative tests: rejects invalid python_package_name (`Bad-Name`,
#    `acme__bad`, `acme_`), invalid python_version (`3.10`), invalid coverage_fail_under (`101`),
#    and invalid codeowners_handle (`@alice`).
# 4. `check_doc_truth.py` negative tests: rejects fake backticked path (`scripts/nonexistent_fake_gate.py`)
#    and broken AGENTS.md section reference in README.md.
set -euo pipefail

repo_root="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
tmpdir="${1:-}"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
export HOME="$work/home"
mkdir -p "$HOME"

resolve_yaml_python() {
  local cand
  for cand in \
    "${tmpdir}/.venv/bin/python" \
    "$(dirname "$(realpath "$(command -v copier 2>/dev/null || echo /nonexistent)" 2>/dev/null || echo /nonexistent)")/python" \
    "$(head -n1 "$(command -v copier 2>/dev/null || echo /nonexistent)" 2>/dev/null | sed 's/^#!//' | awk '{print $1}')" \
    "python3"; do
    if [ -n "$cand" ] && [ -x "$cand" ] && "$cand" -c "import yaml" 2>/dev/null; then
      printf '%s\n' "$cand"
      return 0
    fi
  done
  if command -v uv >/dev/null 2>&1; then
    printf '%s\n' "uv run --with pyyaml python3"
    return 0
  fi
  echo "FAIL: no Python interpreter with PyYAML available" >&2
  return 1
}

yaml_py="$(resolve_yaml_python)"

# ── 1. All 9 opt-in boolean flags enabled simultaneously + MIT + empty email + py3.13 + derived pkg ─
all_on="$work/all_on"
copier copy "$repo_root" "$all_on" --vcs-ref=HEAD --defaults --skip-tasks --trust \
  --data "project_name=Demo Service" \
  --data "description=All 9 opt-in flags enabled simultaneously" \
  --data "python_version=3.13" \
  --data "coverage_fail_under=80" \
  --data "include_ts=true" \
  --data "include_iac=true" \
  --data "enable_docker_outside_of_docker=true" \
  --data "enable_agent_firewall=true" \
  --data "include_docs_drafter=true" \
  --data "include_likec4=true" \
  --data "enable_release_automation=true" \
  --data "has_runtime_agent=true" \
  --data "has_cli=true" \
  --data "has_adlc_dispatch=true" \
  --data "author_name=Demo Author" \
  --data "author_email=" \
  --data "github_owner=acme-org" \
  --data "codeowners_handle=acme-org/platform" \
  --data "license=MIT" \
  --overwrite --quiet >/dev/null

# shellcheck disable=SC2086
$yaml_py - "$all_on" <<'PY'
import ast
import json
import os
import pathlib
import re
import sys
import tomllib

import yaml

root = pathlib.Path(sys.argv[1])


def strip_jsonc(text: str) -> str:
    out: list[str] = []
    i, n, in_str, esc = 0, len(text), False, False
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            i += 1
        elif ch == '"':
            in_str = True
            out.append(ch)
            i += 1
        elif ch == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] != "\n":
                i += 1
        elif ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


# Derived python_package_name from "Demo Service" -> "demo_service"
answers = yaml.safe_load((root / ".copier-answers.yml").read_text(encoding="utf-8"))
assert answers["python_package_name"] == "demo_service", answers
for retired_flag in ("install_ai_coach", "include_ub_mode", "include_security_audit"):
    assert retired_flag not in answers, f"retired flag {retired_flag} still in .copier-answers.yml"

# MIT LICENSE with no leading blank line
lic_lines = (root / "LICENSE").read_text(encoding="utf-8").splitlines()
assert lic_lines and lic_lines[0] == "MIT License", f"MIT LICENSE has unexpected first line: {lic_lines[:2]!r}"

# pyproject.toml: MIT SPDX string, py3.13 settings, coverage 80, empty author_email omitted
pyproj = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
assert pyproj["project"]["name"] == "demo_service"
assert pyproj["project"]["license"] == "MIT", pyproj["project"]["license"]
assert pyproj["project"]["requires-python"] == ">=3.13", pyproj["project"]["requires-python"]
assert pyproj["project"]["authors"] == [{"name": "Demo Author"}], pyproj["project"]["authors"]
assert pyproj["tool"]["ruff"]["target-version"] == "py313"
assert pyproj["tool"]["mypy"]["python_version"] == "3.13"
assert pyproj["tool"]["coverage"]["report"]["fail_under"] == 80

# Dockerfile & ci.yaml carry python_version=3.13
dockerfile = (root / ".devcontainer" / "Dockerfile").read_text(encoding="utf-8")
assert "python:3.13-slim-bookworm" in dockerfile, "Dockerfile did not render python_version=3.13"

# .importlinter uses independent sibling separator `(agent_contract) : (agent_cli)`
il_txt = (root / ".importlinter").read_text(encoding="utf-8")
assert "(agent_contract) : (agent_cli)" in il_txt, f"expected '(agent_contract) : (agent_cli)' in .importlinter:\n{il_txt}"
assert "(agent_contract) | (agent_cli)" not in il_txt, ".importlinter still uses non-independent '|' sibling union"

# devcontainer.json (JSONC) & docker-compose.yml: secret-free + TS + docker-socket-proxy + firewall
dc_json = json.loads(strip_jsonc((root / ".devcontainer" / "devcontainer.json").read_text(encoding="utf-8")))
exts = dc_json["customizations"]["vscode"]["extensions"]
assert "dbaeumer.vscode-eslint" in exts and "esbenp.prettier-vscode" in exts, exts
assert "mounts" not in dc_json, f"unexpected host mounts in devcontainer.json: {dc_json.get('mounts')}"
assert "initializeCommand" not in dc_json, "POSIX initializeCommand must not be present"
assert "postStartCommand" in dc_json and "init-firewall.sh" in dc_json["postStartCommand"], dc_json

compose = yaml.safe_load((root / ".devcontainer" / "docker-compose.yml").read_text(encoding="utf-8"))
assert "pnpm-cache" in (compose.get("volumes") or {}), compose
assert "docker-proxy" in (compose.get("services") or {}), compose
assert compose["services"]["docker-proxy"]["environment"]["POST"] == 0, compose["services"]["docker-proxy"]
assert "NET_ADMIN" in (compose["services"]["app"].get("cap_add") or []), compose["services"]["app"]

# All 6 workflows present and valid YAML; all TOML/JSON/YAML/Python files parse cleanly
wfs = sorted((root / ".github" / "workflows").glob("*.y*ml"))
assert [w.name for w in wfs] == [
    "adlc-dispatch.yaml",
    "adlc-gate.yaml",
    "ci.yaml",
    "product-gate.yaml",
    "release-please.yaml",
    "runtime-image.yaml",
], [w.name for w in wfs]

for dirpath, dirnames, filenames in os.walk(root):
    if ".git" in dirnames:
        dirnames.remove(".git")
    for fn in sorted(filenames):
        fp = pathlib.Path(dirpath) / fn
        rel = fp.relative_to(root).as_posix()
        assert not fn.endswith(".jinja"), f"unrendered .jinja filename: {rel}"
        assert fn not in {".md", ".yaml", ".yml", ".json", ".py", ".toml"}, f"leaked empty-stem dotfile: {rel}"
        if fp.is_symlink():
            assert fp.exists(), f"dangling symlink: {rel}"
            continue
        txt = fp.read_text(encoding="utf-8", errors="replace")
        assert "{%" not in txt, f"unrendered Jinja block tag in {rel}"
        if rel.endswith(".toml"):
            tomllib.loads(txt)
        elif rel.endswith(".json"):
            json.loads(strip_jsonc(txt) if rel == ".devcontainer/devcontainer.json" else txt)
        elif rel.endswith((".yaml", ".yml")):
            parsed = yaml.safe_load(txt)
            assert parsed is not None, f"{rel} parsed to empty YAML"
        elif rel.endswith(".py"):
            ast.parse(txt, filename=rel)
PY

test -f "$all_on/scripts/check_doc_truth.py" || {
  echo "FAIL: scripts/check_doc_truth.py not stamped in all_on project"
  exit 1
}
(
  cd "$all_on"
  python3 scripts/check_anti_slop.py
  python3 scripts/check_mcp_and_skills.py
  python3 scripts/check_doc_truth.py
  just _ci-file-size
  just _ci-gate-integrity
  just _ci-agents-size
  just _ci-skills
  just _ci-outcomes
  just _ci-memory
  just _ci-rule-enforcers
  just _ci-feature-map
  just _ci-faq-claims
  just ci-arch
) >/dev/null || {
  echo "FAIL: deterministic static gates failed on all_on combination stamp"
  exit 1
}

# ── 2. Pure default Apache-2.0 stamp (no license/email overrides, no docker.sock) ──────────────
def_apache="$work/default_apache"
copier copy "$repo_root" "$def_apache" --vcs-ref=HEAD --defaults --skip-tasks --trust \
  --data "project_name=Apache Default-Pkg" \
  --data "description=Default Apache-2.0 and zero docker.sock check" \
  --data "author_name=Apache Maintainer" \
  --data "github_owner=apache-org" \
  --overwrite --quiet >/dev/null

python3 - "$def_apache" <<'PY'
import pathlib
import tomllib

root = pathlib.Path(__import__("sys").argv[1])
lic_lines = (root / "LICENSE").read_text(encoding="utf-8").splitlines()
assert lic_lines and "Apache License" in lic_lines[0], f"Apache-2.0 LICENSE unexpected first line: {lic_lines[:2]!r}"

pyproj = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
assert pyproj["project"]["name"] == "apache_default_pkg", pyproj["project"]["name"]
assert pyproj["project"]["license"] == "Apache-2.0", pyproj["project"]["license"]
assert pyproj["project"]["authors"] == [{"name": "Apache Maintainer"}], pyproj["project"]["authors"]

for rel in (".devcontainer/devcontainer.json", ".devcontainer/docker-compose.yml"):
    txt = (root / rel).read_text(encoding="utf-8")
    assert "docker.sock" not in txt, f"default stamp leaked docker.sock in {rel}"
    assert "pnpm-cache" not in txt, f"default stamp leaked pnpm-cache in {rel}"
    for leak in (".ssh", ".config/gh", ".claude", "NET_ADMIN", "$HOME"):
        assert leak not in txt, f"default stamp leaked {leak!r} in {rel}"
PY

(
  cd "$def_apache"
  python3 scripts/check_anti_slop.py
  python3 scripts/check_mcp_and_skills.py
  python3 scripts/check_doc_truth.py
) >/dev/null || {
  echo "FAIL: deterministic gates failed on pure default Apache-2.0 stamp"
  exit 1
}

# ── 3. `copier.yml` validator negative checks ──────────────────────────────────────────────────
expect_copier_reject() {
  local label="$1"
  shift
  local bad_dest="$work/bad_${RANDOM}_${RANDOM}"
  if copier copy "$repo_root" "$bad_dest" --vcs-ref=HEAD --defaults --skip-tasks --trust \
    --data "project_name=ValidProject" \
    --data "description=Validator rejection test" \
    --data "author_name=Test" \
    --data "github_owner=acme-org" \
    "$@" --overwrite --quiet >/dev/null 2>&1; then
    echo "FAIL: copier.yml validator accepted invalid input [$label]"
    exit 1
  fi
}

expect_copier_reject "python_package_name=Bad-Name" --data "python_package_name=Bad-Name"
expect_copier_reject "python_package_name=acme__bad" --data "python_package_name=acme__bad"
expect_copier_reject "python_package_name=acme_" --data "python_package_name=acme_"
expect_copier_reject "python_version=3.10" --data "python_version=3.10"
expect_copier_reject "coverage_fail_under=101" --data "coverage_fail_under=101"
expect_copier_reject "codeowners_handle=@alice" --data "codeowners_handle=@alice"

# ── 4. `check_doc_truth.py` negative injection checks ──────────────────────────────────────────
bad_path_dir="$work/bad_doc_path"
cp -a "$def_apache/." "$bad_path_dir/"
printf '\nSee `scripts/nonexistent_fake_gate.py` for details.\n' >> "$bad_path_dir/README.md"
if (cd "$bad_path_dir" && python3 scripts/check_doc_truth.py >/dev/null 2>&1); then
  echo "FAIL: check_doc_truth.py accepted nonexistent backticked path scripts/nonexistent_fake_gate.py"
  exit 1
fi

bad_sec_dir="$work/bad_doc_section"
cp -a "$def_apache/." "$bad_sec_dir/"
printf '\nSee `AGENTS.md` "Nonexistent Imaginary Section" for rules.\n' >> "$bad_sec_dir/README.md"
if (cd "$bad_sec_dir" && python3 scripts/check_doc_truth.py >/dev/null 2>&1); then
  echo "FAIL: check_doc_truth.py accepted broken AGENTS.md section reference"
  exit 1
fi

bad_src_dir="$work/bad_doc_src"
cp -a "$def_apache/." "$bad_src_dir/"
printf '\nSee `src/nonexistent.py` for details.\n' >> "$bad_src_dir/README.md"
if (cd "$bad_src_dir" && python3 scripts/check_doc_truth.py >/dev/null 2>&1); then
  echo "FAIL: check_doc_truth.py accepted nonexistent src/nonexistent.py backtick path"
  exit 1
fi

good_tbl_dir="$work/good_doc_table"
cp -a "$def_apache/." "$good_tbl_dir/"
printf '\n| Metric | Value |\n|---|---|\n| `custom_snake_metric` | 42 |\n' >> "$good_tbl_dir/README.md"
(cd "$good_tbl_dir" && python3 scripts/check_doc_truth.py >/dev/null) || {
  echo "FAIL: check_doc_truth.py falsely flagged non-Copier snake_case table"
  exit 1
}

echo "ok: all-options combination matrix, Apache-2.0/MIT defaults, Copier validators, and check_doc_truth.py verified"
