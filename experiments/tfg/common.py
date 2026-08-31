"""Canonical protocol execution, metric extraction, and statistics."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping
from copy import deepcopy
from threading import Event
from typing import Any

from qiskit_qkd import (
    BB84Protocol,
    E91Protocol,
    Scenario,
    SimulationResult,
    extract_authoritative_metrics,
    observed_metric_rows_from_results,
    t_interval,
    wilson_interval,
)
from qiskit_qkd.backends import backend_from_scenario

CancellationCheck = Callable[[], None]


class ExperimentCancelled(RuntimeError):
    """Raised when an experiment cooperatively stops before publication."""


class CancellationToken:
    """Thread-safe cooperative cancellation token for protocol and sweep loops."""

    def __init__(self) -> None:
        self._event = Event()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> None:
        self._event.set()

    def check(self) -> None:
        if self.cancelled:
            raise ExperimentCancelled("TFG experiment cancelled cleanly")


def modify_scenario_parameter(
    scenario: Scenario,
    parameter: str,
    value: Any,
) -> Scenario:
    """Return a validated Scenario after changing exactly one dotted leaf."""

    if not isinstance(scenario, Scenario):
        raise TypeError("scenario must be a Scenario")
    if not isinstance(parameter, str) or not parameter.strip():
        raise ValueError("parameter must be a non-empty dotted Scenario path")
    parts = parameter.split(".")
    if any(not part or not part.isidentifier() for part in parts):
        raise ValueError(
            f"invalid scenario parameter path {parameter!r}; use dotted field names"
        )
    payload = deepcopy(scenario.to_dict())
    target: Any = payload
    for part in parts[:-1]:
        if not isinstance(target, dict) or part not in target:
            raise ValueError(f"unknown scenario parameter {parameter!r}")
        target = target[part]
    leaf = parts[-1]
    if not isinstance(target, dict) or leaf not in target:
        raise ValueError(f"unknown scenario parameter {parameter!r}")
    target[leaf] = value
    try:
        return Scenario.from_dict(payload)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"invalid value {value!r} for scenario parameter {parameter!r}: {exc}"
        ) from exc


def run_scenario(
    scenario: Scenario,
    *,
    cancellation_check: CancellationCheck | None = None,
) -> SimulationResult:
    """Run BB84 or E91 through its canonical scenario-derived backend."""

    if not isinstance(scenario, Scenario):
        raise TypeError("scenario must be a Scenario")
    if cancellation_check is not None:
        cancellation_check()
    backend = backend_from_scenario(scenario)
    if scenario.protocol.name == "bb84":
        return BB84Protocol().run(
            scenario,
            backend=backend,
            cancellation_check=cancellation_check,
        )
    if scenario.protocol.name == "e91":
        return E91Protocol().run(
            scenario,
            backend=backend,
            cancellation_check=cancellation_check,
        )
    raise ValueError(
        f"unsupported protocol {scenario.protocol.name!r}; expected 'bb84' or 'e91'"
    )


def _qber_numerator(
    result: SimulationResult,
    authoritative: Mapping[str, Any],
) -> int | None:
    if authoritative.get("qber_defined") is not True:
        return None
    denominator = authoritative.get("sample_size")
    qber = authoritative.get("qber_value")
    if not isinstance(denominator, int) or denominator <= 0:
        raise ValueError("defined authoritative QBER requires a positive sample_size")
    if authoritative.get("qber_method") == "full_sifted_key_diagnostic":
        return result.metrics.errors
    if not isinstance(qber, int | float) or isinstance(qber, bool):
        raise ValueError("defined authoritative QBER requires a numeric value")
    numerator = round(float(qber) * denominator)
    if not math.isclose(
        numerator / denominator,
        float(qber),
        rel_tol=1e-12,
        abs_tol=1e-12,
    ):
        raise ValueError("authoritative QBER cannot be reconstructed from its counts")
    return numerator


def extract_run_row(
    *,
    experiment_id: str,
    case_label: str,
    repetition: int,
    requested_scenario: Scenario,
    result: SimulationResult,
    parameter_name: str | None = None,
    parameter_value: Any = None,
    diagnostic_view: bool = False,
) -> dict[str, Any]:
    """Build one archival row with observable and authoritative semantics."""

    if not experiment_id or not case_label:
        raise ValueError("experiment_id and case_label must be non-empty")
    authoritative = extract_authoritative_metrics(result)
    observed = observed_metric_rows_from_results({case_label: result})[0]
    observed_result = result.to_observed_dict()
    runtime_keys = (
        "python_version",
        "package_version",
        "qiskit_version",
        "qiskit_aer_version",
        "backend",
        "implementation_hash",
    )
    versions = {
        key: result.provenance.get(key)
        for key in runtime_keys
        if key in result.provenance
    }
    qber_denominator = authoritative.get("sample_size", 0)
    row: dict[str, Any] = {
        "experiment_id": experiment_id,
        "case_label": case_label,
        "result_id": f"{experiment_id}-{case_label}-r{repetition:04d}-s{result.scenario.seed}",
        "protocol": result.scenario.protocol.name,
        "seed": result.scenario.seed,
        "repetition": repetition,
        "parameter_name": parameter_name,
        "parameter_value": parameter_value,
        "scenario": result.scenario.to_dict(),
        "requested_scenario": requested_scenario.to_dict(),
        "requested_scenario_digest": requested_scenario.digest(),
        "effective_scenario_digest": result.scenario.digest(),
        "effective_model": observed_result["provenance"].get("effective_model"),
        "commit": result.provenance.get("commit", "unknown"),
        "dirty": result.provenance.get("dirty"),
        "versions": versions,
        "authoritative_metrics": authoritative,
        "observable_metrics": observed,
        "qber_defined": authoritative.get("qber_defined"),
        "qber_value": authoritative.get("qber_value"),
        "qber_evidence_origin": authoritative.get("qber_evidence_origin"),
        "qber_evidence_method": authoritative.get("qber_evidence_method"),
        "qber_error_count": _qber_numerator(result, authoritative),
        "qber_bit_count": qber_denominator,
        "qber_count_source": (
            "aggregate_metrics"
            if authoritative.get("qber_method")
            == "full_sifted_key_diagnostic"
            else "reconstructed_from_authoritative_ratio"
            if authoritative.get("qber_defined") is True
            else "unavailable"
        ),
        "threshold_decision": authoritative.get("threshold_decision"),
        "threshold_decision_origin": authoritative.get(
            "threshold_decision_origin"
        ),
        "rate_estimate_bps": authoritative.get("rate_estimate_bps"),
        "rate_status": authoritative.get("rate_status"),
        "rate_applicable": authoritative.get("rate_applicable"),
        "verification_status": authoritative.get("verification_status"),
        "pulses": result.metrics.pulses,
        "emitted": result.metrics.emitted,
        "transmitted": result.metrics.transmitted,
        "detected": result.metrics.detected,
        "sifted": result.metrics.sifted,
        "errors": result.metrics.errors,
        "chsh_s": result.metrics.chsh_s,
        "legacy_qber": result.metrics.qber,
        "legacy_abort": result.metrics.abort,
        "legacy_secret_key_rate_bps": result.metrics.secret_key_rate_bps,
        "proportion_counts": {
            "qber": {
                "numerator": _qber_numerator(result, authoritative),
                "denominator": qber_denominator,
            },
            "emission_fraction": {
                "numerator": result.metrics.emitted,
                "denominator": result.metrics.pulses,
            },
            "transmission_fraction": {
                "numerator": result.metrics.transmitted,
                "denominator": result.metrics.emitted,
            },
            "detection_fraction": {
                "numerator": result.metrics.detected,
                "denominator": result.metrics.pulses,
            },
            "sifted_fraction": {
                "numerator": result.metrics.sifted,
                "denominator": result.metrics.detected,
            },
            "aggregate_error_fraction": {
                "numerator": result.metrics.errors,
                "denominator": result.metrics.sifted,
            },
            "timing_discard_fraction": {
                "numerator": result.metrics.timing_discards,
                "denominator": result.metrics.transmitted,
            },
            "privacy_efficiency": {
                "numerator": result.classical.get("final_key_length"),
                "denominator": result.classical.get("corrected_key_length"),
            },
        },
        "bell_counts": result.bell.get("setting_rows", result.bell),
    }
    if diagnostic_view:
        row["internal_diagnostics"] = result.to_internal_diagnostics_dict()
    return row


def _finite_numbers(rows: list[Mapping[str, Any]], key: str) -> list[float]:
    values: list[float] = []
    for row in rows:
        value = row.get(key)
        if isinstance(value, bool) or not isinstance(value, int | float):
            continue
        numeric = float(value)
        if math.isfinite(numeric):
            values.append(numeric)
    return values


def aggregate_run_rows(
    rows: Iterable[Mapping[str, Any]],
    *,
    confidence_level: float,
) -> list[dict[str, Any]]:
    """Aggregate repeats by paired case using count-backed confidence intervals."""

    groups: dict[str, list[Mapping[str, Any]]] = {}
    group_keys = ("case_label", "protocol", "parameter_name", "parameter_value")
    for row in rows:
        label = row.get("case_label")
        if not isinstance(label, str) or not label:
            raise ValueError("every run row requires a non-empty case_label")
        groups.setdefault(label, []).append(row)

    summaries: list[dict[str, Any]] = []
    for group in groups.values():
        summary = {name: group[0].get(name) for name in group_keys}
        summary["samples"] = len(group)
        summary["seeds"] = [row.get("seed") for row in group]
        for metric in ("qber_value", "rate_estimate_bps", "chsh_s"):
            values = _finite_numbers(group, metric)
            summary[f"{metric}_finite_count"] = len(values)
            summary[f"{metric}_mean"] = (
                math.fsum(values) / len(values) if values else None
            )
            summary[f"{metric}_mean_ci"] = t_interval(
                values,
                level=confidence_level,
            ).to_dict()
        for prefix, numerator_key, denominator_key in (
            ("qber", "qber_error_count", "qber_bit_count"),
            ("gain", "detected", "pulses"),
        ):
            numerators = [row.get(numerator_key) for row in group]
            denominators = [row.get(denominator_key) for row in group]
            counts: list[tuple[int, int]] = []
            for numerator_value, denominator_value in zip(
                numerators,
                denominators,
                strict=True,
            ):
                if (
                    numerator_value is None
                    and prefix == "qber"
                    and denominator_value == 0
                ):
                    counts.append((0, 0))
                elif all(
                    isinstance(value, int)
                    and not isinstance(value, bool)
                    and value >= 0
                    for value in (numerator_value, denominator_value)
                ):
                    counts.append((int(numerator_value), int(denominator_value)))
                else:
                    counts = []
                    break
            if not counts:
                numerator = None
                denominator = None
                interval = None
            else:
                numerator = sum(value[0] for value in counts)
                denominator = sum(value[1] for value in counts)
                interval = wilson_interval(
                    numerator,
                    denominator,
                    level=confidence_level,
                ).to_dict()
            summary[f"{prefix}_numerator"] = numerator
            summary[f"{prefix}_denominator"] = denominator
            summary[f"{prefix}_pooled"] = (
                numerator / denominator
                if numerator is not None and denominator
                else None
            )
            summary[f"{prefix}_ci"] = interval
        summaries.append(summary)
    return sorted(summaries, key=lambda row: str(row["case_label"]))


__all__ = [
    "CancellationCheck",
    "CancellationToken",
    "ExperimentCancelled",
    "aggregate_run_rows",
    "extract_run_row",
    "modify_scenario_parameter",
    "run_scenario",
]
