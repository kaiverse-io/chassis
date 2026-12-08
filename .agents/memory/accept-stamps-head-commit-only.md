---
name: accept-stamps-head-commit-only
description: "just accept stamps committed HEAD (--vcs-ref=HEAD), so uncommitted template edits are not tested; _lint-imports guards empty .importlinter configs while default stamps ship 4 day-0 contracts"
metadata:
  type: project
---

`just accept` runs `copier copy . --vcs-ref=HEAD`: it stamps the **last commit**, not the
working tree. Uncommitted template edits are not exercised at all — commit on a feature branch
before running `just accept` (or pass `--vcs-ref=HEAD` only after committing).

Separately, `import-linter >= 2.16` exits `1` when `.importlinter` defines zero contracts
("No contracts found in the configuration"). Default stamps now ship 4 active day-0 contracts in
`template/.importlinter.jinja`, while `just _lint-imports` keeps its `[importlinter:contract:`
guard (tested by `tests/checks/import-linter-empty-slot.sh`) so downstream repos that clear
contracts temporarily do not hit an opaque tool crash.
