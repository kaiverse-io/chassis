# evals/

> **Bucket D.** Two different things get evaluated; they live apart because they answer different
> questions and fail differently.

| | `evals/dev/` — dev-agent evals | runtime / product evals |
| --- | --- | --- |
| Question | Does this skill, rule or tool make the *coding agent* better at working on this repo? | Does the *agent this product ships* do its job for users? |
| Subject | `.agents/skills/`, AGENTS.md rules, MCP tools | the product's own prompts, tools and policies |
| Runs | on agent-affecting PRs (`adlc-gate.yaml`), `just eval-gate` | the project's own pipeline; stamped under `evals/runtime/` only when `has_runtime_agent` is on |
| Gate | lift >= 0, zero regressed cases, within token/cost budget | the project's thresholds, usually pass^k |

`metrics.py` is shared: `pass@k`, `pass^k`, and cost per passing trial.

## Dev-agent evals (`evals/dev/`)

`just eval-gate` runs `evals/dev/ablate_skill.py --gate` over `evals/dev/golden/*.json` (files named
`*.example.json` are ignored, so a fresh stamp is a no-op with a notice, not a silent pass).

One fixture per skill: cases with `k` recorded trials for a `baseline` arm (without the skill) and
a `with_skill` arm, optionally with per-trial `tokens` and `cost_usd` and a `budget`. The gate fails
on **negative lift**, on **any case whose with-skill pass rate drops below baseline**, or when the
with-skill arm exceeds its budget. See `golden/skill-ablation.example.json`.

- **Golden cases are recorded, not authored.** Replay real tasks with and without the skill, store
  the outcomes. A hand-written pass/fail value proves nothing. Chassis ships no real fixtures
  because they are project-specific.
- **`lift == 0` passes but is flagged `prune_candidate`:** a skill with no measured benefit costs
  context on every session. `/dev-coach` reports it with the other pruning signals (see
  [chassis's skill-lifecycle-principles.md](https://github.com/kaiverse-io/chassis/blob/main/docs/explanation/skill-lifecycle-principles.md)
  for each trigger and its instrument).
- **Use `k >= 3` where a trial is non-deterministic.** `pass@k` says the agent *can* do it;
  `pass^k` says it *reliably* does. Gate on `pass^k` for anything a user depends on.
- **Cost per passing trial** counts every trial's tokens, failures included, so a skill that wins by
  burning 5x the tokens shows up.
- **Provenance & freshness (Inspect AI rule):** Record a top-level `provenance` block
  (`service.version`, `vcs.revision`, `vcs.dirty`, `skill_sha256` / `definition_sha256`,
  `gen_ai.request.model`). Both `ablate_skill.py --gate` and `passk_gate.py` reject `vcs.dirty: true`
  and fail when the recorded hash no longer matches the file on disk (pass `--allow-stale` to
  override hash drift during local checks).

## Do not over-build the runner

This directory reduces *recorded* results. For running trials, prefer an OSS runner:

- **[Inspect AI](https://inspect.aisi.org.uk/)** (UK AISI): Python tasks, solvers and scorers;
  `Epochs(n, reducers)` repeats each sample and reduces the scores (it ships a `pass_at_k` reducer;
  verify whether a `pass^k` reducer exists in your version before relying on one, or export the
  per-epoch scores into a fixture here). Best when you want sandboxed agent runs and logs.
- **[Promptfoo](https://www.promptfoo.dev/)**: YAML config, `--repeat` / `evaluateOptions.repeat`
  to run each test several times, assertions, and a red-teaming mode. Best for prompt and
  tool-routing checks that need no custom code.

Chassis adopts neither by default: both are heavy dependencies and the right pick depends on the
project. Add one when a fixture needs more than recorded booleans, and keep `ablate_skill.py` as
the gate that reads its exported results.

## Why eval-driven, not eval-at-the-end

The harness should exist at the **start** of the phase that exercises real model calls. An
unaudited LLM judge self-certifies: audit it (bias-test its error rate) before trusting it as a
gate. Adding a skill or MCP tool with no ablation is how context rot and tool misrouting start.
