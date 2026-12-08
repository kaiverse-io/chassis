# Memory index

<!-- One line per memory file:  - [Title](slug.md) — one-line hook -->
<!-- See AGENTS.md "Workflow & memory". Commit this dir to persist memory across rebuilds. -->
- [docker-outside-of-docker moby network](devcontainer-docker-outside-of-docker-moby.md) — feature build fails "exit code 100" behind docker.com-only networks; `"moby": false` and `"dockerDashComposeVersion": "none"` fix it
- [Devcontainer yarn apt key drift](devcontainer-yarn-apt-key-drift.md) — base image bakes in an expired `/etc/apt/sources.list.d/yarn.list`; `installYarnUsingApt: false` does not fix it — `RUN rm -f /etc/apt/sources.list.d/yarn.list` in `.devcontainer/Dockerfile` does
- [accept stamps HEAD only; import-linter zero-contract guard](accept-stamps-head-commit-only.md) — `just accept` tests committed `HEAD`, not dirty working trees; `_lint-imports` guards empty `.importlinter` files while default stamps ship 4 active day-0 contracts
- [Papercuts](papercuts.md) — public friction log read by `/dev-coach` to convert recurring mistakes into deterministic checks first
