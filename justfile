# chassis — task runner
# https://just.systems

default:
    @just --list

# ── Acceptance test ──────────────────────────────────────────────────────────

# Stamp throwaway projects and verify `tests/checks/*.sh` + `just ci` are green.
# --trust: copier 9.x refuses to run copier.yml's _tasks (git init/uv sync/pre-commit
# install) without it. Safe here — this is our own template, not a third-party one.
# --vcs-ref=HEAD: without it, copier silently pins to the latest git *tag* on a local
# path source, not the current commit.
accept:
    #!/usr/bin/env bash
    set -euo pipefail
    tmpdirs=()
    cleanup() {
        if [ "${#tmpdirs[@]}" -gt 0 ]; then
            rm -rf "${tmpdirs[@]}"
        fi
    }
    trap cleanup EXIT

    new_tmpdir() {
        local d
        d="$(mktemp -d)"
        tmpdirs+=("$d")
        printf '%s\n' "$d"
    }

    tmpdir="$(new_tmpdir)"
    echo "Stamping default test project at $tmpdir …"
    copier copy . "$tmpdir" --vcs-ref=HEAD --defaults --trust \
        --data "project_name=TestProject" \
        --data "python_package_name=test_project" \
        --data "description=Chassis acceptance test" \
        --data "author_name=Test" \
        --data "author_email=test@example.com" \
        --data "github_owner=kaiverse-io" \
        --data "license=Proprietary" \
        --overwrite --quiet
    test -f "$tmpdir/.copier-answers.yml" || {
        echo "FAIL: .copier-answers.yml was not generated — copier update would be broken for every stamped project"
        exit 1
    }
    echo "Running tests/checks/ against the stamped project …"
    failed=()
    for check in tests/checks/*.sh; do
        if ! bash "$check" "$tmpdir"; then
            failed+=("$check")
        fi
    done
    if [ "${#failed[@]}" -gt 0 ]; then
        echo "FAILED CHECKS (${#failed[@]}):"
        printf '  - %s\n' "${failed[@]}"
        exit 1
    fi
    echo "All tests/checks/ passed."

    # Default coverage floor must stamp as 0 in BOTH enforcement sites (keep in sync).
    grep -q -- '--cov-fail-under=0' "$tmpdir/justfile" || {
        echo "FAIL: default stamp missing --cov-fail-under=0 in justfile ci-test"
        exit 1
    }
    grep -qE '^fail_under = 0$' "$tmpdir/pyproject.toml" || {
        echo "FAIL: default stamp missing fail_under = 0 in [tool.coverage.report]"
        exit 1
    }
    grep -q 'coverage_fail_under: 0' "$tmpdir/.copier-answers.yml" || {
        echo "FAIL: .copier-answers.yml missing coverage_fail_under: 0"
        exit 1
    }

    # Parameterization: a non-default floor must render into both sites (--skip-tasks: static stamp check only).
    tmpdir_floor="$(new_tmpdir)"
    copier copy . "$tmpdir_floor" --vcs-ref=HEAD --defaults --skip-tasks --trust \
        --data "project_name=FloorProject" \
        --data "python_package_name=floor_project" \
        --data "description=Coverage floor stamp check" \
        --data "author_name=Test" \
        --data "author_email=test@example.com" \
        --data "github_owner=kaiverse-io" \
        --data "license=Proprietary" \
        --data "coverage_fail_under=80" \
        --overwrite --quiet
    grep -q -- '--cov-fail-under=80' "$tmpdir_floor/justfile" || {
        echo "FAIL: coverage_fail_under=80 did not render into --cov-fail-under in justfile"
        exit 1
    }
    grep -qE '^fail_under = 80$' "$tmpdir_floor/pyproject.toml" || {
        echo "FAIL: coverage_fail_under=80 did not render into fail_under"
        exit 1
    }
    rm -rf "$tmpdir_floor"

    # enable_release_automation=true (--skip-tasks: static file/pin assertions).
    tmpdir_release="$(new_tmpdir)"
    copier copy . "$tmpdir_release" --vcs-ref=HEAD --defaults --skip-tasks --trust \
        --data "project_name=ReleaseProject" \
        --data "python_package_name=release_project" \
        --data "description=Release automation stamp check" \
        --data "author_name=Test" \
        --data "author_email=test@example.com" \
        --data "github_owner=kaiverse-io" \
        --data "license=Proprietary" \
        --data "enable_release_automation=true" \
        --overwrite --quiet
    test -f "$tmpdir_release/.github/workflows/release-please.yaml" || {
        echo "FAIL: enable_release_automation=true did not stamp .github/workflows/release-please.yaml"
        exit 1
    }
    for release_workflow in "$tmpdir_release/.github/workflows/release-please.yaml" .github/workflows/release-please.yml; do
        ! grep -qE '^[[:space:]]*release-type:' "$release_workflow" || {
            echo "FAIL: $release_workflow sets release-type, so the action ignores release-please-config.json"
            exit 1
        }
    done
    grep -q 'googleapis/release-please-action@45996ed1f6d02564a971a2fa1b5860e934307cf7' "$tmpdir_release/.github/workflows/release-please.yaml" || {
        echo "FAIL: release-please.yaml not SHA-pinned to googleapis/release-please-action v5"
        exit 1
    }
    test -f "$tmpdir_release/release-please-config.json" || {
        echo "FAIL: enable_release_automation=true did not stamp release-please-config.json"
        exit 1
    }
    grep -q '"release-type": "python"' "$tmpdir_release/release-please-config.json" || {
        echo "FAIL: release-please-config.json missing release-type: python"
        exit 1
    }
    grep -qF "@.name.value=='release-project'" "$tmpdir_release/release-please-config.json" || {
        echo "FAIL: release-please-config.json does not target the project's normalized name in uv.lock"
        exit 1
    }
    test -f "$tmpdir_release/.release-please-manifest.json" || {
        echo "FAIL: enable_release_automation=true did not stamp .release-please-manifest.json"
        exit 1
    }
    grep -q '"\.": "0\.1\.0"' "$tmpdir_release/.release-please-manifest.json" || {
        echo "FAIL: .release-please-manifest.json not seeded at 0.1.0"
        exit 1
    }
    rm -rf "$tmpdir_release"

    # include_iac=true (--skip-tasks: _ci-gate-integrity and ci-infra use stdlib python + IaC CLI binaries, no .venv).
    tmpdir_iac="$(new_tmpdir)"
    copier copy . "$tmpdir_iac" --vcs-ref=HEAD --defaults --skip-tasks --trust \
        --data "project_name=IacProject" \
        --data "python_package_name=iac_project" \
        --data "description=IaC gate stamp check" \
        --data "author_name=Test" \
        --data "author_email=test@example.com" \
        --data "github_owner=kaiverse-io" \
        --data "license=Proprietary" \
        --data "include_iac=true" \
        --overwrite --quiet
    for p in .tflint.hcl .opengrep/rules/iac-safety.yaml infra/policy/base.rego infra/policy/base_test.rego; do
        test -f "$tmpdir_iac/$p" || {
            echo "FAIL: include_iac=true did not stamp $p"
            exit 1
        }
    done
    grep -q 'ci-infra' "$tmpdir_iac/justfile" || {
        echo "FAIL: include_iac=true missing ci-infra in justfile"
        exit 1
    }
    grep -q 'run: just ci-infra' "$tmpdir_iac/.github/workflows/ci.yaml" || {
        echo "FAIL: include_iac=true missing ci-infra in .github/workflows/ci.yaml"
        exit 1
    }
    (cd "$tmpdir_iac" && just _ci-gate-integrity && just ci-infra) || {
        echo "FAIL: include_iac=true failed _ci-gate-integrity or ci-infra"
        exit 1
    }
    rm -rf "$tmpdir_iac"

    # Combined Plane-2 Python packages (`has_runtime_agent=true` + `has_cli=true`): one full `uv sync`
    # stamp verifying both `agent_contract` and `agent_cli` together under full `just ci`
    # (strict mypy, import-linter sibling separation, opengrep, ci-arch, ci-docs, and pytest --cov).
    tmpdir_combo="$(new_tmpdir)"
    copier copy . "$tmpdir_combo" --vcs-ref=HEAD --defaults --trust \
        --data "project_name=AgentCliProject" \
        --data "python_package_name=agent_cli_project" \
        --data "description=Combined runtime-agent and agent-CLI contract stamp check" \
        --data "author_name=Test" \
        --data "author_email=test@example.com" \
        --data "github_owner=kaiverse-io" \
        --data "license=Proprietary" \
        --data "has_runtime_agent=true" \
        --data "has_cli=true" \
        --overwrite --quiet
    (cd "$tmpdir_combo" && just ci) || {
        echo "FAIL: combined has_runtime_agent=true + has_cli=true stamp failed just ci"
        exit 1
    }
    rm -rf "$tmpdir_combo"

    echo "Running just ci in default stamped project …"
    (cd "$tmpdir" && just ci)
    rm -rf "$tmpdir"
    echo "Acceptance test PASSED"

# ── Chassis CI (dogfoods its own gates) ──────────────────────────────────────

ci: ci-lint ci-secrets

# Fast (<1s, 0% sustained CPU) local deterministic preflight matching stamped projects.
preflight:
    @python3 scripts/check_doc_truth.py
    @python3 scripts/check_mcp_and_skills.py
    @python3 template/scripts/check_anti_slop.py --root . AGENTS.md scripts/*.py template/scripts/*.py template/.agents/skills/dev-coach/scripts/collect_signals.py
    @just _ci-outcomes
    @just _ci-dry
    @just _ci-file-size
    @just _ci-agents-size
    @just _ci-skills
    @just _ci-docs-arch
    @just _ci-rule-enforcers
    @just _ci-gate-integrity
    @just _ci-commits

ci-secrets:
    gitleaks detect --source . --redact --verbose
    opengrep scan --config template/.opengrep/rules/ . --error --severity ERROR

ci-lint:
    #!/usr/bin/env bash
    set -euo pipefail

    resolve_lint_py() {
        local copier_bin shebang_py real_py
        copier_bin="$(command -v copier 2>/dev/null || true)"
        if [ -n "$copier_bin" ]; then
            shebang_py="$(head -n1 "$copier_bin" 2>/dev/null | sed 's/^#!//' | awk '{print $1}')"
            if [ -n "$shebang_py" ] && [ -x "$shebang_py" ] && "$shebang_py" -c "import jinja2, yaml" 2>/dev/null; then
                printf '%s\n' "$shebang_py"
                return 0
            fi
            real_py="$(dirname "$(realpath "$copier_bin" 2>/dev/null || echo /nonexistent)")/python"
            if [ -x "$real_py" ] && "$real_py" -c "import jinja2, yaml" 2>/dev/null; then
                printf '%s\n' "$real_py"
                return 0
            fi
        fi
        if python3 -c "import jinja2, yaml" 2>/dev/null; then
            printf '%s\n' "python3"
            return 0
        fi
        if command -v uv >/dev/null 2>&1; then
            printf '%s\n' "uv run --with jinja2 --with pyyaml python3"
            return 0
        fi
        echo "FAIL: no Python interpreter with jinja2 and PyYAML found (install copier or uv)" >&2
        return 1
    }

    LINT_PY="$(resolve_lint_py)"
    # shellcheck disable=SC2086
    $LINT_PY - <<'PY'
    import pathlib
    import re
    import subprocess
    import sys

    import jinja2
    import yaml

    print("Chassis lint: checking copier.yml, Jinja templates, and memory frontmatter (fail-closed) …")
    errors: list[str] = []

    try:
        copier_cfg = yaml.safe_load(pathlib.Path("copier.yml").read_text(encoding="utf-8"))
        if not isinstance(copier_cfg, dict):
            errors.append("copier.yml: did not parse to a YAML mapping")
    except Exception as exc:
        errors.append(f"copier.yml: invalid YAML: {exc}")

    env = jinja2.Environment()
    jinja_files = sorted(pathlib.Path("template").rglob("*.jinja"))
    if not jinja_files:
        errors.append("template/: zero *.jinja files discovered")
    for f in jinja_files:
        try:
            env.parse(f.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"{f}: {exc}")

    mem_dir = pathlib.Path(".agents/memory")
    index_file = mem_dir / "MEMORY.md"
    index_txt = index_file.read_text(encoding="utf-8") if index_file.is_file() else ""
    for mf in sorted(mem_dir.glob("*.md")):
        if mf.name == "MEMORY.md":
            continue
        if mf.name not in index_txt:
            errors.append(f"{mf}: not indexed in .agents/memory/MEMORY.md")
        mtxt = mf.read_text(encoding="utf-8")
        if not mtxt.startswith("---\n"):
            errors.append(f"{mf}: missing YAML frontmatter (must start with ---)")
        else:
            end = mtxt.find("\n---\n", 4)
            if end == -1:
                errors.append(f"{mf}: unclosed YAML frontmatter (missing closing ---)")
            else:
                try:
                    fm_data = yaml.safe_load(mtxt[4:end])
                    if not isinstance(fm_data, dict):
                        errors.append(f"{mf}: frontmatter must parse to a YAML mapping")
                except Exception as exc:
                    errors.append(f"{mf}: invalid frontmatter YAML: {exc}")

    if errors:
        print("\n".join(errors), file=sys.stderr)
        sys.exit(1)
    print(f"copier.yml, all {len(jinja_files)} Jinja templates, and memory frontmatter files valid.")

    print("Chassis lint: checking AGENTS.md cockpit section matches template/AGENTS.md.jinja …")

    def extract(path: str) -> str | None:
        text = pathlib.Path(path).read_text(encoding="utf-8")
        m = re.search(
            r"<!-- cockpit-section:start.*?-->\n(.*)<!-- cockpit-section:end -->",
            text,
            re.DOTALL,
        )
        return m.group(1) if m else None

    own = extract("AGENTS.md")
    template = extract("template/AGENTS.md.jinja")
    if own is None or template is None:
        print(
            "AGENTS.md and template/AGENTS.md.jinja must both have a "
            "<!-- cockpit-section:start/end --> block.",
            file=sys.stderr,
        )
        sys.exit(1)
    if own != template:
        print(
            "AGENTS.md's cockpit section has drifted from template/AGENTS.md.jinja's — "
            "keep both identical.",
            file=sys.stderr,
        )
        sys.exit(1)
    print("Cockpit sections match.")

    print("Chassis lint: checking tracked files for local-path, session-id, or forbidden template leaks …")
    needles = ("/" + "Users/", "C:\\" + "Users\\")
    mem_only_needles = ("origin" + "SessionId",)
    tmpl_only_needles = ("employ" + "ees/",)
    extra_deny: list[str] = []
    deny_file = pathlib.Path(".oss-hygiene-deny.txt")
    if deny_file.is_file():
        extra_deny = [
            ln.strip().lower()
            for ln in deny_file.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]
    leak_hits: list[str] = []
    tracked = subprocess.check_output(["git", "ls-files", "-z"]).split(b"\x00")
    for raw in tracked:
        if not raw:
            continue
        rel = raw.decode("utf-8", errors="replace")
        p = pathlib.Path(rel)
        is_tmpl = rel.startswith("template/")
        if is_tmpl:
            rel_low = rel.lower()
            for needle in tmpl_only_needles:
                if needle in rel_low:
                    leak_hits.append(f"{rel}: path contains forbidden template token {needle!r}")
        if not p.is_file():
            continue
        for lineno, line in enumerate(
            p.read_text(encoding="utf-8", errors="ignore").splitlines(), start=1
        ):
            for needle in needles:
                if needle in line:
                    leak_hits.append(f"{rel}:{lineno}: contains forbidden token {needle!r}")
            low = line.lower()
            for needle in extra_deny:
                if needle in low:
                    leak_hits.append(f"{rel}:{lineno}: contains local-deny token")
            if is_tmpl:
                for needle in tmpl_only_needles:
                    if needle in low:
                        leak_hits.append(f"{rel}:{lineno}: template contains forbidden token {needle!r}")
            if rel.startswith(".agents/memory/"):
                for needle in mem_only_needles:
                    if needle in line:
                        leak_hits.append(f"{rel}:{lineno}: memory file contains forbidden token {needle!r}")
    if leak_hits:
        print("\n".join(leak_hits), file=sys.stderr)
        sys.exit(1)
    print("OSS hygiene check passed (zero local-path, session-id, or forbidden template leaks).")
    PY

    python3 scripts/check_doc_truth.py
    python3 scripts/check_mcp_and_skills.py
    python3 template/scripts/check_anti_slop.py --root . AGENTS.md scripts/*.py template/scripts/*.py template/.agents/skills/dev-coach/scripts/collect_signals.py
    uvx ruff==0.17.7 check --select E,W,F,I,S,C901,UP,B,N,RUF,PGH,BLE,TID,ERA,PT,SIM,PIE,ASYNC,DTZ,TRY203,TRY400,TRY401 --ignore S101,PT011,PT018,T20,TID251 --line-length 100 template/scripts/ template/.agents/skills/dev-coach/scripts/
    uvx ruff==0.17.7 format --line-length 100 --check template/scripts/ template/.agents/skills/dev-coach/scripts/
    if command -v lychee >/dev/null 2>&1; then lychee --offline --include-fragments --no-progress --exclude-path .venv --exclude-path .cache --exclude-path node_modules --exclude-path graphify-out --exclude-path template --exclude-path CHANGELOG.md '**/*.md'; fi
    if command -v ocr >/dev/null 2>&1; then ocr --version >/dev/null; fi
    if command -v hadolint >/dev/null 2>&1; then hadolint .devcontainer/Dockerfile; elif [ -n "${CI:-}" ]; then echo "::error::hadolint is required in CI" >&2; exit 1; fi
    just _ci-outcomes
    just _ci-dry
    just _ci-file-size
    just _ci-agents-size
    just _ci-skills
    just _ci-docs-arch
    just _ci-rule-enforcers
    just _ci-gate-integrity
    just _ci-commits
    sh_files="$(find scripts \( -type f -o -type l \) \( -name '*.sh' -o -name 'ci-remote' \) -o -path 'template/.devcontainer/post-create.sh' -o -path 'tests/checks/adlc-dispatch-opt-in.sh' -o -path 'tests/checks/harden-runner-trivy-slsa.sh' -o -path 'tests/checks/adlc-gate-mcp-poisoning-and-promptfoo.sh' -o -path 'tests/checks/codex-config-stamped.sh' -o -path 'tests/checks/open-code-review-delegate.sh')"; if [ -n "$sh_files" ]; then printf '%s\n' "$sh_files" | xargs uvx --from shellcheck-py==0.10.0.1 shellcheck; fi
    uvx --from shellcheck-py==0.10.0.1 shellcheck -S error tests/checks/*.sh

[private]
_ci-outcomes:
    python3 scripts/check_outcomes.py

[private]
_ci-dry:
    python3 scripts/check_dry.py --threshold 0.8 template/scripts template/.agents/skills/dev-coach/scripts

[private]
_ci-rule-enforcers:
    #!/usr/bin/env python3
    import pathlib, re, sys
    agents = pathlib.Path("AGENTS.md").read_text(encoding="utf-8")
    m = re.search(r"^## Rule-to-enforcer map\n(.*?)(?=^## |\Z)", agents, re.M | re.S)
    if not m:
        print("::error file=AGENTS.md::missing '## Rule-to-enforcer map'", file=sys.stderr)
        sys.exit(1)
    jf = pathlib.Path("justfile").read_text(encoding="utf-8")
    og_txt = "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in pathlib.Path("template/.opengrep/rules").rglob("*.yaml"))
    errors = []
    for kind, ref in re.findall(r"`(just|script|opengrep):([^`]+)`", m.group(1)):
        if kind == "just" and not re.search(rf"^{re.escape(ref)}(?:\s.*)?:", jf, re.M):
            errors.append(f"::error file=AGENTS.md::missing just recipe {ref!r}")
        elif kind == "script" and not pathlib.Path(ref).exists():
            errors.append(f"::error file=AGENTS.md::missing script {ref!r}")
        elif kind == "opengrep" and f"id: {ref}" not in og_txt:
            errors.append(f"::error file=AGENTS.md::missing opengrep rule {ref!r}")
    if errors:
        print("\n".join(errors), file=sys.stderr)
        sys.exit(1)
    print("AGENTS.md Rule-to-enforcer map verified.")

[private]
_ci-gate-integrity:
    #!/usr/bin/env python3
    import pathlib, re, sys
    ci_txt = pathlib.Path(".github/workflows/ci.yml").read_text(encoding="utf-8")
    errors = []
    for bad in ("continue-on-error: true", "if: false"):
        if bad in ci_txt:
            errors.append(f"::error file=.github/workflows/ci.yml::forbidden {bad!r}")
    for req in ("just ci", "just accept"):
        if req not in ci_txt:
            errors.append(f"::error file=.github/workflows/ci.yml::missing {req!r}")
    jf_txt = pathlib.Path("justfile").read_text(encoding="utf-8")
    if "template/pyproject.toml.jinja" not in jf_txt:
        pass
    if errors:
        print("\n".join(errors), file=sys.stderr)
        sys.exit(1)
    print("Root CI workflow integrity verified.")

[private]
_ci-file-size:
    #!/usr/bin/env python3
    import pathlib, sys
    errors = []
    roots = ("template/scripts", "template/src", "template/evals", "template/tests", "template/.agents/skills/dev-coach/scripts")
    files = sorted({p for r in roots if pathlib.Path(r).is_dir() for p in pathlib.Path(r).rglob("*.py")})
    for p in files:
        cap = 250 if p.name == "check_feature_map.py" else 500
        n = len(p.read_text(encoding="utf-8").splitlines())
        if n > cap:
            errors.append(f"::error file={p}::{p} has {n} lines (limit {cap})")
    if errors:
        print("\n".join(errors), file=sys.stderr)
        sys.exit(1)

[private]
_ci-skills:
    #!/usr/bin/env python3
    import os, pathlib, re, shutil, subprocess, sys
    try:
        import yaml
    except ImportError:
        uv_bin = shutil.which("uv")
        if uv_bin and os.environ.get("_CHASSIS_UV_YAML") != "1":
            os.environ["_CHASSIS_UV_YAML"] = "1"
            os.execv(uv_bin, [uv_bin, "run", "--no-project", "--with", "pyyaml", "python3", *sys.argv])
        print("::error::PyYAML is required for _ci-skills", file=sys.stderr)
        sys.exit(1)
    max_body, max_name, max_desc, errors = 120, 64, 1024, []
    root = pathlib.Path(".agents/skills")
    entries = [p for p in sorted(root.iterdir()) if p.is_dir() or p.is_symlink()] if root.is_dir() else []
    for skill in entries:
        if not skill.exists():
            errors.append(f"::error file={skill}::dangling symlink")
            continue
        f = skill / "SKILL.md"
        if not f.is_file():
            errors.append(f"::error file={skill}::missing SKILL.md")
            continue
        if (skill / "UPSTREAM.md").is_file() and not (skill / "LICENSE").is_file():
            errors.append(f"::error file={skill}::UPSTREAM.md requires sibling LICENSE file")
        for dirpath, _dirs, files in os.walk(skill, followlinks=True):
            if ".mcp.json" in files:
                errors.append(f"::error file={dirpath}/.mcp.json::skill must not carry its own .mcp.json")
        lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        if not lines or lines[0].strip() != "---":
            errors.append(f"::error file={f}::missing YAML frontmatter")
            continue
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if end is None:
            errors.append(f"::error file={f}::unclosed YAML frontmatter")
            continue
        if len(lines) - end - 1 > max_body:
            errors.append(f"::error file={f}::body is {len(lines) - end - 1} lines (limit {max_body})")
        try:
            fm = yaml.safe_load("\n".join(lines[1:end]))
        except Exception as exc:
            errors.append(f"::error file={f}::invalid frontmatter YAML: {exc}")
            continue
        if not isinstance(fm, dict):
            errors.append(f"::error file={f}::frontmatter must parse to a YAML mapping")
            continue
        name, desc = fm.get("name"), fm.get("description")
        if not isinstance(name, str) or not name.strip() or len(name) > max_name or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name):
            errors.append(f"::error file={f}::invalid skill name {name!r}")
        if not isinstance(desc, str) or not desc.strip() or len(desc) > max_desc:
            errors.append(f"::error file={f}::invalid skill description")
    git_exe = shutil.which("git")
    listed = subprocess.run([git_exe, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "SKILL.md", "*/SKILL.md"], capture_output=True, text=True, check=False) if git_exe else None
    others = []
    if listed is not None and listed.returncode == 0:
        markers = (chr(123) * 2, chr(123) + chr(37))
        for rel in sorted(set(filter(None, listed.stdout.split(chr(0))))):
            f = pathlib.Path(rel)
            if f.parts[:1] == ("tests",) or f.parts[:2] == (".agents", "skills") or any(m in rel for m in markers) or not f.is_file():
                continue
            others.append(f)
    for f in others:
        lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if not lines or lines[0].strip() != "---" or end is None:
            errors.append(f"::error file={f}::no closed frontmatter block")
            continue
        try:
            fm = yaml.safe_load("\n".join(lines[1:end]))
        except Exception as exc:
            errors.append(f"::error file={f}::frontmatter is not valid YAML: {str(exc).splitlines()[0]}")
            continue
        if not isinstance(fm, dict):
            errors.append(f"::error file={f}::frontmatter must be a YAML mapping")
            continue
        folder = f.parent.name or pathlib.Path.cwd().name
        if fm.get("name") != folder:
            errors.append(f"::error file={f}::name {fm.get('name')!r} must equal the folder name '{folder}'")
        desc = fm.get("description")
        if not isinstance(desc, str) or not desc.strip() or len(desc) > max_desc:
            errors.append(f"::error file={f}::description must be a non-empty string of at most {max_desc} characters")
    if errors:
        print("\n".join(errors), file=sys.stderr)
        sys.exit(1)
    print(f"{len(entries)} root skills checked; {len(others)} other SKILL.md files checked.")

[private]
_ci-docs-arch:
    #!/usr/bin/env python3
    import pathlib, re, sys
    errors = []
    arch = pathlib.Path("docs/explanation/architecture-and-lifecycle.md")
    if not arch.is_file():
        errors.append(f"::error file={arch}::missing architecture & lifecycle doc")
    elif "```mermaid" not in arch.read_text(encoding="utf-8"):
        errors.append(f"::error file={arch}::missing Mermaid architecture diagram")
    for adr in sorted(pathlib.Path("docs/decisions/adrs").glob("adr-[0-9]*.md")):
        if adr.name.startswith("adr-000-"):
            continue
        txt = adr.read_text(encoding="utf-8")
        fm = re.match(r"^---\n(.*?)\n---\n", txt, re.DOTALL)
        if not fm:
            errors.append(f"::error file={adr}::missing YAML frontmatter")
            continue
        for key in ("kind:", "status:", "last_reviewed:"):
            if key not in fm.group(1):
                errors.append(f"::error file={adr}::frontmatter missing {key}")
        if not re.search(r"^##\s+Decision\b", txt, re.MULTILINE):
            errors.append(f"::error file={adr}::missing ## Decision section")
    if errors:
        print("\n".join(errors), file=sys.stderr)
        sys.exit(1)
    print("Architecture diagram and ADR frontmatter/structure verified.")

[private]
_ci-agents-size:
    #!/usr/bin/env python3
    import pathlib, sys
    limit = 120
    n = len(pathlib.Path("AGENTS.md").read_text(encoding="utf-8").splitlines())
    if n > limit:
        print(f"::error file=AGENTS.md::AGENTS.md has {n} lines (limit {limit}) — move detail into docs/ and link it", file=sys.stderr)
        sys.exit(1)

[private]
_ci-commits:
    #!/usr/bin/env python3
    import os, pathlib, re, shutil, subprocess, sys
    git_exe = shutil.which("git")
    if not git_exe or not pathlib.Path(".git").exists():
        sys.exit(0)
    rev_check = subprocess.run([git_exe, "rev-parse", "--verify", "HEAD"], capture_output=True, check=False)
    if rev_check.returncode != 0:
        sys.exit(0)
    base = os.environ.get("GITHUB_BASE_REF", "").strip()
    before = os.environ.get("GITHUB_EVENT_BEFORE", "").strip()
    if base:
        rev_spec = f"origin/{base}..HEAD"
    elif before and set(before) != {"0"}:
        rev_spec = f"{before}..HEAD"
    else:
        rev_spec = "-n 1 HEAD"
    cmd = [git_exe, "log", "--format=%H%x1f%s%x1f%b%x1e", *rev_spec.split()]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        res = subprocess.run([git_exe, "log", "-n", "1", "--format=%H%x1f%s%x1f%b%x1e", "HEAD"], capture_output=True, text=True, check=False)
    conv_re = re.compile(r"^(?:Merge |Revert |(feat|fix|docs|chore|refactor|test|perf|build|ci|revert|style)(\([^)]+\))?!?: \S)")
    release_subj_re = re.compile(r"^chore\([^)]+\): release \d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?(?:\s+\(#\d+\))?$")
    gh_bot_trailer_re = re.compile(r"^co-authored-by:\s*github-actions\[bot\]\s+<41898282\+github-actions\[bot\]@users\.noreply\.github\.com>\s*$", re.IGNORECASE)
    errors = []
    for rec in res.stdout.split("\x1e"):
        rec = rec.strip()
        if not rec:
            continue
        parts = rec.split("\x1f")
        if len(parts) < 2:
            continue
        sha, subj = parts[0][:8], parts[1].strip()
        body = parts[2] if len(parts) > 2 else ""
        coauthor_lines = [ln for ln in (subj + "\n" + body).splitlines() if re.match(r"(?i)^co-authored-by:", ln)]
        if coauthor_lines and not (release_subj_re.match(subj) and all(gh_bot_trailer_re.match(ln) for ln in coauthor_lines)):
            errors.append(f"::error::commit {sha} contains forbidden Co-authored-by trailer")
        if subj != "Initial commit" and not conv_re.match(subj):
            errors.append(f"::error::commit {sha} subject {subj!r} does not follow Conventional Commits")
    if errors:
        print("\n".join(errors), file=sys.stderr)
        sys.exit(1)

# ── Helpers ──────────────────────────────────────────────────────────────────

# Preview reviewable diff via Alibaba Open Code Review (delegation mode, LLM-free)
review-preview base="main":
    @command -v ocr >/dev/null || (echo "install ocr first: use the devcontainer or run scripts/bootstrap-global-harness.sh --with-cockpit" && exit 1)
    ocr delegate preview --from {{base}} --format json

# Install copier and dev tools
sync:
    pip install copier --quiet
