# chassis — task runner
# https://just.systems

default:
    @just --list

# ── Acceptance test ──────────────────────────────────────────────────────────

# Stamp a throwaway project and verify just ci is green (the chassis acceptance test)
# --trust: copier 9.x refuses to run copier.yml's _tasks (git init/uv sync/pre-commit
# install) without it. Safe here — this is our own template, not a third-party one.
# --vcs-ref=HEAD: without it, copier silently pins to the latest git *tag* on a local
# path source, not the current commit — so uncommitted or untagged work on main would
# never actually be exercised by this test. Found while verifying this recipe's own
# .copier-answers.yml guardrail below: it kept failing against stale tagged content.
accept:
    #!/usr/bin/env bash
    set -euo pipefail
    tmpdir=$(mktemp -d)
    echo "Stamping test project at $tmpdir …"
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
    # Parameterization: a non-default floor must render into both sites (no full ci —
    # a high floor would fail the smoke test; we only check the stamp).
    tmpdir_floor=$(mktemp -d)
    copier copy . "$tmpdir_floor" --vcs-ref=HEAD --defaults --trust \
        --data "project_name=FloorProject" \
        --data "python_package_name=floor_project" \
        --data "description=Coverage floor stamp check" \
        --data "author_name=Test" \
        --data "author_email=test@example.com" \
        --data "github_owner=kaiverse-io" \
        --data "license=Proprietary" \
        --data "coverage_fail_under=42" \
        --overwrite --quiet
    grep -q -- '--cov-fail-under=42' "$tmpdir_floor/justfile" || {
        echo "FAIL: coverage_fail_under=42 did not render into --cov-fail-under in justfile"
        exit 1
    }
    grep -qE '^fail_under = 42$' "$tmpdir_floor/pyproject.toml" || {
        echo "FAIL: coverage_fail_under=42 did not render into fail_under"
        exit 1
    }
    rm -rf "$tmpdir_floor"
    # enable_release_automation defaults to false (release-automation-gated-by-default.sh
    # checks that case above) — this second stamp is the "true" case: confirm the
    # conditional-filename files actually render, with the expected pinned content, when asked.
    tmpdir_release=$(mktemp -d)
    copier copy . "$tmpdir_release" --vcs-ref=HEAD --defaults --trust \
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
    grep -q 'release-type: python' "$tmpdir_release/.github/workflows/release-please.yaml" || {
        echo "FAIL: release-please.yaml missing release-type: python"
        exit 1
    }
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
    test -f "$tmpdir_release/.release-please-manifest.json" || {
        echo "FAIL: enable_release_automation=true did not stamp .release-please-manifest.json"
        exit 1
    }
    grep -q '"\.": "0\.1\.0"' "$tmpdir_release/.release-please-manifest.json" || {
        echo "FAIL: .release-please-manifest.json not seeded at 0.1.0"
        exit 1
    }
    rm -rf "$tmpdir_release"
    # include_iac defaults to false (iac-gated-by-default.sh checks that case) —
    # test the true case: verify IaC files, ci-infra wiring, and gate integrity.
    tmpdir_iac=$(mktemp -d)
    copier copy . "$tmpdir_iac" --vcs-ref=HEAD --defaults --trust \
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
    # has_runtime_agent defaults to false (runtime-agent-opt-in.sh checks that case) — the "true"
    # case must stamp the whole contract and pass the full `just ci` (incl. ci-arch + strict mypy).
    tmpdir_agent=$(mktemp -d)
    copier copy . "$tmpdir_agent" --vcs-ref=HEAD --defaults --trust \
        --data "project_name=AgentProject" \
        --data "python_package_name=agent_project" \
        --data "description=Runtime-agent contract stamp check" \
        --data "author_name=Test" \
        --data "author_email=test@example.com" \
        --data "github_owner=kaiverse-io" \
        --data "license=Proprietary" \
        --data "has_runtime_agent=true" \
        --overwrite --quiet
    (cd "$tmpdir_agent" && just ci) || {
        echo "FAIL: has_runtime_agent=true stamp failed just ci"
        exit 1
    }
    rm -rf "$tmpdir_agent"
    echo "Running just ci in stamped project …"
    cd "$tmpdir"
    just ci
    cd -
    rm -rf "$tmpdir"
    echo "Acceptance test PASSED"

# ── Chassis CI (dogfoods its own gates) ──────────────────────────────────────

ci: ci-lint ci-secrets

ci-secrets:
    gitleaks detect --source . --verbose
    opengrep scan --config template/.opengrep/rules/ . --error --severity ERROR

ci-lint:
    #!/usr/bin/env python3
    import pathlib, re, subprocess, sys
    print("Chassis lint: checking YAML/JINJA files and memory frontmatter are well-formed …")
    try:
        import jinja2
    except ImportError:
        jinja2 = None
    try:
        import yaml
    except ImportError:
        yaml = None
    errors = []
    jinja_files = sorted(pathlib.Path("template").rglob("*.jinja"))
    for f in jinja_files:
        try:
            src = f.read_text()
            if jinja2 is not None:
                jinja2.Environment().parse(src)
        except Exception as e:
            errors.append(f"{f}: {e}")
    if yaml is not None:
        for mf in sorted(pathlib.Path(".agents/memory").glob("*.md")):
            if mf.name == "MEMORY.md":
                continue
            mtxt = mf.read_text()
            if mtxt.startswith("---\n") and "\n---\n" in mtxt[4:]:
                try:
                    yaml.safe_load(mtxt[4:].split("\n---\n", 1)[0])
                except Exception as e:
                    errors.append(f"{mf}: invalid frontmatter YAML: {e}")
    if errors:
        print("\n".join(errors), file=sys.stderr)
        sys.exit(1)
    print(f"All {len(jinja_files)} jinja templates and memory frontmatter files valid.")

    print("Chassis lint: checking AGENTS.md cockpit section matches template/AGENTS.md.jinja …")

    def extract(path):
        text = pathlib.Path(path).read_text()
        m = re.search(
            r"<!-- cockpit-section:start.*?-->\n(.*)<!-- cockpit-section:end -->",
            text,
            re.DOTALL,
        )
        if not m:
            return None
        return m.group(1)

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
            "these are meant to be identical (see AGENTS.md 'Hard rules'). Update whichever "
            "one is stale so both match, then rerun.",
            file=sys.stderr,
        )
        sys.exit(1)
    print("Cockpit sections match.")

    print("Chassis lint: checking tracked files for local-path or machine-name leaks …")
    needles = ("/" + "Users/", "coastal" + "-burner")
    ci_needles = ("mac" + "book",)
    leak_hits = []
    tracked = subprocess.check_output(["git", "ls-files", "-z"]).split(b"\x00")
    for raw in tracked:
        if not raw:
            continue
        rel = raw.decode("utf-8", errors="replace")
        p = pathlib.Path(rel)
        if not p.is_file():
            continue
        for lineno, line in enumerate(
            p.read_text(encoding="utf-8", errors="ignore").splitlines(), start=1
        ):
            for needle in needles:
                if needle in line:
                    leak_hits.append(f"{rel}:{lineno}: contains forbidden token {needle!r}")
            low = line.lower()
            for needle in ci_needles:
                if needle in low:
                    leak_hits.append(f"{rel}:{lineno}: contains forbidden token {needle!r}")
    if leak_hits:
        print("\n".join(leak_hits), file=sys.stderr)
        sys.exit(1)
    print("OSS hygiene check passed (zero local-path or machine-name leaks).")

# ── Evals (chassis testing itself — bucket C, not a gate) ────────────────────

# Does an agent actually consult graphify/ctx before raw-grepping? Costs real API
# calls; never part of `ci`/`accept`. See evals/chassis/README.md.
eval-cockpit-usage n="5":
    bash evals/chassis/run.sh {{n}}

# ── Helpers ──────────────────────────────────────────────────────────────────

# Install copier and dev tools
sync:
    pip install copier --quiet
