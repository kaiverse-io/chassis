---
kind: explanation
status: active
last_reviewed: 2026-12-07
---

# Devcontainer persistence: what survives a rebuild, and what doesn't

Every devcontainer eventually gets rebuilt — a base image updates, a `Dockerfile` change needs
picking up, or something just gets into a bad state and a clean rebuild is the fastest fix. This
explains exactly what data lives where in this chassis's devcontainer setup, so "did I just lose
that?" has a definite answer instead of a guess.

## The three storage mechanisms, and their guarantees

A devcontainer's *own* filesystem (the writable layer on top of its image) is always thrown away
on rebuild — that's the point of a rebuild. Anything you want to survive has to live somewhere
else. This template uses three different somewhere-elses, each with a different guarantee:

| Mechanism | Survives rebuild? | Survives a different host? | Used for |
|---|---|---|---|
| **Git-tracked files** | Always | Always (it's in the repo) | `.agents/memory/`, source, docs — anything that should be portable to a fresh clone |
| **Docker named volume** | Only if the volume itself isn't recreated | No — tied to this Docker daemon, and lives on its VM disk, not the host disk | `uv-cache`, `precommit-cache`, `pnpm-cache` (when `include_ts` is enabled), any project-specific data store (e.g. Postgres) |
| **Host bind mount** | Only if the host path is itself durable | No — by definition, it's this host's path | `~/.claude` (the whole tree, including `projects/`), `~/.claude.json` (account, trust, and MCP state), `~/.gitconfig`, `~/.ssh`, `~/.config/gh`, plus opt-in `/var/run/docker.sock` (`enable_docker_outside_of_docker`) — real host state visible inside the container |

The bind mount's "only if" is the one that bites people. `devcontainer.json`'s `mounts` array
binds `${localEnv:HOME}/.claude` from whatever machine is running the devcontainer. On a laptop
running Docker Desktop, that's a real, durable path — the bind mount works perfectly and always
has. On a remote or cloud-hosted devcontainer runner, `${localEnv:HOME}` may point at something
ephemeral that doesn't survive a rebuild of the *runner* itself, not just the container — and
there's no way to tell which situation you're in just by looking at `devcontainer.json`.

## Why `settings.json` is carved out of the shared `~/.claude` mount

The host bind mount above is genuinely shared: every devcontainer built from this template, plus
the host's own Claude Code, all read and write the *same* `~/.claude` directory. For most of that
directory this is fine or actively desired — `~/.claude/projects/<slug>` is already partitioned
per project by Claude Code itself, and `~/.claude/skills` is meant to be shared (that's how
`graphify`/`ctx` register their skills once and have them available everywhere).

`~/.claude/settings.json` is the one path in that tree that is a *single, non-partitioned* file
holding permissions, hooks, and other behavior-affecting config — and it is genuinely dangerous
to share. Any container-side write to it — a permissions change, a hook, an install script's
undocumented default — silently reconfigures every sibling container's live session *and* the
host's own Claude Code, in one write, with no warning at the point of failure. See
[ADR-003](../decisions/adrs/adr-003-settings-json-isolation.md) for the decision record.

The fix does not touch the shared `~/.claude` mount itself — it adds a **second, more specific
mount** on top of it, at exactly `~/.claude/settings.json`, sourced from a file inside the
project's own `.devcontainer/` (`.devcontainer/claude-user-settings.json`). Docker resolves
overlapping mounts by specificity, so this shadows the parent mount for that one path only; every
other path under `~/.claude` (skills, credentials, `projects/`) still falls through to the real
shared host directory exactly as before, with no durability change. Each project gets its own
independent settings.json for its container; nothing written there is reachable from the host or
from any other project's container, by construction — not by policy or agent discipline.

That shadow file is **generated, not committed.** It doubles as the live user-level
`settings.json` the container's Claude Code writes into (model, effort, onboarding flags), so
tracking it would dirty the tree every session and risk committing one developer's prefs for
everyone — the same reason `.env` is gitignored while `.env.example` is committed. It's listed in
`.gitignore`, and `devcontainer.json`'s `initializeCommand` creates it as `{}` on the host before
the container starts if it's absent (so the bind source is always a real file, never a
Docker-created directory on a fresh clone). Project-specific Claude Code settings that genuinely need to travel with the repo
(e.g. hooks, permissions, or future OTLP collector settings mentioned in [harness-and-cockpit.md](harness-and-cockpit.md)) belong in the
*project-scoped* `.claude/settings.json` (committed, stamped by this template), which Claude Code
already layers on top of the user-scoped one — that path was never part of the problem.

## Agent memory: what is git-tracked, and what is not

`.agents/memory/` holds project lessons an agent writes on purpose, one file per insight. It is
git-tracked, so it is portable to a fresh clone and immune to any devcontainer or host question.
Because it travels with the repo it is also **public if the repo is**: it is for decisions,
gotchas and conventions, never for personal context.

Claude Code's own auto-memory (`~/.claude/projects/<project-slug>/memory`) is a different thing.
It records personal context (preferences, budgets, decisions about the operator's own work) and
lives on the bind-mounted `~/.claude`, so it persists on a local devcontainer and is lost on a
remote or cloud rebuild. Earlier versions of this template symlinked that path into
`.agents/memory/` to fix the loss. That made every auto-written note a repo change, and in a
public project a published one, which cannot be undone. The link was removed: lost auto-memory
is recoverable (the agent relearns it, and anything worth keeping can be written to
`.agents/memory/` deliberately); a published note is not.

The lesson generalizes: **if data must survive independent of the devcontainer's host and is
safe to publish, put it in git. If it is personal, it does not belong in the repo.** Session
transcripts are the other case (not meant to be committed), which is why the other two
mechanisms exist.

## Why session transcripts do NOT get their own named volume

Claude Code session transcripts (`~/.claude/projects/<slug>/*.jsonl`) can't go in git — they're
local working data, not source. An earlier version of this template nested a Docker **named
volume** at the specific path `~/.claude/projects`, inside the existing `~/.claude` bind mount,
reasoning that the bind mount alone isn't durable on a remote/cloud devcontainer runner where
`${localEnv:HOME}` may not resolve to a real host path:

```yaml
volumes:
  - claude-projects:/home/vscode/.claude/projects   # REVERTED — do not reintroduce
```

That reasoning was correct for the remote/cloud case, but wrong for the common case this
template actually targets: a laptop running Docker Desktop. There, the named volume lives on
the *Docker Desktop VM's own virtual disk*, not the host machine's disk — it is not, in fact,
more durable than the host bind mount it was meant to protect. Worse, it's **less** durable in a
specific, easy-to-hit way: Docker recreates a named volume's underlying storage whenever the
compose project identity changes (certain `devcontainer.json` features/config changes trigger a
rebuild that Docker treats as a new volume), and a fresh volume starts **empty** — Docker
doesn't merge old and new, it just replaces what's visible at that path. A routine rebuild can
therefore silently orphan every prior session with no host-side trace.

The principle this proved: **a "safety net" that's less durable than the thing it protects is a
new failure mode, not a hedge.** `~/.claude/projects` now falls through to the plain `~/.claude`
host bind mount, same as everything else under `~/.claude`. Headless cloud sandboxes and CI jobs
instead run against the stamped repository's two-stage `Layer 1 (runtime)` container image
(`.github/workflows/runtime-image.yaml`) or `just ci-remote` with zero host mounts, keeping
interactive devcontainer persistence optimized for local Docker hosts.

## What this means for tools that keep their own state

Two local tools documented in [docs/explanation/harness-and-cockpit.md](harness-and-cockpit.md)
keep working state outside the three mechanisms above:

- **`ctx`'s session-history index (`~/.ctx`):** rebuilt automatically via `ctx setup` in
  `post-create.sh` and `session-start-cockpit.sh`, self-healing by re-indexing surviving session
  transcripts.
- **`workflow_guard.py`'s local state (`~/.local/state/workflow-guard/`):** stores machine-local
  `friction.jsonl` and `stop-seen.json`. Inside a devcontainer (without a host mount at
  `~/.local/state`), this directory lives on the container's writable layer and resets on rebuild,
  whereas bare-host harness runs persist it across sessions in the user's home directory.

Nesting a named volume at either path would carry the same Docker Desktop volume-recreation trap
`claude-projects` hit above. Keep durable lessons in git-tracked `.agents/memory/` instead.
