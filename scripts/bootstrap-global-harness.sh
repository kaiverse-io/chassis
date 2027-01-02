#!/usr/bin/env bash
# Sync canonical machine-global posture, lean chassis skills, optional operator overlay,
# and optional cockpit CLIs across Antigravity, Claude Code, Codex, and Cursor on Darwin
# or Linux without sudo or Docker.
set -euo pipefail

WITH_COCKPIT=0
CHECK_ONLY=0
OVERLAY_DIR=""

usage() {
  cat <<EOF
Usage: $(basename "$0") [--overlay <dir>] [--check] [--with-cockpit]
  Syncs ~/.agents/AGENTS.md, the 6 lean chassis skills, and optional operator overlay
  files (AGENTS.md or AGENTS.overlay.md, skills/, bin/, hooks/) across Antigravity,
  Claude Code, Codex, and Cursor (when ~/.cursor exists), writing ~/.agents/.sync-manifest.json.
  --overlay <dir>  Layer a git-versioned operator overlay directory on top of chassis defaults.
  --check          Read-only drift verification against ~/.agents/.sync-manifest.json and sources.
  --with-cockpit   Also idempotently install pinned graphify, ctx, abtop, codeburn, and ocr into ~/.local/bin.
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --with-cockpit)
      WITH_COCKPIT=1
      shift
      ;;
    --check)
      CHECK_ONLY=1
      shift
      ;;
    --overlay)
      if [ "$#" -lt 2 ]; then
        echo "Missing directory argument for --overlay" >&2
        exit 2
      fi
      OVERLAY_DIR="$2"
      shift 2
      ;;
    --overlay=*)
      OVERLAY_DIR="${1#--overlay=}"
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1 (use --help)" >&2
      exit 2
      ;;
  esac
done

if [ -n "${OVERLAY_DIR}" ]; then
  if [ ! -d "${OVERLAY_DIR}" ]; then
    echo "Overlay directory not found: ${OVERLAY_DIR}" >&2
    exit 2
  fi
  OVERLAY_DIR="$(cd "${OVERLAY_DIR}" && pwd)"
fi

CHASSIS_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
AGENTS_HOME="${HOME}/.agents"
SKILLS_HOME="${AGENTS_HOME}/skills"
MANIFEST_PATH="${AGENTS_HOME}/.sync-manifest.json"
SKILLS=(adversarial-audit open-code-review-delegate research state-machine-audit dev-coach ub-mode)

base_agents_md() {
  cat <<'EOF'
# Global Agent Context

Apply this lightweight default across repositories; repository `AGENTS.md` overrides conflicts.

## Standing Operating Posture

- **Verified facts only:** Never state file paths, symbols, behavior, or test passes without directly observing them in tool output after the final edit; separate verified facts from inferences and include `## Unknowns` when uncertainty remains.
- **Primary-source research:** Cite primary docs, specs, locked versions, or papers; state `[Why: ...]` and `[Revisit if: ...]` on non-trivial choices.
- **Adversarial self-review & minimal blast radius:** Check trust boundaries, silent error swallowing, concurrency races, and temp cleanup; keep diffs tight and run targeted fast checks (or `just ci-remote` when available).
- **Global skills:** `/adversarial-audit`, `/open-code-review-delegate`, `/research`, `/state-machine-audit`, `/dev-coach`, and `/ub-mode` in `~/.agents/skills/`.
EOF
}

# [Why: names are read by parameter expansion, since $(basename) drops trailing newlines]
valid_skill_name() {
  local LC_ALL=C
  [[ "$1" =~ ^[A-Za-z0-9._-]+$ ]] && [ "$1" != "." ] && [ "$1" != ".." ]
}

validate_overlay_skill_names() {
  [ -n "${OVERLAY_DIR}" ] || return 0
  local entry
  for entry in "${OVERLAY_DIR}/skills"/*; do
    if [ -d "${entry}" ] && [ -f "${entry}/SKILL.md" ] && ! valid_skill_name "${entry##*/}"; then
      printf 'Invalid overlay skill directory name: %q (allowed: A-Z a-z 0-9 . _ -)\n' "${entry##*/}" >&2
      exit 2
    fi
  done
}

validate_overlay_skill_names

run_python_sync_helper() {
  local mode="$1"
  local base_agents_content
  base_agents_content="$(base_agents_md)"
  CHASSIS_ROOT="${CHASSIS_ROOT}" \
  OVERLAY_DIR="${OVERLAY_DIR}" \
  BASE_AGENTS_MD="${base_agents_content}" \
  BASE_SKILLS="${SKILLS[*]}" \
  python3 - "${mode}" <<'PY'
import hashlib
import json
import os
import pathlib
import stat
import subprocess
import sys
import tempfile
from typing import Any

mode = sys.argv[1]
home = pathlib.Path(os.environ["HOME"]).resolve()
chassis_root = pathlib.Path(os.environ["CHASSIS_ROOT"]).resolve()
overlay_raw = os.environ.get("OVERLAY_DIR", "").strip()
overlay_dir = pathlib.Path(overlay_raw).resolve() if overlay_raw else None
base_agents = os.environ["BASE_AGENTS_MD"]
if not base_agents.endswith("\n"):
    base_agents += "\n"
base_skills = [s for s in os.environ["BASE_SKILLS"].split() if s]

agents_home = home / ".agents"
skills_home = agents_home / "skills"
manifest_path = agents_home / ".sync-manifest.json"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_path(path: pathlib.Path) -> str:
    return sha256_bytes(path.read_bytes())


def git_short_rev(repo_dir: pathlib.Path | None) -> str | None:
    if repo_dir is None:
        return None
    res = subprocess.run(
        ["git", "-C", str(repo_dir), "rev-parse", "--short", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    return res.stdout.strip() if res.returncode == 0 and res.stdout.strip() else None


def substitute_home(obj: Any, home_str: str) -> Any:
    if isinstance(obj, str):
        return obj.replace("__HOME__", home_str)
    if isinstance(obj, list):
        return [substitute_home(item, home_str) for item in obj]
    if isinstance(obj, dict):
        return {k: substitute_home(v, home_str) for k, v in obj.items()}
    return obj


def atomic_write_text(path: pathlib.Path, content: str, default_mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    existing_mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else default_mode
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.tmp.")
    tmp_path = pathlib.Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
        os.chmod(tmp_path, existing_mode)
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def iter_skill_files(skill_dir: pathlib.Path) -> list[pathlib.Path]:
    out: list[pathlib.Path] = []
    for root_str, dirs, files in os.walk(skill_dir):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        cur = pathlib.Path(root_str)
        for fn in sorted(files):
            if fn.endswith((".pyc", ".pyo", ".pyd")):
                continue
            out.append(cur / fn)
    return out


def visible_entries(folder: pathlib.Path) -> list[pathlib.Path]:
    # [Why: the bash globs that validate and install overlay entries skip dot names]
    return [entry for entry in sorted(folder.iterdir()) if not entry.name.startswith(".")]


def discover_overlay_skills() -> list[pathlib.Path]:
    if overlay_dir is None:
        return []
    ov_skills = overlay_dir / "skills"
    if not ov_skills.is_dir():
        return []
    return [
        entry
        for entry in visible_entries(ov_skills)
        if entry.is_dir() and (entry / "SKILL.md").is_file()
    ]


def discover_overlay_bins() -> list[pathlib.Path]:
    if overlay_dir is None:
        return []
    ov_bin = overlay_dir / "bin"
    if not ov_bin.is_dir():
        return []
    return [entry for entry in visible_entries(ov_bin) if entry.is_file()]


def desired_agents_bytes() -> bytes | None:
    if overlay_dir is not None:
        full_agents = overlay_dir / "AGENTS.md"
        if full_agents.is_file():
            return full_agents.read_bytes()
        ov_agents = overlay_dir / "AGENTS.overlay.md"
        if ov_agents.is_file():
            ov_text = ov_agents.read_text(encoding="utf-8")
            combined = f"{base_agents.rstrip()}\n\n{ov_text.lstrip()}"
            if not combined.endswith("\n"):
                combined += "\n"
            return combined.encode("utf-8")
    return None


def expected_managed_files(include_base_agents: bool) -> tuple[dict[str, str], list[str], list[str]]:
    expected: dict[str, str] = {}
    managed_skills: list[str] = []
    managed_bins: list[str] = []

    ov_agents = desired_agents_bytes()
    if ov_agents is not None:
        expected[".agents/AGENTS.md"] = sha256_bytes(ov_agents)
    elif include_base_agents:
        expected[".agents/AGENTS.md"] = sha256_bytes(base_agents.encode("utf-8"))

    for skill in base_skills:
        src_dir = chassis_root / "template" / ".agents" / "skills" / skill
        managed_skills.append(skill)
        for fp in iter_skill_files(src_dir):
            rel = pathlib.PurePosixPath(".agents/skills", skill, fp.relative_to(src_dir).as_posix())
            expected[str(rel)] = sha256_path(fp)

    for ov_skill in discover_overlay_skills():
        skill = ov_skill.name
        if skill not in managed_skills:
            managed_skills.append(skill)
        # Overlay skill replaces base skill entries if the same name is overridden.
        prefix = f".agents/skills/{skill}/"
        for k in [key for key in expected if key.startswith(prefix)]:
            del expected[k]
        for fp in iter_skill_files(ov_skill):
            rel = pathlib.PurePosixPath(".agents/skills", skill, fp.relative_to(ov_skill).as_posix())
            expected[str(rel)] = sha256_path(fp)

    for bin_fp in discover_overlay_bins():
        managed_bins.append(bin_fp.name)
        expected[f".local/bin/{bin_fp.name}"] = sha256_path(bin_fp)

    return expected, managed_skills, managed_bins


def load_overlay_hook(filename: str) -> dict[str, Any] | None:
    if overlay_dir is None:
        return None
    fp = overlay_dir / "hooks" / filename
    if not fp.is_file():
        return None
    loaded = json.loads(fp.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise ValueError(f"{fp}: expected JSON object")
    rendered = substitute_home(loaded, str(home))
    assert isinstance(rendered, dict)
    return rendered


def rule_commands(rule: Any) -> set[str]:
    if not isinstance(rule, dict):
        return set()
    hooks = rule.get("hooks")
    if not isinstance(hooks, list):
        return set()
    return {
        h["command"]
        for h in hooks
        if isinstance(h, dict) and isinstance(h.get("command"), str)
    }


def rule_hooks(rule: Any) -> list[Any]:
    hooks = rule.get("hooks") if isinstance(rule, dict) else None
    return hooks if isinstance(hooks, list) else []


def hook_identity(hook: Any) -> Any:
    """What makes two handlers the same one: command, args and if, or else the whole hook."""
    if isinstance(hook, dict) and isinstance(hook.get("command"), str):
        return {k: hook[k] for k in ("command", "args", "if") if k in hook}
    return hook


def same_matcher(rules: list[Any], matcher: Any) -> list[dict[str, Any]]:
    return [r for r in rules if isinstance(r, dict) and r.get("matcher") == matcher]


def merge_rule(cur_rules: list[Any], rule: Any) -> None:
    """Add or update the overlay's hooks one by one; other hooks under the matcher stay."""
    if rule in cur_rules:
        return
    wanted = [hook_identity(hook) for hook in rule_hooks(rule)]
    peers = same_matcher(cur_rules, rule.get("matcher")) if wanted else []
    owners = [r for r in peers if any(hook_identity(h) in wanted for h in rule_hooks(r))]
    if not owners:
        cur_rules.append(rule)
        return
    for hook in rule_hooks(rule):
        for peer in peers:
            hooks = rule_hooks(peer)
            want = hook_identity(hook)
            found = [i for i, cur in enumerate(hooks) if hook_identity(cur) == want]
            if found:
                hooks[found[0]] = hook
                break
        else:
            owners[0]["hooks"].append(hook)


def rule_installed(cur_rules: Any, rule: Any) -> bool:
    if not isinstance(cur_rules, list):
        return False
    if rule in cur_rules or not rule_hooks(rule):
        return rule in cur_rules
    peers = same_matcher(cur_rules, rule.get("matcher"))
    present = [hook for peer in peers for hook in rule_hooks(peer)]
    return all(hook in present for hook in rule_hooks(rule))


def hook_entries(events: Any) -> list[list[Any]]:
    """[event, matcher, identity] for every hook in a Claude hooks object."""
    if not isinstance(events, dict):
        return []
    return [
        [event, rule.get("matcher"), hook_identity(hook)]
        for event, rules in events.items()
        if isinstance(rules, list)
        for rule in rules
        for hook in rule_hooks(rule)
    ]


def read_json_object(path: pathlib.Path) -> dict[str, Any]:
    loaded = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    return loaded if isinstance(loaded, dict) else {}


def stale_antigravity_keys(manifest: dict[str, Any]) -> list[str]:
    desired = load_overlay_hook("antigravity-hooks.json") or {}
    return sorted(set(manifest.get("antigravity_hook_keys") or []) - set(desired))


def stale_claude_hooks(manifest: dict[str, Any]) -> list[list[Any]]:
    desired = hook_entries(load_overlay_hook("claude-hooks.json"))
    recorded = manifest.get("claude_hooks")
    if isinstance(recorded, list):
        return [entry for entry in recorded if entry not in desired]
    # Manifests written before "claude_hooks" recorded only command strings, so any installed
    # copy of one outside the expected places may be an old overlay copy: report, never delete.
    legacy = set(manifest.get("claude_hook_commands") or [])
    return [
        entry
        for entry in installed_claude_hooks()
        if entry not in desired and entry_command(entry) in legacy
    ]


def entry_command(entry: list[Any]) -> str | None:
    identity = entry[2]
    command = identity.get("command") if isinstance(identity, dict) else None
    return command if isinstance(command, str) else None


def installed_claude_hooks() -> list[list[Any]]:
    return hook_entries(read_json_object(home / ".claude" / "settings.json").get("hooks"))


def safe_rel(rel: Any) -> bool:
    return isinstance(rel, str) and not rel.startswith("/") and ".." not in pathlib.PurePosixPath(rel).parts


def merge_hooks() -> tuple[list[str], list[str]]:
    ag_keys: list[str] = []
    cl_cmds: list[str] = []

    ag_overlay = load_overlay_hook("antigravity-hooks.json")
    if ag_overlay is not None:
        ag_path = home / ".gemini" / "config" / "hooks.json"
        existing = json.loads(ag_path.read_text(encoding="utf-8")) if ag_path.is_file() else {}
        if not isinstance(existing, dict):
            raise ValueError(f"{ag_path}: expected JSON object")
        for key, val in ag_overlay.items():
            existing[key] = val
            ag_keys.append(key)
        atomic_write_text(ag_path, json.dumps(existing, indent=2) + "\n", default_mode=0o644)

    cl_overlay = load_overlay_hook("claude-hooks.json")
    if cl_overlay is not None:
        cl_path = home / ".claude" / "settings.json"
        existing = json.loads(cl_path.read_text(encoding="utf-8")) if cl_path.is_file() else {}
        if not isinstance(existing, dict):
            raise ValueError(f"{cl_path}: expected JSON object")
        hooks_obj = existing.get("hooks")
        if hooks_obj is None:
            hooks_obj = {}
        if not isinstance(hooks_obj, dict):
            raise ValueError(f"{cl_path}: expected 'hooks' to be a JSON object")
        for event, desired_rules in cl_overlay.items():
            if not isinstance(desired_rules, list):
                raise ValueError(f"claude-hooks.json: event {event!r} must map to a list")
            current = hooks_obj.get(event, [])
            if not isinstance(current, list):
                raise ValueError(f"{cl_path}: expected hooks event {event!r} to be a list")
            cur_rules = list(current)
            for rule in desired_rules:
                cl_cmds.extend(sorted(rule_commands(rule)))
                merge_rule(cur_rules, rule)
            hooks_obj[event] = cur_rules
        existing["hooks"] = hooks_obj
        atomic_write_text(cl_path, json.dumps(existing, indent=2) + "\n", default_mode=0o600)

    return sorted(set(ag_keys)), sorted(set(cl_cmds))


def skill_target_dirs() -> list[pathlib.Path]:
    targets = [
        home / ".gemini" / "config" / "skills",
        home / ".claude" / "skills",
        home / ".codex" / "skills",
    ]
    if (home / ".cursor").is_dir():
        targets.append(home / ".cursor" / "skills")
    return targets


if mode == "sync":
    prev_manifest: dict[str, Any] = {}
    if manifest_path.is_file():
        try:
            loaded_prev = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(loaded_prev, dict):
                prev_manifest = loaded_prev
        except ValueError:
            prev_manifest = {}

    prev_files = prev_manifest.get("files") if isinstance(prev_manifest.get("files"), dict) else {}
    agents_file = agents_home / "AGENTS.md"
    ov_agents = desired_agents_bytes()
    manage_base_agents = False
    if ov_agents is not None:
        atomic_write_text(agents_file, ov_agents.decode("utf-8"), default_mode=0o644)
    elif not agents_file.is_file() or ".agents/AGENTS.md" in prev_files:
        atomic_write_text(agents_file, base_agents, default_mode=0o644)
        manage_base_agents = True

    ag_keys, cl_cmds = merge_hooks()
    expected, managed_skills, managed_bins = expected_managed_files(manage_base_agents)
    # Stale installations keep their records, so --check reports them until they are removed.
    for rel, rec_sha in prev_files.items():
        if rel not in expected and safe_rel(rel) and (home / rel).is_file():
            expected[rel] = rec_sha

    claude_hooks = hook_entries(load_overlay_hook("claude-hooks.json"))
    stale_hooks = stale_claude_hooks(prev_manifest)
    if stale_hooks:
        installed = installed_claude_hooks()
        claude_hooks += [entry for entry in stale_hooks if entry in installed]
    cl_cmds = sorted({*cl_cmds, *filter(None, map(entry_command, claude_hooks))})
    stale_keys = stale_antigravity_keys(prev_manifest)
    if stale_keys:
        actual_ag = read_json_object(home / ".gemini" / "config" / "hooks.json")
        ag_keys = sorted({*ag_keys, *(key for key in stale_keys if key in actual_ag)})

    manifest = {
        "schema_version": 1,
        "chassis_commit": git_short_rev(chassis_root) or "unknown",
        "overlay_present": overlay_dir is not None,
        "overlay_commit": git_short_rev(overlay_dir),
        "managed_skills": managed_skills,
        "managed_bins": managed_bins,
        "antigravity_hook_keys": ag_keys,
        "claude_hook_commands": cl_cmds,
        "claude_hooks": claude_hooks,
        "files": dict(sorted(expected.items())),
    }
    atomic_write_text(manifest_path, json.dumps(manifest, indent=2, sort_keys=False) + "\n")
    sys.exit(0)

if mode == "check":
    errors: list[str] = []
    if not manifest_path.is_file():
        print(
            f"DRIFT: missing manifest {manifest_path} — run bootstrap-global-harness.sh first.",
            file=sys.stderr,
        )
        sys.exit(1)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except ValueError as exc:
        print(f"DRIFT: unreadable manifest {manifest_path}: {exc}", file=sys.stderr)
        sys.exit(1)
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        print(f"DRIFT: invalid manifest schema in {manifest_path}", file=sys.stderr)
        sys.exit(1)

    recorded_files = manifest.get("files")
    if not isinstance(recorded_files, dict):
        errors.append("manifest missing 'files' digest map")
        recorded_files = {}

    for rel, rec_sha in sorted(recorded_files.items()):
        if not safe_rel(rel):
            errors.append(f"manifest contains non-relative path key: {rel!r}")
            continue
        target = home / rel
        if not target.is_file():
            errors.append(f"missing managed file: {rel}")
            continue
        actual_sha = sha256_path(target)
        if actual_sha != rec_sha:
            errors.append(f"local drift in {rel} (digest differs from manifest)")

    include_base_agents = ".agents/AGENTS.md" in recorded_files and desired_agents_bytes() is None
    expected, managed_skills, managed_bins = expected_managed_files(include_base_agents)

    for rel, src_sha in sorted(expected.items()):
        target = home / rel
        if not target.is_file():
            errors.append(f"missing expected file: {rel}")
        elif sha256_path(target) != src_sha:
            errors.append(f"source drift in {rel} (installed file differs from source)")
        if recorded_files.get(rel) != src_sha:
            errors.append(f"manifest out of date for {rel}")

    # Without the overlay's sources, everything it installed would look stale.
    if manifest.get("overlay_present") and overlay_dir is None:
        errors.append("installed with an overlay; pass --overlay <dir> to --check")
    else:
        for rel in sorted(set(recorded_files) - set(expected)):
            errors.append(
                f"stale managed file: {rel} is no longer in the sources; remove it, then re-run sync"
            )
        for key in stale_antigravity_keys(manifest):
            errors.append(
                f"stale antigravity hook group {key!r}: remove it from .gemini/config/hooks.json, "
                "then re-run sync"
            )
        for event, matcher, identity in stale_claude_hooks(manifest):
            errors.append(
                f"stale claude hook for event {event!r} matcher {matcher!r}: remove "
                f"{json.dumps(identity, sort_keys=True)} from .claude/settings.json (if it is your "
                "own hook, delete its entry from claude_hooks in .agents/.sync-manifest.json), "
                "then re-run sync"
            )

    for bin_name in managed_bins:
        bp = home / ".local" / "bin" / bin_name
        if bp.is_file() and not os.access(bp, os.X_OK):
            errors.append(f".local/bin/{bin_name} is not executable")

    agents_file = agents_home / "AGENTS.md"
    for link_rel in (".codex/AGENTS.md", ".gemini/config/GEMINI.md"):
        lp = home / link_rel
        if not lp.is_symlink() or lp.resolve() != agents_file.resolve():
            errors.append(f"broken or missing symlink: {link_rel} -> .agents/AGENTS.md")

    claude_md = home / ".claude" / "CLAUDE.md"
    if not claude_md.is_file() or "@~/.agents/AGENTS.md" not in claude_md.read_text(encoding="utf-8").splitlines():
        errors.append(".claude/CLAUDE.md missing '@~/.agents/AGENTS.md' include line")

    for target_dir in skill_target_dirs():
        for skill in managed_skills:
            link_path = target_dir / skill
            want = (skills_home / skill).resolve()
            if not link_path.is_symlink() or link_path.resolve() != want:
                rel_link = link_path.relative_to(home).as_posix()
                errors.append(f"broken or missing skill symlink: {rel_link} -> .agents/skills/{skill}")

    ag_overlay = load_overlay_hook("antigravity-hooks.json")
    if ag_overlay is not None:
        ag_path = home / ".gemini" / "config" / "hooks.json"
        if not ag_path.is_file():
            errors.append("missing .gemini/config/hooks.json")
        else:
            actual_ag = json.loads(ag_path.read_text(encoding="utf-8"))
            for key, val in ag_overlay.items():
                if not isinstance(actual_ag, dict) or actual_ag.get(key) != val:
                    errors.append(f"antigravity hook group {key!r} drifted in .gemini/config/hooks.json")

    cl_overlay = load_overlay_hook("claude-hooks.json")
    if cl_overlay is not None:
        cl_path = home / ".claude" / "settings.json"
        if not cl_path.is_file():
            errors.append("missing .claude/settings.json")
        else:
            actual_cl = json.loads(cl_path.read_text(encoding="utf-8"))
            hooks_obj = actual_cl.get("hooks") if isinstance(actual_cl, dict) else None
            for event, desired_rules in cl_overlay.items():
                cur_rules = hooks_obj.get(event, []) if isinstance(hooks_obj, dict) else []
                for rule in desired_rules:
                    if not rule_installed(cur_rules, rule):
                        errors.append(f"claude hook rule for event {event!r} drifted in .claude/settings.json")

    if errors:
        for err in sorted(set(errors)):
            print(f"DRIFT: {err}", file=sys.stderr)
        sys.exit(1)

    print(
        f"Global harness check OK ({len(expected)} managed files, "
        f"{len(managed_skills)} skills, overlay={'yes' if overlay_dir else 'no'})."
    )
    sys.exit(0)

raise ValueError(f"Unsupported mode: {mode}")
PY
}

if [ "${CHECK_ONLY}" -eq 1 ]; then
  run_python_sync_helper check
  exit 0
fi

TARGET_SKILL_DIRS=("${HOME}/.gemini/config/skills" "${HOME}/.claude/skills" "${HOME}/.codex/skills")
if [ -d "${HOME}/.cursor" ]; then
  TARGET_SKILL_DIRS+=("${HOME}/.cursor/skills")
fi

mkdir -p "${AGENTS_HOME}" "${SKILLS_HOME}" "${TARGET_SKILL_DIRS[@]}" "${HOME}/.codex" "${HOME}/.gemini/config" "${HOME}/.claude"

sync_skill_dir() {
  local src="$1"
  local skill="$2"
  local dst="${SKILLS_HOME}/${skill}"
  if ! valid_skill_name "${skill}" || [ "${dst%/*}" != "${SKILLS_HOME}" ]; then
    printf 'Refusing to sync outside %s: %q\n' "${SKILLS_HOME}" "${skill}" >&2
    exit 2
  fi
  rm -rf "${dst}"
  cp -R "${src}" "${dst}"
  find "${dst}" \( -name '__pycache__' -o -name '*.py[cod]' \) -exec rm -rf {} +
  local target_dir
  for target_dir in "${TARGET_SKILL_DIRS[@]}"; do
    ln -sfn "${dst}" "${target_dir}/${skill}"
  done
}

for skill in "${SKILLS[@]}"; do
  sync_skill_dir "${CHASSIS_ROOT}/template/.agents/skills/${skill}" "${skill}"
done

OVERLAY_SKILLS_SYNCED=()
if [ -n "${OVERLAY_DIR}" ]; then
  if [ -d "${OVERLAY_DIR}/skills" ]; then
    for ov_skill in "${OVERLAY_DIR}/skills"/*; do
      if [ -d "${ov_skill}" ] && [ -f "${ov_skill}/SKILL.md" ]; then
        ov_name="${ov_skill##*/}"
        sync_skill_dir "${ov_skill}" "${ov_name}"
        OVERLAY_SKILLS_SYNCED+=("${ov_name}")
      fi
    done
  fi
  if [ -d "${OVERLAY_DIR}/bin" ]; then
    mkdir -p "${HOME}/.local/bin"
    for ov_bin in "${OVERLAY_DIR}/bin"/*; do
      if [ -f "${ov_bin}" ]; then
        install -m 0755 "${ov_bin}" "${HOME}/.local/bin/$(basename "${ov_bin}")"
      fi
    done
  fi
fi

ln -sfn "${AGENTS_HOME}/AGENTS.md" "${HOME}/.codex/AGENTS.md"
ln -sfn "${AGENTS_HOME}/AGENTS.md" "${HOME}/.gemini/config/GEMINI.md"

claude_md="${HOME}/.claude/CLAUDE.md"
if [ -f "${claude_md}" ]; then
  if ! grep -qxF '@~/.agents/AGENTS.md' "${claude_md}"; then
    tmp="$(mktemp)"
    printf '@~/.agents/AGENTS.md\n\n' > "${tmp}"
    cat "${claude_md}" >> "${tmp}"
    mv "${tmp}" "${claude_md}"
  fi
else
  printf '@~/.agents/AGENTS.md\n' > "${claude_md}"
fi

run_python_sync_helper sync

sha256_file() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  else
    shasum -a 256 "$1" | awk '{print $1}'
  fi
}

if [ "${WITH_COCKPIT}" -eq 1 ]; then
  mkdir -p "${HOME}/.local/bin"
  export PATH="${HOME}/.local/bin:${PATH}"

  # renovate: datasource=pypi depName=graphifyy
  GRAPHIFY_VERSION="0.9.14"
  if ! command -v graphify >/dev/null 2>&1; then
    if command -v uv >/dev/null 2>&1; then
      echo "→ Installing graphify v${GRAPHIFY_VERSION} …"
      uv tool install "graphifyy==${GRAPHIFY_VERSION}" --quiet 2>/dev/null \
        && graphify install >/dev/null 2>&1 \
        || echo "[warn] graphify install failed — install manually: uv tool install graphifyy==${GRAPHIFY_VERSION} && graphify install"
    else
      echo "[warn] uv not found; skipping graphify v${GRAPHIFY_VERSION}"
    fi
  fi

  # renovate: datasource=github-releases depName=ctxrs/ctx extractVersion=^v(?<version>.*)$
  CTX_VERSION="0.24.0"
  if ! command -v ctx >/dev/null 2>&1; then
    echo "→ Installing ctx v${CTX_VERSION} …"
    case "$(uname -s)-$(uname -m)" in
      Linux-x86_64)              CTX_ASSET="ctx-linux-x64" ;;
      Linux-aarch64|Linux-arm64) CTX_ASSET="ctx-linux-aarch64" ;;
      Darwin-arm64)              CTX_ASSET="ctx-macos-arm64" ;;
      Darwin-x86_64)             CTX_ASSET="ctx-macos-x64" ;;
      *)                         CTX_ASSET="" ;;
    esac
    if [ -n "${CTX_ASSET}" ]; then
      CTX_TMP="$(mktemp -d)"
      CTX_BASE="https://github.com/ctxrs/ctx/releases/download/v${CTX_VERSION}"
      CTX_OK=""
      if curl --proto '=https' --tlsv1.2 -fsSL "${CTX_BASE}/${CTX_ASSET}" -o "${CTX_TMP}/ctx" \
         && curl --proto '=https' --tlsv1.2 -fsSL "${CTX_BASE}/SHA256SUMS" -o "${CTX_TMP}/SHA256SUMS"; then
        CTX_WANT="$(grep " ${CTX_ASSET}\$" "${CTX_TMP}/SHA256SUMS" | awk '{print $1}')"
        CTX_GOT="$(sha256_file "${CTX_TMP}/ctx")"
        [ -n "${CTX_WANT}" ] && [ "${CTX_WANT}" = "${CTX_GOT}" ] && CTX_OK=1
      fi
      if [ -n "${CTX_OK}" ]; then
        chmod +x "${CTX_TMP}/ctx" && mv "${CTX_TMP}/ctx" "${HOME}/.local/bin/ctx"
      else
        echo "[warn] ctx download/checksum failed — install manually from https://github.com/ctxrs/ctx/releases"
      fi
      rm -rf "${CTX_TMP}"
    else
      echo "[warn] no prebuilt ctx asset for $(uname -s)-$(uname -m)"
    fi
  fi
  if command -v ctx >/dev/null 2>&1; then
    ctx setup >/dev/null 2>&1 || true
  fi

  # renovate: datasource=github-releases depName=graykode/abtop extractVersion=^v(?<version>.*)$
  ABTOP_VERSION="0.5.3"
  if ! command -v abtop >/dev/null 2>&1; then
    echo "→ Installing abtop v${ABTOP_VERSION} …"
    case "$(uname -s)-$(uname -m)" in
      Linux-x86_64)              AB_ASSET="abtop-x86_64-unknown-linux-gnu.tar.xz" ;;
      Linux-aarch64|Linux-arm64) AB_ASSET="abtop-aarch64-unknown-linux-gnu.tar.xz" ;;
      Darwin-arm64)              AB_ASSET="abtop-aarch64-apple-darwin.tar.xz" ;;
      Darwin-x86_64)             AB_ASSET="abtop-x86_64-apple-darwin.tar.xz" ;;
      *)                         AB_ASSET="" ;;
    esac
    if [ -n "${AB_ASSET}" ]; then
      AB_TMP="$(mktemp -d)"
      AB_BASE="https://github.com/graykode/abtop/releases/download/v${ABTOP_VERSION}"
      if curl --proto '=https' --tlsv1.2 -fsSL "${AB_BASE}/${AB_ASSET}" -o "${AB_TMP}/abtop.tar.xz" \
         && curl --proto '=https' --tlsv1.2 -fsSL "${AB_BASE}/${AB_ASSET}.sha256" -o "${AB_TMP}/abtop.sha256" \
         && [ "$(awk '{print $1}' "${AB_TMP}/abtop.sha256")" = "$(sha256_file "${AB_TMP}/abtop.tar.xz")" ]; then
        tar -xJf "${AB_TMP}/abtop.tar.xz" -C "${AB_TMP}" \
          && find "${AB_TMP}" -type f -name abtop -exec mv {} "${HOME}/.local/bin/abtop" \; \
          && chmod +x "${HOME}/.local/bin/abtop"
      else
        echo "[warn] abtop download/checksum failed — install manually from https://github.com/graykode/abtop/releases"
      fi
      rm -rf "${AB_TMP}"
    else
      echo "[warn] no prebuilt abtop asset for $(uname -s)-$(uname -m)"
    fi
  fi

  # renovate: datasource=npm depName=codeburn
  CODEBURN_VERSION="0.9.15"
  if ! command -v codeburn >/dev/null 2>&1; then
    if command -v npm >/dev/null 2>&1; then
      echo "→ Installing codeburn v${CODEBURN_VERSION} …"
      npm install -g --prefix "${HOME}/.local" "codeburn@${CODEBURN_VERSION}" --silent 2>/dev/null \
        || echo "[warn] codeburn install failed — install manually: npm install -g --prefix \"\$HOME/.local\" codeburn@${CODEBURN_VERSION}"
    else
      echo "[warn] npm not found; skipping codeburn v${CODEBURN_VERSION}"
    fi
  fi

  # manual-pin (update SHA256 below together with OCR_VERSION)
  OCR_VERSION="1.14.17"
  if ! command -v ocr >/dev/null 2>&1; then
    echo "→ Installing ocr v${OCR_VERSION} …"
    case "$(uname -s)-$(uname -m)" in
      Linux-x86_64)              OCR_ASSET="opencodereview-linux-amd64";  OCR_SHA="6004b50f365deda63ed80fd58989c1e903b8fd707b663673892d4c201754d23a" ;;
      Linux-aarch64|Linux-arm64) OCR_ASSET="opencodereview-linux-arm64";  OCR_SHA="bd8a0d82c20abfb1ef25ae76a79405dbcd597f04c33180902bce5dc70c5670b4" ;;
      Darwin-arm64)              OCR_ASSET="opencodereview-darwin-arm64"; OCR_SHA="8bbb00436f6be9e8899d2b1588c2855217f28e71592fbdb917a1fc9e9ae32125" ;;
      Darwin-x86_64)             OCR_ASSET="opencodereview-darwin-amd64"; OCR_SHA="ec227a1a2c2d2d78ef622f9066d95c45ab3e0057a3c70c211e6a34dec15740f2" ;;
      *)                         OCR_ASSET=""; OCR_SHA="" ;;
    esac
    if [ -n "${OCR_ASSET}" ]; then
      OCR_TMP="$(mktemp -d)"
      OCR_URL="https://github.com/alibaba/open-code-review/releases/download/v${OCR_VERSION}/${OCR_ASSET}"
      if curl --proto '=https' --tlsv1.2 -fsSL "${OCR_URL}" -o "${OCR_TMP}/ocr" \
         && [ "${OCR_SHA}" = "$(sha256_file "${OCR_TMP}/ocr")" ]; then
        chmod +x "${OCR_TMP}/ocr" && mv "${OCR_TMP}/ocr" "${HOME}/.local/bin/ocr"
      else
        echo "[warn] ocr download/checksum failed — install manually from https://github.com/alibaba/open-code-review/releases"
      fi
      rm -rf "${OCR_TMP}"
    else
      echo "[warn] no prebuilt ocr asset for $(uname -s)-$(uname -m)"
    fi
  fi
fi

extra_msg=""
if [ "${#OVERLAY_SKILLS_SYNCED[@]}" -gt 0 ]; then
  extra_msg=" + overlay skills (${OVERLAY_SKILLS_SYNCED[*]})"
fi
echo "Global harness synced -> ${AGENTS_HOME}/AGENTS.md, ${MANIFEST_PATH}, and ${SKILLS_HOME}/{adversarial-audit,open-code-review-delegate,research,state-machine-audit,dev-coach,ub-mode}${extra_msg}"
