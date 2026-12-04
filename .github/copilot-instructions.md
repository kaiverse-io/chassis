# Copilot Instructions

Read `AGENTS.md` first — it is the canonical instruction file for `kaiverse-io/chassis`.

Key context:
- `AGENTS.md` — repo structure, generic-only rules, self-dogfooding gates, and forbidden patterns
- `copier.yml` — template variables, defaults, and Copier `_tasks`
- `template/` — Jinja2 template files stamped into downstream projects
- `SECURITY.md` — supported surface and security boundaries
- `tests/checks/` — deterministic stamp verification scripts run by `just accept`

Key rules: keep the template generic (no consuming-project references), verify with `just ci` / `just accept`, and never add `Co-authored-by` trailers.
