# CHASSIS-OWNED (has_cli): stamped by chassis — extend via product slots, do not edit here.
"""Self-diagnostics for stamped agent-CLI packages, manifests, and exported plugins."""

from __future__ import annotations

import argparse
import importlib.metadata
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from .manifest import validate_manifest
from .plugin import verify_plugin_manifest


@dataclass(frozen=True)
class CheckResult:
    """Outcome of a single diagnostic check executed by run_doctor()."""

    name: str
    ok: bool
    detail: str


def _resolve_version(package_name: str, fallback: str = "0.0.0") -> str:
    try:
        return importlib.metadata.version(package_name)
    except importlib.metadata.PackageNotFoundError:
        return fallback


def run_doctor(
    *,
    package_name: str,
    parser: argparse.ArgumentParser,
    exported_plugin_dirs: Sequence[Path] = (),
    extra_checks: Sequence[Callable[[], CheckResult]] = (),
    expected_version: str | None = None,
) -> tuple[bool, list[CheckResult]]:
    """Run baseline package, manifest, plugin-drift, and product diagnostic checks."""
    results: list[CheckResult] = []
    version = expected_version if expected_version is not None else _resolve_version(package_name)
    results.append(CheckResult(name="package_version", ok=True, detail=f"{package_name} {version}"))

    manifest_errors = validate_manifest(parser)
    results.append(
        CheckResult(
            name="cli_manifest",
            ok=not manifest_errors,
            detail="ok" if not manifest_errors else "; ".join(manifest_errors),
        )
    )

    for plugin_dir in exported_plugin_dirs:
        if not plugin_dir.exists():
            results.append(
                CheckResult(
                    name=f"plugin_manifest:{plugin_dir.name}",
                    ok=False,
                    detail=f"missing directory: {plugin_dir}",
                )
            )
            continue
        drift = verify_plugin_manifest(plugin_dir, expected_version=version)
        results.append(
            CheckResult(
                name=f"plugin_manifest:{plugin_dir.name}",
                ok=not drift,
                detail="ok" if not drift else "; ".join(drift),
            )
        )

    for check in extra_checks:
        try:
            results.append(check())
        except Exception as exc:  # noqa: BLE001 -- doctor aggregates custom check failures
            check_name = getattr(check, "__name__", "extra_check")
            results.append(CheckResult(name=check_name, ok=False, detail=str(exc)))

    return all(item.ok for item in results), results
