#!/usr/bin/env bash
# Verifies vendored Opengrep Python/FastAPI taint ruleset (issue #76):
# - UPSTREAM.md, LICENSE, SHA256SUMS, and python-web-taint.yaml are stamped
# - sha256sum -c SHA256SUMS (and Python SHA-256 manifest check) passes
# - When opengrep is installed:
#   * lexical Path.is_relative_to() WITHOUT .resolve() is still flagged (ERROR),
#     while (base / user_input).resolve() + .is_relative_to(base.resolve()) passes
#   * async SSRF (httpx.AsyncClient, aiohttp.ClientSession), Path/FileResponse sinks,
#     asyncpg/sqlalchemy.text SQLi, JWT verify bypass, unsafe deserialization, and
#     secret == / != comparisons (both sides) are all caught at ERROR
#   * secret_name == "prod" metadata checks, jwt.get_unverified_header(tok) JWKS
#     lookup, and tests/** fixtures produce 0 ERROR findings.
set -euo pipefail

tmpdir="$1"
vendor_dir="$tmpdir/.opengrep/rules/vendor"

for f in UPSTREAM.md LICENSE SHA256SUMS python-web-taint.yaml; do
  test -f "$vendor_dir/$f" || { echo "FAIL: missing $vendor_dir/$f"; exit 1; }
done

if command -v sha256sum >/dev/null 2>&1; then
  (cd "$vendor_dir" && sha256sum -c SHA256SUMS >/dev/null)
elif command -v shasum >/dev/null 2>&1; then
  (cd "$vendor_dir" && shasum -a 256 -c SHA256SUMS >/dev/null)
fi

python3 - "$vendor_dir" <<'PY'
import hashlib, pathlib, sys

vdir = pathlib.Path(sys.argv[1])
raw_lines = [ln for ln in (vdir / "SHA256SUMS").read_text(encoding="utf-8").splitlines() if ln.strip()]
assert raw_lines, "SHA256SUMS is empty"
for ln in raw_lines:
    assert "  " in ln, f"SHA256SUMS entry must use two-space sha256sum format: {ln!r}"
    digest, rel = ln.split("  ", 1)
    target = vdir / rel.strip()
    assert target.is_file(), f"missing manifest target {target}"
    actual = hashlib.sha256(target.read_bytes()).hexdigest()
    assert actual == digest, f"SHA-256 mismatch for {rel}: expected {digest}, got {actual}"
print(f"Verified {len(raw_lines)} SHA256SUMS entry/entries.")
PY

if command -v opengrep >/dev/null 2>&1; then
  work="$(mktemp -d)"
  trap 'rm -rf "$work"' EXIT

  vuln="$work/vuln"
  mkdir -p "$vuln/src"

  cat > "$vuln/src/v_ssrf_sync.py" <<'PY'
import requests
from fastapi import FastAPI

app = FastAPI()


@app.get("/fetch-sync")
def ssrf_sync(target_url: str) -> None:
    requests.get(target_url, timeout=5)
PY

  cat > "$vuln/src/v_ssrf_httpx_async.py" <<'PY'
import httpx
from fastapi import FastAPI

app = FastAPI()


@app.get("/fetch-async-inline")
async def ssrf_httpx_inline(user_url: str) -> None:
    await httpx.AsyncClient().get(user_url)


@app.post("/fetch-async-ctx")
async def ssrf_httpx_ctx(user_url: str) -> None:
    async with httpx.AsyncClient() as client:
        await client.post(user_url)
PY

  cat > "$vuln/src/v_ssrf_aiohttp.py" <<'PY'
import aiohttp
from fastapi import FastAPI

app = FastAPI()


@app.get("/fetch-aiohttp")
async def ssrf_aiohttp(user_url: str) -> None:
    async with aiohttp.ClientSession() as session:
        await session.get(user_url)
PY

  cat > "$vuln/src/v_path_lexical.py" <<'PY'
from pathlib import Path
from fastapi import FastAPI

app = FastAPI()


@app.get("/lexical-inline")
def bad_lexical_inline(user_input: str) -> str:
    base = Path("/var/data")
    if not Path(user_input).is_relative_to(base):
        raise ValueError("denied")
    with open(user_input, encoding="utf-8") as fh:
        return fh.read()


@app.get("/lexical-var")
def bad_lexical_var(user_input: str) -> str:
    base = Path("/var/data").resolve()
    candidate = base / user_input
    if not candidate.is_relative_to(base):
        raise ValueError("denied")
    return candidate.read_text(encoding="utf-8")
PY

  cat > "$vuln/src/v_path_sinks.py" <<'PY'
from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import FileResponse

app = FastAPI()


@app.get("/bytes")
def bad_read_bytes(user_path: str) -> bytes:
    base = Path("/var/data")
    return (base / user_path).read_bytes()


@app.get("/file-response")
def bad_file_response(user_path: str) -> FileResponse:
    return FileResponse(user_path)
PY

  cat > "$vuln/src/v_cmd.py" <<'PY'
import asyncio
import subprocess
from fastapi import FastAPI

app = FastAPI()


@app.post("/run")
async def cmd_endpoint(cmd_arg: str) -> None:
    subprocess.run(cmd_arg, shell=True, check=False)
    await asyncio.create_subprocess_shell(cmd_arg)
PY

  cat > "$vuln/src/v_sql.py" <<'PY'
import sqlalchemy
from fastapi import FastAPI

app = FastAPI()


@app.get("/user")
async def sql_endpoint(db: object, conn: object, user_id: str) -> None:
    db.execute(f"SELECT * FROM users WHERE id = {user_id}")  # type: ignore[attr-defined]
    await conn.fetchrow(f"SELECT * FROM users WHERE id = {user_id}")  # type: ignore[attr-defined]
    sqlalchemy.text(f"SELECT * FROM users WHERE id = {user_id}")
PY

  cat > "$vuln/src/v_jwt.py" <<'PY'
import jwt


def bad_jwt_sig(token: str) -> dict[str, object]:
    return jwt.decode(token, options={"verify_signature": False})


def bad_jwt_none(token: str) -> dict[str, object]:
    return jwt.decode(token, algorithms=["none"])
PY

  cat > "$vuln/src/v_deser.py" <<'PY'
import dill
import marshal


def bad_deser(blob: bytes) -> object:
    return dill.loads(blob) if blob else marshal.loads(blob)
PY

  cat > "$vuln/src/v_timing.py" <<'PY'
def bad_compare_lhs(api_key: str, user_token: str) -> bool:
    return api_key == user_token


def bad_compare_rhs(user_token: str, webhook_secret: str) -> bool:
    return user_token == webhook_secret


def bad_compare_neq(expected_hmac: str, provided_sig: str) -> bool:
    return expected_hmac != provided_sig
PY

  vuln_json="$work/vuln.json"
  (cd "$vuln" && opengrep scan --config "$tmpdir/.opengrep/rules/" . --severity ERROR --json > "$vuln_json" 2>/dev/null) || true

  python3 - "$vuln_json" <<'PY'
import collections, json, pathlib, sys

data = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
counts: collections.Counter[tuple[str, str]] = collections.Counter()
for res in data.get("results", []):
    rel = res["path"].lstrip("./")
    rule_id = res["check_id"].rsplit(".", 1)[-1]
    counts[(rel, rule_id)] += 1

expected_min = {
    ("src/v_ssrf_sync.py", "vendor-python-taint-ssrf"): 1,
    ("src/v_ssrf_httpx_async.py", "vendor-python-taint-ssrf"): 2,
    ("src/v_ssrf_aiohttp.py", "vendor-python-taint-ssrf"): 1,
    ("src/v_path_lexical.py", "vendor-python-taint-path-traversal"): 2,
    ("src/v_path_sinks.py", "vendor-python-taint-path-traversal"): 2,
    ("src/v_cmd.py", "vendor-python-taint-command-injection"): 2,
    ("src/v_sql.py", "vendor-python-taint-sql-injection"): 3,
    ("src/v_jwt.py", "vendor-python-jwt-verification-bypass"): 2,
    ("src/v_deser.py", "vendor-python-unsafe-deserialization"): 2,
    ("src/v_timing.py", "vendor-python-timing-unsafe-secret-compare"): 3,
}

failures = []
for key, min_hits in expected_min.items():
    got = counts.get(key, 0)
    if got < min_hits:
        failures.append(f"{key[0]} [{key[1]}]: expected >= {min_hits} ERROR hit(s), got {got}")

if failures:
    print("FAIL: missing expected Opengrep taint/security findings:\n  " + "\n  ".join(failures))
    print("Actual counts:", dict(counts))
    sys.exit(1)
PY

  clean="$work/clean"
  mkdir -p "$clean/src" "$clean/tests"
  cat > "$clean/src/clean.py" <<'PY'
import hashlib
import hmac
import json
import os
import secrets
import subprocess
from pathlib import Path
import jwt
import sqlalchemy
from fastapi import FastAPI

app = FastAPI()


@app.get("/read-basename")
def safe_basename(filename: str) -> str:
    safe_name = os.path.basename(filename)
    with open(safe_name, encoding="utf-8") as fh:
        return fh.read()


@app.get("/read-resolved")
def safe_resolved_path(user_input: str) -> str:
    base = Path("/var/data")
    candidate = (base / user_input).resolve()
    if not candidate.is_relative_to(base.resolve()):
        raise ValueError("outside base directory")
    return candidate.read_text(encoding="utf-8")


@app.get("/read-resolved-reassign")
def safe_resolved_reassign(user_input: str) -> str:
    base = Path("/var/data").resolve()
    candidate = base / user_input
    candidate = candidate.resolve()
    if not candidate.is_relative_to(base):
        raise ValueError("outside base directory")
    with open(candidate, encoding="utf-8") as fh:
        return fh.read()


@app.get("/read-realpath")
def safe_realpath(user_input: str) -> str:
    base = os.path.realpath("/var/data")
    candidate = os.path.realpath(os.path.join(base, user_input))
    if os.path.commonpath([base, candidate]) != base:
        raise ValueError("outside base directory")
    with open(candidate, encoding="utf-8") as fh:
        return fh.read()


@app.post("/run")
def safe_run(cmd_arg: str) -> None:
    subprocess.run(["echo", cmd_arg], shell=False, check=False)


@app.get("/user")
async def safe_sql(db: object, conn: object, user_id: str) -> None:
    db.execute("SELECT * FROM users WHERE id = ?", (user_id,))  # type: ignore[attr-defined]
    await conn.fetchrow("SELECT * FROM users WHERE id = $1", user_id)  # type: ignore[attr-defined]
    sqlalchemy.text("SELECT * FROM users WHERE id = :uid")


def safe_jwks_jwt(tok: str, key: str) -> dict[str, object]:
    header = jwt.get_unverified_header(tok)
    _kid = header.get("kid")
    return jwt.decode(tok, key, algorithms=["RS256"])


def safe_deser(blob: str) -> object:
    return json.loads(blob)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def safe_compare_and_metadata(
    webhook_secret: str | None,
    api_key: str,
    provided: str,
    secret_name: str,
    secret_provider: str,
    api_key_id: str,
    hmac_algorithm: str,
    access_token_url: str,
    plugin_file: Path,
    digest: str,
) -> bool:
    if secret_name == "prod" or secret_provider != "vault":
        return False
    if api_key_id == "k1" or hmac_algorithm != "sha256" or access_token_url == "https://example.invalid":
        return False
    if _sha256(plugin_file) != digest:
        return False
    if webhook_secret is None or webhook_secret == "":
        return False
    return hmac.compare_digest(webhook_secret, provided) and secrets.compare_digest(api_key, provided)
PY

  cat > "$clean/tests/test_excluded.py" <<'PY'
import jwt


def test_fixture_excluded(api_key: str, user_token: str, tok: str) -> None:
    assert (api_key == user_token) is False
    jwt.decode(tok, options={"verify_signature": False})
PY

  clean_json="$work/clean.json"
  (cd "$clean" && opengrep scan --config "$tmpdir/.opengrep/rules/" . --severity ERROR --json > "$clean_json" 2>/dev/null) || true

  python3 - "$clean_json" <<'PY'
import json, pathlib, sys

data = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
results = data.get("results", [])
if results:
    summary = [f"{r['path']}:{r['start']['line']} {r['check_id']}" for r in results]
    print(f"FAIL: vendor taint rules produced {len(results)} ERROR false positive(s):\n  " + "\n  ".join(summary))
    sys.exit(1)
PY

  warn_ids=$(cd "$clean" && opengrep scan --config "$tmpdir/.opengrep/rules/" . --severity WARNING --json 2>/dev/null \
    | python3 -c 'import json, sys; d = json.load(sys.stdin); print("\n".join(sorted({r["check_id"].rsplit(".", 1)[-1] for r in d.get("results", [])})))')
  printf '%s\n' "$warn_ids" | grep -qx "vendor-python-jwt-unverified-header" || {
    echo "FAIL: expected vendor-python-jwt-unverified-header at WARNING severity on jwt.get_unverified_header(tok) (got: $warn_ids)"
    exit 1
  }
fi

echo "ok: vendored Opengrep Python/FastAPI taint ruleset and SHA256SUMS verified"
