#!/usr/bin/env bash
# Verifies vendored Opengrep Python/FastAPI taint ruleset (issue #76):
# - UPSTREAM.md, LICENSE, SHA256SUMS, and python-web-taint.yaml are stamped
# - SHA256SUMS matches python-web-taint.yaml exactly
# - When opengrep is installed: seeded 7-class vulnerable fixture fails at ERROR
#   and clean safe-API fixture produces 0 ERROR findings.
set -euo pipefail

tmpdir="$1"
vendor_dir="$tmpdir/.opengrep/rules/vendor"

for f in UPSTREAM.md LICENSE SHA256SUMS python-web-taint.yaml; do
  test -f "$vendor_dir/$f" || { echo "FAIL: missing $vendor_dir/$f"; exit 1; }
done

python3 - "$vendor_dir" <<'PY'
import hashlib, pathlib, sys

vdir = pathlib.Path(sys.argv[1])
lines = [ln.strip() for ln in (vdir / "SHA256SUMS").read_text(encoding="utf-8").splitlines() if ln.strip()]
assert lines, "SHA256SUMS is empty"
for ln in lines:
    digest, rel = ln.split(None, 1)
    target = vdir / rel.lstrip("*")
    assert target.is_file(), f"missing manifest target {target}"
    actual = hashlib.sha256(target.read_bytes()).hexdigest()
    assert actual == digest, f"SHA-256 mismatch for {rel}: expected {digest}, got {actual}"
print(f"Verified {len(lines)} SHA256SUMS entry/entries.")
PY

if command -v opengrep >/dev/null 2>&1; then
  work="$(mktemp -d)"
  trap 'rm -rf "$work"' EXIT

  vuln="$work/vuln"
  mkdir -p "$vuln/src"
  cat > "$vuln/src/vuln.py" <<'PY'
import asyncio
import dill
import jwt
import marshal
import os
import requests
import subprocess
from fastapi import FastAPI

app = FastAPI()


@app.get("/fetch")
def ssrf_endpoint(target_url: str) -> None:
    requests.get(target_url, timeout=5)


@app.get("/read")
def traversal_endpoint(filename: str) -> str:
    with open(filename, encoding="utf-8") as fh:
        return fh.read()


@app.post("/run")
async def cmd_endpoint(cmd_arg: str) -> None:
    subprocess.run(cmd_arg, shell=True, check=False)
    await asyncio.create_subprocess_shell(cmd_arg)


@app.get("/user")
def sql_endpoint(db: object, user_id: str) -> None:
    query = f"SELECT * FROM users WHERE id = {user_id}"
    db.execute(query)  # type: ignore[attr-defined]


def bad_jwt(token: str) -> dict[str, object]:
    return jwt.decode(token, options={"verify_signature": False})


def bad_deser(blob: bytes) -> object:
    return dill.loads(blob) if blob else marshal.loads(blob)


def bad_compare(webhook_secret: str, provided: str) -> bool:
    return webhook_secret == provided
PY

  found_ids=$(cd "$vuln" && opengrep scan --config "$tmpdir/.opengrep/rules/" . --severity ERROR --json 2>/dev/null \
    | python3 -c 'import json, sys; d = json.load(sys.stdin); print("\n".join(sorted({r["check_id"].rsplit(".", 1)[-1] for r in d.get("results", [])})))')

  for rule_id in \
    vendor-python-taint-ssrf \
    vendor-python-taint-path-traversal \
    vendor-python-taint-command-injection \
    vendor-python-taint-sql-injection \
    vendor-python-jwt-verification-bypass \
    vendor-python-unsafe-deserialization \
    vendor-python-timing-unsafe-secret-compare; do
    printf '%s\n' "$found_ids" | grep -qx "$rule_id" || {
      echo "FAIL: $rule_id did not fire on vulnerable fixture (found: $found_ids)"
      exit 1
    }
  done

  clean="$work/clean"
  mkdir -p "$clean/src"
  cat > "$clean/src/clean.py" <<'PY'
import hmac
import json
import os
import subprocess
import jwt
from fastapi import FastAPI

app = FastAPI()


@app.get("/read")
def safe_read(filename: str) -> str:
    safe_name = os.path.basename(filename)
    with open(safe_name, encoding="utf-8") as fh:
        return fh.read()


@app.post("/run")
def safe_run(cmd_arg: str) -> None:
    subprocess.run(["echo", cmd_arg], shell=False, check=False)


@app.get("/user")
def safe_sql(db: object, user_id: str) -> None:
    db.execute("SELECT * FROM users WHERE id = ?", (user_id,))  # type: ignore[attr-defined]


def safe_jwt(token: str, key: str) -> dict[str, object]:
    return jwt.decode(token, key, algorithms=["HS256"])


def safe_deser(blob: str) -> object:
    return json.loads(blob)


def safe_compare(webhook_secret: str | None, provided: str) -> bool:
    if webhook_secret is None or webhook_secret == "":
        return False
    return hmac.compare_digest(webhook_secret, provided)
PY

  ok_count=$(cd "$clean" && opengrep scan --config "$tmpdir/.opengrep/rules/" . --severity ERROR --json 2>/dev/null \
    | python3 -c 'import json, sys; d = json.load(sys.stdin); print(len(d.get("results", [])))')
  [ "$ok_count" -eq 0 ] || {
    echo "FAIL: vendor taint rules produced $ok_count ERROR false positives on clean fixture"
    exit 1
  }
fi

echo "ok: vendored Opengrep Python/FastAPI taint ruleset and SHA256SUMS verified"
