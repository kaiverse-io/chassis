# evals/runtime/

> Runtime / product evals: does the agent *this project ships* do its job for users? (Dev-agent
> evals, which score the coding agent's skills, live in `evals/dev/`. Shared maths: `evals/metrics.py`.)

## Consistency gate: pass^k

`just eval-runtime` runs `passk_gate.py` over `golden/*.json`: mean `pass^k` must meet each
fixture's `min_pass_hat_k`. `pass@k` says the agent *can* do a task; `pass^k` says it does so
*every* time, which is what a user depends on. Record `k >= 3` trials per case from the real agent
(`*.example.json` is ignored; an empty directory is a no-op with a notice, not a silent pass).

## Trace-to-eval error analysis (the loop that fills `golden/`)

1. Trace every run with the GenAI attributes in `agent_contract/telemetry.py`.
2. Sample real traces (start with ~100, failures and successes). Read them; write one free-text
   note per failure (open coding). Do not start from a generic rubric.
3. Group notes into a failure taxonomy (axial coding) and count. Fix the top categories first.
4. Turn each recurring failure into a `golden/` case with its recorded trials, plus a cheap code
   check where one is possible. Use an LLM judge only for what code cannot check, and audit the
   judge against human labels before trusting it as a gate.
5. Repeat on new traces after each change. Stop when new traces surface no new failure categories.

## Red teaming (Promptfoo slot, on demand)

Red teaming generates adversarial tests with model calls, so it costs money and is never part of
`just ci`. Add a `promptfooconfig.yaml` when you have a target, shaped like (verified against
Promptfoo's red-team docs):

```yaml
targets:
  - id: <provider:model-or-http-endpoint>
    label: <your-agent>
redteam:
  purpose: <what the agent is for and what it must never do>
  numTests: 5
  plugins: [<plugin ids; start with prompt-injection and excessive-agency categories>]
  strategies: [<strategy ids>]
```

Run it with `npx promptfoo redteam run`; fix findings as `golden/` cases so they stay fixed.
