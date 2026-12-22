#!/usr/bin/env bash
# Verifies #100: prefix-indexed check_dry.py scale + exactness, ablate_skills.py verdicts,
# opt-in PLANS.md/feature_list.json, and docs/how-to/host-credential-broker.md.
set -euo pipefail

repo_root="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
tmpdir="$1"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

test -f "$tmpdir/docs/how-to/host-credential-broker.md" || {
  echo "FAIL: missing docs/how-to/host-credential-broker.md"
  exit 1
}
test -f "$tmpdir/scripts/ablate_skills.py" || {
  echo "FAIL: missing scripts/ablate_skills.py"
  exit 1
}
grep -q '^scripts/ablate_skills.py ' "$tmpdir/CODEOWNERS" || {
  echo "FAIL: scripts/ablate_skills.py missing from CODEOWNERS"
  exit 1
}
test ! -e "$tmpdir/PLANS.md" || {
  echo "FAIL: PLANS.md stamped when include_long_horizon_plans=false"
  exit 1
}
test ! -e "$tmpdir/feature_list.json" || {
  echo "FAIL: feature_list.json stamped when include_long_horizon_plans=false"
  exit 1
}

# Opt-in include_long_horizon_plans=true stamps PLANS.md & valid feature_list.json.
plans="$work/plans"
copier copy "$repo_root" "$plans" --vcs-ref=HEAD --defaults --skip-tasks --trust \
  --data "project_name=PlansProject" --data "python_package_name=plans_project" \
  --data "description=Plans check" --data "author_name=Test" \
  --data "author_email=test@example.com" --data "github_owner=kaiverse-io" \
  --data "license=Proprietary" --data "include_long_horizon_plans=true" \
  --overwrite --quiet >/dev/null
test -f "$plans/PLANS.md" || { echo "FAIL: missing PLANS.md"; exit 1; }
python3 -c 'import json, sys; d=json.load(open(sys.argv[1])); assert d["features"][0]["passes"] is False' "$plans/feature_list.json"

# Skill ablation runner verdicts: KEEP, PRUNE_CANDIDATE, REGRESS.
python3 - "$tmpdir/scripts/ablate_skills.py" "$work" <<'PY'
import json, pathlib, subprocess, sys

script, w = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
cases = {
    "keep.json": {
        "subject": "keep-skill",
        "cases": [{"id": "c1", "baseline": {"trials": [True, False], "tokens": [100, 100], "rework_turns": [2, 2]}, "treatment": {"trials": [True, True], "tokens": [100, 100], "rework_turns": [1, 1]}}],
    },
    "prune.json": {
        "subject": "prune-skill",
        "cases": [{"id": "c1", "baseline": {"trials": [True, True], "tokens": [100, 100]}, "treatment": {"trials": [True, True], "tokens": [120, 120]}}],
    },
    "regress.json": {
        "subject": "regress-skill",
        "cases": [{"id": "c1", "baseline": {"trials": [True, True], "tokens": [100, 100]}, "treatment": {"trials": [True, False], "tokens": [100, 100]}}],
    },
}
for name, payload in cases.items():
    (w / name).write_text(json.dumps(payload), encoding="utf-8")

res_k = subprocess.run([sys.executable, str(script), "--strict-keep", str(w / "keep.json")], capture_output=True, text=True, check=False)
assert res_k.returncode == 0 and json.loads(res_k.stdout)[0]["verdict"] == "KEEP", res_k.stdout
res_p = subprocess.run([sys.executable, str(script), "--strict-keep", str(w / "prune.json")], capture_output=True, text=True, check=False)
assert res_p.returncode == 1 and json.loads(res_p.stdout)[0]["verdict"] == "PRUNE_CANDIDATE", res_p.stdout
res_r = subprocess.run([sys.executable, str(script), "--gate", str(w / "regress.json")], capture_output=True, text=True, check=False)
assert res_r.returncode == 1 and json.loads(res_r.stdout)[0]["verdict"] == "REGRESS", res_r.stdout
PY

# Scale & exactness benchmark on synthetic 25k LOC repo (500 files x 50 LOC) with 1 planted duplicate.
python3 - "$tmpdir/scripts/check_dry.py" "$work/scale" <<'PY'
import pathlib, subprocess, sys, time

script, sdir = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
sdir.mkdir(parents=True, exist_ok=True)
ops = ("+", "-", "*", "|", "&", "^")
for i in range(500):
    body = [f"def fn_{i}(a: int, b: int) -> int:"]
    n_stmts = 10 + (i % 10)
    for k in range(1, n_stmts + 1):
        op = ops[(i + k) % len(ops)]
        if (i + k) % 3 == 0:
            body.append(f"    val_{k} = (a {op} {k}) if b > {k} else (a - {k})")
        elif (i + k) % 3 == 1:
            body.append(f"    val_{k} = (a {op} b) + {k}")
        else:
            body.append(f"    val_{k} = [a {op} {k}, b]")
    body.append("    return val_1")
    body.extend([""] * max(0, 50 - len(body)))
    (sdir / f"mod_{i:03d}.py").write_text("\n".join(body) + "\n", encoding="utf-8")

t0 = time.monotonic()
clean = subprocess.run([sys.executable, str(script), "--root", str(sdir), "--threshold", "0.8", "."], capture_output=True, text=True, check=False)
elapsed = time.monotonic() - t0
print(f"check_dry.py 25k-LOC benchmark: {elapsed:.3f}s (rc={clean.returncode})")
assert elapsed < 10.0, f"check_dry.py too slow on 25k LOC: {elapsed:.3f}s"

(sdir / "dup.py").write_text((sdir / "mod_000.py").read_text(encoding="utf-8").replace("fn_0", "fn_dup"), encoding="utf-8")
bad = subprocess.run([sys.executable, str(script), "--root", str(sdir), "--threshold", "0.8", "."], capture_output=True, text=True, check=False)
assert bad.returncode == 1 and "DRY similarity" in bad.stderr, bad.stderr
PY

echo "ok: scale DRY index, skill ablation verdicts, PLANS.md opt-in, and credential broker guide verified"
