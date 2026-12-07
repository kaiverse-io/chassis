---
name: docs-drafter
description: "Draft or update customer-facing FAQs and Diataxis wiki pages strictly from verified facts in docs/feature-map.md, OUTCOMES.md, docs/explanation/customers.md, passing tests, and merged PRs. Use when turning shipped features into accurate user-facing documentation without over-promising unshipped work."
audience: developer
metadata:
  owner: "project"
  last_reviewed: "2026-12-07"
  state: "proposed"
---

# Verified FAQ & Customer-Wiki Drafter

Drafts and updates customer-facing documentation (FAQs, onboarding guides, and Diataxis wiki pages) from **observed, verified repository evidence only**. Never document planned features, draft issues, or unverified claims as shipped behavior.

## Inputs & Evidence Rules

Follow the evidence hierarchy in `CONSTITUTION.md` (`T1` observed execution > `T2` proof > `T3` citation > `T4` analogy):

1. **Audience & positioning:** Read `OUTCOMES.md` and `docs/explanation/customers.md` first so headings, examples, and vocabulary match the project's **ICP and active personas** (`observed`/`inferred` claims only — never present `hypothesis` items as proven outcomes).
2. **Shipped surface:** Cross-check `docs/feature-map.md`, `README.md`, and `ARCHITECTURE.md` against actual code in `src/` and passing tests in `tests/` (or merged PRs/closed issues).
3. **Hard truthfulness gate:**
   - Every user-facing capability, flag, API route, or limit mentioned in a draft **must trace to a file path or passing test** verified in the current tree.
   - Mark any planned, gated, or unverified capability explicitly as **Planned / Not yet shipped** (or omit it from the customer FAQ).
   - Never fabricate metrics, benchmarks, customer quotes, or SLA guarantees.

## Diataxis & FAQ Layout

Route drafts into the existing Diataxis structure rather than inventing ad-hoc folders:

| Need | Target path | Purpose |
| --- | --- | --- |
| Quick answers & objection handling | `docs/reference/faq.md` *(or `docs/explanation/faq.md`)* | Short Q&A grouped by persona, citing verified behavior and known limitations |
| First-run onboarding | `docs/tutorials/` | Step-by-step path to first working outcome for a new user |
| Task recipes | `docs/how-to/` | Concrete recipes for real workflows and troubleshooting |
| CLI / API / config contracts | `docs/reference/` | Exact flags, schemas, and error modes verified against code |
| Concepts, ICP & trade-offs | `docs/explanation/` | Why the system works this way, plus `customers.md` |

## Steps

1. **Read audience & feature map:** Load `OUTCOMES.md`, `docs/explanation/customers.md`, and `docs/feature-map.md`. List the target personas and the shipped features to document.
2. **Verify against code & tests:** For each feature or FAQ question, inspect its entry point in `src/` and confirm at least one test in `tests/` (or `just ci` check) exercises the exact behavior, error messages, and defaults.
3. **Draft per persona:** Write concise, jargon-free answers structured around real user tasks, including explicit **Limitations / What is not supported** entries where code/tests show gaps.
4. **Cross-check links & accuracy:** Run `just ci` (including docs link checks) and verify every file path, flag, and behavior named in the draft matches the current working tree.
5. **Human PR review:** Open a PR for human sign-off before merging; never auto-publish docs directly.

## Static-Site Hosting (Tool-Agnostic)

Keep `chassis` and `just ci` fast by **not** bundling a Node/static-site build into the core template loop. When ready to publish a public customer wiki, point an external static-site generator (such as **MkDocs Material** or **Astro Starlight**) at `docs/` in a separate docs deploy workflow.
