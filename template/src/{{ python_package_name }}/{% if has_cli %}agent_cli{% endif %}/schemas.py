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
        schemas_dir / f"{under_slug}.json",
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


def _validate_type_field(raw_type: Any, source: str, *, required: bool) -> list[str]:
    if raw_type is None:
        return [f"{source}: missing 'type' field"] if required else []
    if isinstance(raw_type, str):
        return (
            [] if raw_type in _VALID_JSON_TYPES else [f"{source}: unsupported 'type' {raw_type!r}"]
        )
    if isinstance(raw_type, list) and raw_type:
        bad = [t for t in raw_type if not isinstance(t, str) or t not in _VALID_JSON_TYPES]
        return [f"{source}: unsupported 'type' entries {bad!r}"] if bad else []
    return [f"{source}: invalid 'type' declaration {raw_type!r}"]


def _validate_items_schema(items: Any, source: str) -> list[str]:
    if items is None or isinstance(items, bool):
        return []
    if isinstance(items, Mapping):
        item_src = f"{source}.items"
        return [
            *_validate_type_field(items.get("type"), item_src, required=False),
            *_validate_subschemas(items, item_src),
        ]
    if isinstance(items, list):
        errors: list[str] = []
        for idx, sub in enumerate(items):
            idx_src = f"{source}.items[{idx}]"
            if isinstance(sub, bool):
                continue
            if not isinstance(sub, Mapping):
                errors.append(f"{idx_src}: item schema must be a boolean or object")
            else:
                errors.extend(_validate_type_field(sub.get("type"), idx_src, required=False))
                errors.extend(_validate_subschemas(sub, idx_src))
        return errors
    return [f"{source}: 'items' must be a boolean, object, or array"]


def _validate_prefix_items(prefix_items: Any, source: str) -> list[str]:
    if prefix_items is None:
        return []
    if not isinstance(prefix_items, list):
        return [f"{source}: 'prefixItems' must be an array"]
    return _validate_items_schema(prefix_items, source)


def _validate_subschemas(schema: Mapping[str, Any], source: str) -> list[str]:
    errors: list[str] = []
    props = schema.get("properties")
    if props is not None:
        if not isinstance(props, Mapping):
            errors.append(f"{source}: 'properties' must be an object")
        else:
            for key, sub in props.items():
                child_src = f"{source}.properties.{key}"
                if not isinstance(sub, Mapping):
                    errors.append(f"{child_src}: property schema must be an object")
                else:
                    errors.extend(_validate_type_field(sub.get("type"), child_src, required=False))
                    errors.extend(_validate_subschemas(sub, child_src))

    req = schema.get("required")
    if req is not None and (not isinstance(req, list) or not all(isinstance(k, str) for k in req)):
        errors.append(f"{source}: 'required' must be an array of strings")

    enum_vals = schema.get("enum")
    if enum_vals is not None and (not isinstance(enum_vals, list) or not enum_vals):
        errors.append(f"{source}: 'enum' must be a non-empty array")

    addl = schema.get("additionalProperties")
    if addl is not None and not isinstance(addl, bool | Mapping):
        errors.append(f"{source}: 'additionalProperties' must be a boolean or object")
    elif isinstance(addl, Mapping):
        addl_src = f"{source}.additionalProperties"
        errors.extend(_validate_type_field(addl.get("type"), addl_src, required=False))
        errors.extend(_validate_subschemas(addl, addl_src))

    errors.extend(_validate_items_schema(schema.get("items"), source))
    errors.extend(_validate_prefix_items(schema.get("prefixItems"), source))
    return errors


def validate_schema_document(
    schema: Mapping[str, Any],
    *,
    source: str = "<schema>",
) -> list[str]:
    """Verify a parsed JSON schema file declares `$schema` and valid `type` declarations."""
    errors: list[str] = []
    schema_uri = schema.get("$schema")
    if not isinstance(schema_uri, str) or not schema_uri.strip():
        errors.append(f"{source}: missing non-empty '$schema' field")
    errors.extend(_validate_type_field(schema.get("type"), source, required=True))
    errors.extend(_validate_subschemas(schema, source))
    return errors


def validate_schemas_dir(schemas_dir: Path = Path("schemas/cli")) -> list[str]:
    """Validate every `*.json` / `*.schema.json` under `schemas_dir`."""
    if not schemas_dir.is_dir():
        return []
    errors: list[str] = []
    for path in sorted(schemas_dir.rglob("*.json")):
        if not path.is_file():
            continue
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
    return False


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
    if isinstance(raw_type, str):
        allowed = [raw_type]
    elif (
        isinstance(raw_type, Sequence)
        and not isinstance(raw_type, str | bytes)
        and len(raw_type) > 0
        and all(isinstance(t, str) for t in raw_type)
    ):
        allowed = [str(t) for t in raw_type]
    else:
        return f"{path}: invalid schema 'type' declaration {raw_type!r}"
    if any(t not in _VALID_JSON_TYPES for t in allowed):
        return f"{path}: unsupported schema 'type' {' | '.join(allowed)}"
    if any(_matches_type(payload, t) for t in allowed):
        return None
    label = " | ".join(allowed)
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


def _validate_tuple_items(payload: list[Any], schemas: list[Any], path: str) -> list[str]:
    errors: list[str] = []
    for idx, sub in enumerate(schemas):
        if idx >= len(payload):
            continue
        if sub is False:
            errors.append(f"{path}[{idx}]: disallowed by false schema")
        elif isinstance(sub, Mapping):
            errors.extend(validate_against_schema(payload[idx], sub, path=f"{path}[{idx}]"))
    return errors


def _validate_array(payload: list[Any], schema: Mapping[str, Any], path: str) -> list[str]:
    errors: list[str] = []
    prefix_items = schema.get("prefixItems")
    start_idx = 0
    if isinstance(prefix_items, list):
        errors.extend(_validate_tuple_items(payload, prefix_items, path))
        start_idx = len(prefix_items)
    items = schema.get("items")
    if items is False and len(payload) > start_idx:
        errors.append(f"{path}: unexpected array item at index {start_idx}")
    elif isinstance(items, Mapping):
        for idx in range(start_idx, len(payload)):
            errors.extend(validate_against_schema(payload[idx], items, path=f"{path}[{idx}]"))
    elif isinstance(items, list) and not isinstance(prefix_items, list):
        errors.extend(_validate_tuple_items(payload, items, path))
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
