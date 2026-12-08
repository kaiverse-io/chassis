#!/usr/bin/env bash
# Drives the graphify/ctx-before-raw-grep eval N times against a disposable clone of
# chassis's own repo, and reports a pass rate. Never wired into just ci/accept — costs
# real API calls, takes minutes, and the outcome is a model's choice, not a code fact.
set -euo pipefail

N="${1:-5}"
repo_root=$(git rev-parse --show-toplevel)
eval_dir="$repo_root/evals/chassis"
prompt=$(cat "$eval_dir/graphify-before-grep.prompt.md")

if ! command -v claude >/dev/null 2>&1; then
  echo "error: 'claude' CLI is not installed or not on PATH" >&2
  exit 1
fi

results_dir=$(mktemp -d)
scratch=""
cleanup() {
  if [ -n "${scratch:-}" ] && [ -d "$scratch" ]; then
    rm -rf "$scratch"
  fi
  if [ "${KEEP_EVAL_RESULTS:-0}" != "1" ] && [ -d "$results_dir" ]; then
    rm -rf "$results_dir"
  fi
}
trap cleanup EXIT

echo "Running $N trial(s) …"

for i in $(seq 1 "$N"); do
  scratch=$(mktemp -d)
  git clone --quiet "$repo_root" "$scratch"
  if [ -d "$repo_root/graphify-out" ]; then
    cp -R "$repo_root/graphify-out" "$scratch/graphify-out"
  fi
  if command -v graphify >/dev/null 2>&1; then
    (cd "$scratch" && graphify update . >/dev/null 2>&1 || true)
  fi
  out_file="$results_dir/trial-$i.jsonl"
  err_file="$results_dir/trial-$i.stderr"
  if ! (
    cd "$scratch"
    # stream-json, not json: we need the individual tool-call events to check
    # ordering, not just the final result.
    claude -p "$prompt" --output-format stream-json --verbose >"$out_file" 2>"$err_file"
  ); then
    echo "error: claude exited non-zero on trial $i:" >&2
    cat "$err_file" >&2 || true
    exit 1
  fi
  if [ ! -s "$out_file" ]; then
    echo "error: trial $i produced an empty transcript ($out_file)" >&2
    exit 1
  fi
  rm -rf "$scratch"
  scratch=""
done

python3 "$eval_dir/check_transcript.py" "$results_dir"/trial-*.jsonl
