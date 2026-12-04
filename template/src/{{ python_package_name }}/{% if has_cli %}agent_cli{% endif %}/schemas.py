# CHASSIS-OWNED (has_cli): stamped by chassis — extend via product slots, do not edit here.
"""Stdlib-only JSON answer-schema loading and structural payload validation."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

_VALID_JSON_TYPES: frozenset[str] = frozenset(
    {"object", "array", "string", "integer", "number", "boolean", "null"}
)


def _candidate_paths(name: str, schemas_dir: Path) -> list[Path]:
    raw = name.strip()
    if raw.endswith(".json"):
        return [schemas_dir / raw]
    dash_slug = raw.replace(" ", "-").replace("_", "-")
    under_slug = raw.replace(" ", "_").replace("-", "_")
    seen: list[Path] = []
    for cand in (
        schemas_dir / f"{raw}.schema.json",
        schemas_dir / f"{dash_slug}.schema.json",
        schemas_dir / f"{under_slug}.schema.json",
        schemas_dir / f"{raw}.json",
        schemas_dir / f"{dash_slug}.json",
    ):
        if cand not in seen:
            seen.append(cand)
    return seen


def _contained_file(candidate: Path, base: Path) -> Path | None:
    try:
        resolved = candidate.resolve()
    except OSError:
        return None
    if resolved == base or not resolved.is_relative_to(base):
        return None
    return resolved if resolved.is_file() else None


def _resolve_path_candidate(candidate: Path, base: Path) -> Path | None:
    if not candidate.is_absolute():
        inside = _contained_file(base / candidate, base)
        if inside is not None:
            return inside
    return _contained_file(candidate, base)


def resolve_schema_path(
    schema_name_or_path: str | Path,
    *,
    schemas_dir: Path = Path("schemas/cli"),
) -> Path | None:
    """Resolve a schema name or path strictly inside `schemas_dir`, or return None."""
    if isinstance(schema_name_or_path, str) and not schema_name_or_path.strip():
        raise ValueError("schema_name_or_path must not be empty")
    if not schemas_dir.is_dir():
        return None
    base = schemas_dir.resolve()
    if isinstance(schema_name_or_path, Path):
        return _resolve_path_candidate(schema_name_or_path, base)

    raw = schema_name_or_path.strip()
    direct = Path(raw)
    if "/" in raw or "\\" in raw or direct.is_absolute():
        return _resolve_path_candidate(direct, base)
    for cand in _candidate_paths(raw, base):
        found = _contained_file(cand, base)
        if found is not None:
            return found
    return None


def load_answer_schema(
    schema_name_or_path: str | Path,
    *,
    schemas_dir: Path = Path("schemas/cli"),
) -> dict[str, Any]:
    """Load a JSON Schema object from an explicit path or `<schemas_dir>/<name>.schema.json`."""
    resolved = resolve_schema_path(schema_name_or_path, schemas_dir=schemas_dir)
    if resolved is None:
        raise FileNotFoundError(
            f"answer schema not found for {schema_name_or_path!r} in {schemas_dir}"
        )
    try:
        parsed = json.loads(resolved.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError(f"invalid JSON in schema {resolved}: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError(f"schema {resolved} must be a JSON object")
    return dict(parsed)


def validate_schema_document(
    schema: Mapping[str, Any],
    *,
    source: str = "<schema>",
) -> list[str]:
    """Verify a parsed JSON schema file declares `$schema` and a valid `type`."""
    errors: list[str] = []
    schema_uri = schema.get("$schema")
    if not isinstance(schema_uri, str) or not schema_uri.strip():
        errors.append(f"{source}: missing non-empty '$schema' field")
    raw_type = schema.get("type")
    if isinstance(raw_type, str):
        if raw_type not in _VALID_JSON_TYPES:
            errors.append(f"{source}: unsupported 'type' {raw_type!r}")
    elif isinstance(raw_type, list) and raw_type:
        bad = [t for t in raw_type if not isinstance(t, str) or t not in _VALID_JSON_TYPES]
        if bad:
            errors.append(f"{source}: unsupported 'type' entries {bad!r}")
    else:
        errors.append(f"{source}: missing 'type' field")
    return errors


def validate_schemas_dir(schemas_dir: Path = Path("schemas/cli")) -> list[str]:
    """Validate every `*.schema.json` under `schemas_dir`."""
    if not schemas_dir.is_dir():
        return []
    errors: list[str] = []
    for path in sorted(schemas_dir.glob("*.schema.json")):
        try:
            doc = load_answer_schema(path, schemas_dir=schemas_dir)
        except (OSError, ValueError) as exc:
            errors.append(str(exc))
            continue
        errors.extend(validate_schema_document(doc, source=path.as_posix()))
    return errors


def _matches_type(value: Any, expected: str) -> bool:
    if expected == "null":
        return value is None
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return (
            isinstance(value, int | float)
            and not isinstance(value, bool)
            and not (isinstance(value, float) and (math.isnan(value) or math.isinf(value)))
        )
    if expected == "string":
        return isinstance(value, str)
    if expected == "array":
        return isinstance(value, list)
    if expected == "object":
        return isinstance(value, Mapping)
    return True


def _json_equal(left: Any, right: Any) -> bool:
    if isinstance(left, bool) != isinstance(right, bool):
        return False
    if isinstance(left, Mapping) and isinstance(right, Mapping):
        if set(left) != set(right):
            return False
        return all(_json_equal(left[k], right[k]) for k in left)
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(
            _json_equal(a, b) for a, b in zip(left, right, strict=True)
        )
    return bool(left == right)


def _check_type(payload: Any, schema: Mapping[str, Any], path: str) -> str | None:
    raw_type = schema.get("type")
    if raw_type is None:
        return None
    allowed = [raw_type] if isinstance(raw_type, str) else list(raw_type)
    if any(_matches_type(payload, t) for t in allowed if isinstance(t, str)):
        return None
    label = " | ".join(str(t) for t in allowed)
    return f"{path}: expected {label}, got {type(payload).__name__}"


def _validate_object(
    payload: Mapping[str, Any],
    schema: Mapping[str, Any],
    path: str,
) -> list[str]:
    errors: list[str] = []
    req = schema.get("required")
    if isinstance(req, Sequence) and not isinstance(req, str | bytes):
        for key in req:
            if isinstance(key, str) and key not in payload:
                errors.append(f"{path}: missing required property '{key}'")

    props = schema.get("properties")
    prop_map = props if isinstance(props, Mapping) else {}
    addl = schema.get("additionalProperties", True)
    for key, val in payload.items():
        key_str = str(key)
        child_path = f"{path}.{key_str}"
        if key_str in prop_map and isinstance(prop_map[key_str], Mapping):
            errors.extend(validate_against_schema(val, prop_map[key_str], path=child_path))
        elif addl is False:
            errors.append(f"{path}: unexpected additional property '{key_str}'")
        elif isinstance(addl, Mapping):
            errors.extend(validate_against_schema(val, addl, path=child_path))
    return errors


def _validate_array(payload: list[Any], schema: Mapping[str, Any], path: str) -> list[str]:
    items = schema.get("items")
    errors: list[str] = []
    if isinstance(items, Mapping):
        for idx, item in enumerate(payload):
            errors.extend(validate_against_schema(item, items, path=f"{path}[{idx}]"))
    elif isinstance(items, list):
        for idx, sub in enumerate(items):
            if idx < len(payload) and isinstance(sub, Mapping):
                errors.extend(validate_against_schema(payload[idx], sub, path=f"{path}[{idx}]"))
    return errors


def validate_against_schema(
    payload: Any,
    schema: Mapping[str, Any],
    *,
    path: str = "$",
) -> list[str]:
    """Validate `payload` structurally against a JSON Schema subset using stdlib only."""
    errors: list[str] = []
    type_err = _check_type(payload, schema, path)
    if type_err is not None:
        errors.append(type_err)
        return errors

    enum_vals = schema.get("enum")
    if isinstance(enum_vals, list) and not any(_json_equal(payload, opt) for opt in enum_vals):
        errors.append(f"{path}: value {payload!r} is not in enum {enum_vals!r}")

    if "const" in schema and not _json_equal(payload, schema["const"]):
        errors.append(f"{path}: value {payload!r} does not match const {schema['const']!r}")

    if isinstance(payload, Mapping):
        errors.extend(_validate_object(payload, schema, path))
    elif isinstance(payload, list):
        errors.extend(_validate_array(payload, schema, path))

    return errors
