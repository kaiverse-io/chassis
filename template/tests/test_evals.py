"""Behaviour contract for the shared eval metrics and the dev ablation gate."""

from __future__ import annotations

import importlib.util
import json
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


metrics = _load("evals_metrics", "evals/metrics.py")
ablate = _load("ablate_skill", "evals/dev/ablate_skill.py")


def test_pass_at_k_and_pass_hat_k_diverge_on_flaky_case() -> None:
    # 2 of 3 trials pass: some success is likely, all-succeed is not.
    assert metrics.pass_at_k(3, 2, 2) == 1.0
    assert metrics.pass_hat_k(3, 2, 2) == pytest.approx(1 / 3)
    assert metrics.pass_hat_k(3, 3, 3) == 1.0
    assert metrics.pass_hat_k(3, 0, 1) == 0.0


def test_k_larger_than_trials_is_rejected() -> None:
    with pytest.raises(ValueError):
        metrics.pass_hat_k(2, 2, 3)


def test_per_passing_counts_failed_trials_and_handles_zero() -> None:
    assert metrics.per_passing(300, 3) == 100
    assert metrics.per_passing(300, 0) is None


def _write(tmp_path: pathlib.Path, with_trials: list[bool], tokens: list[int]) -> pathlib.Path:
    fixture = {
        "skill": "demo",
        "k": 2,
        "budget": {"max_tokens_per_pass": 1000},
        "cases": [
            {
                "id": "c1",
                "baseline": {"trials": [True, False, True], "tokens": [100, 100, 100]},
                "with_skill": {"trials": with_trials, "tokens": tokens},
            }
        ],
    }
    (tmp_path / "demo.json").write_text(json.dumps(fixture))
    return tmp_path


def test_gate_passes_on_lift(tmp_path: pathlib.Path) -> None:
    d = _write(tmp_path, [True, True, True], [100, 100, 100])
    assert ablate.main(["--gate", "--dir", str(d)]) == 0


def test_gate_fails_on_regression(tmp_path: pathlib.Path) -> None:
    d = _write(tmp_path, [True, False, False], [100, 100, 100])
    assert ablate.main(["--gate", "--dir", str(d)]) == 1
    assert ablate.main(["--dir", str(d)]) == 0  # report-only never fails


def test_gate_fails_over_budget(tmp_path: pathlib.Path) -> None:
    d = _write(tmp_path, [True, True, True], [5000, 5000, 5000])
    assert ablate.main(["--gate", "--dir", str(d)]) == 1


def test_example_fixtures_are_a_noop(tmp_path: pathlib.Path) -> None:
    (tmp_path / "x.example.json").write_text("{}")
    assert ablate.main(["--gate", "--dir", str(tmp_path)]) == 0
