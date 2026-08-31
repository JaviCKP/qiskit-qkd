"""Scientific internal verification campaign for the frozen TFG simulator.

This module only consumes public simulator APIs.  It does not patch, mock, or
replace simulator formulas.  Each comparison point uses the same ordered set
of twenty seeds and publishes count-backed confidence intervals.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import shutil
import tempfile
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from statistics import NormalDist
from typing import Any

from qiskit_qkd import (
    ChannelConfig,
    DecoyIntensity,
    DetectorConfig,
    EveConfig,
    PostProcessingConfig,
    SourceConfig,
    TimingConfig,
    t_interval,
    wilson_interval,
)
from qiskit_qkd.channels import FiberChannel
from qiskit_qkd.detectors import ThresholdDetector
from qiskit_qkd.reproducibility import make_rng
from qiskit_qkd.sources import WeakCoherentDecoySource
from qiskit_qkd.timing import assign_timing

from .common import run_scenario
from .configuration import DEFAULT_SEEDS, base_bb84_scenario, base_e91_scenario

CONFIDENCE_LEVEL = 0.95
CLASSIFICATIONS = (
    "superada",
    "superada con limitaciones",
    "no concluyente",
    "discrepancia detectada",
)
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ARTIFACT_DIR = REPO_ROOT / "artifacts" / "internal_verification"


@dataclass(slots=True)
class Check:
    experiment: str
    check: str
    case: str
    estimate_kind: str
    prediction: float | None
    mean: float | None
    ci_lower: float | None
    ci_upper: float | None
    uncertainty: float | None
    difference: float | None
    numerator: int | None
    denominator: int | None
    repetitions: int
    sample_size: int
    classification: str
    criterion: str
    notes: str = ""

    def __post_init__(self) -> None:
        if self.classification not in CLASSIFICATIONS:
            raise ValueError(f"unknown classification {self.classification!r}")


@dataclass(slots=True)
class ExperimentResult:
    experiment_id: str
    title: str
    checks: list[Check]
    raw_rows: list[dict[str, Any]]
    diagnostics: list[dict[str, Any]]
    limitations: list[str]
    stopped_early: bool = False

    @property
    def classification(self) -> str:
        ranks = {
            "superada": 0,
            "superada con limitaciones": 1,
            "no concluyente": 2,
            "discrepancia detectada": 3,
        }
        if not self.checks:
            return "no concluyente"
        return max(
            (check.classification for check in self.checks),
            key=ranks.__getitem__,
        )


def _mean(values: Iterable[float]) -> float:
    materialized = list(values)
    if not materialized:
        raise ValueError("mean requires at least one value")
    return math.fsum(materialized) / len(materialized)


def _contains(lower: float | None, upper: float | None, value: float) -> bool:
    if lower is None or upper is None:
        return False
    tolerance = 16.0 * math.ulp(max(1.0, abs(lower), abs(upper), abs(value)))
    return lower - tolerance <= value <= upper + tolerance


def _proportion_check(
    *,
    experiment: str,
    check: str,
    case: str,
    prediction: float,
    numerator: int,
    denominator: int,
    repetitions: int,
    family_tests: int,
    notes: str = "",
) -> Check:
    nominal = wilson_interval(numerator, denominator, level=CONFIDENCE_LEVEL)
    simultaneous_level = 1.0 - (1.0 - CONFIDENCE_LEVEL) / max(1, family_tests)
    simultaneous = wilson_interval(
        numerator,
        denominator,
        level=simultaneous_level,
    )
    observed = numerator / denominator if denominator else None
    if observed is None:
        classification = "no concluyente"
        criterion = "denominador nulo; la proporción no está definida"
    elif _contains(nominal.lower, nominal.upper, prediction):
        classification = "superada"
        criterion = "predicción dentro del intervalo Wilson individual del 95 %"
    elif _contains(simultaneous.lower, simultaneous.upper, prediction):
        classification = "superada con limitaciones"
        criterion = (
            "fuera del Wilson individual del 95 %, pero dentro de la banda "
            f"simultánea Bonferroni ({simultaneous_level:.6f})"
        )
    else:
        classification = "discrepancia detectada"
        criterion = (
            "predicción fuera de la banda Wilson simultánea Bonferroni "
            f"({simultaneous_level:.6f})"
        )
    uncertainty = (
        (nominal.upper - nominal.lower) / 2.0
        if nominal.lower is not None and nominal.upper is not None
        else None
    )
    return Check(
        experiment=experiment,
        check=check,
        case=case,
        estimate_kind="proporción agrupada (Wilson)",
        prediction=prediction,
        mean=observed,
        ci_lower=nominal.lower,
        ci_upper=nominal.upper,
        uncertainty=uncertainty,
        difference=None if observed is None else observed - prediction,
        numerator=numerator,
        denominator=denominator,
        repetitions=repetitions,
        sample_size=denominator,
        classification=classification,
        criterion=criterion,
        notes=notes,
    )


def _mean_check(
    *,
    experiment: str,
    check: str,
    case: str,
    prediction: float,
    values: Sequence[float],
    family_tests: int,
    notes: str = "",
) -> Check:
    nominal = t_interval(values, level=CONFIDENCE_LEVEL)
    simultaneous_level = 1.0 - (1.0 - CONFIDENCE_LEVEL) / max(1, family_tests)
    simultaneous = t_interval(values, level=simultaneous_level)
    observed = _mean(values) if values else None
    if observed is None or nominal.lower is None:
        classification = "no concluyente"
        criterion = "menos de dos repeticiones finitas para una media"
    elif _contains(nominal.lower, nominal.upper, prediction):
        classification = "superada"
        criterion = "predicción dentro del intervalo de Student individual del 95 %"
    elif _contains(simultaneous.lower, simultaneous.upper, prediction):
        classification = "superada con limitaciones"
        criterion = (
            "fuera del Student individual del 95 %, pero dentro de la banda "
            f"simultánea Bonferroni ({simultaneous_level:.6f})"
        )
    else:
        classification = "discrepancia detectada"
        criterion = (
            "predicción fuera de la banda de Student simultánea Bonferroni "
            f"({simultaneous_level:.6f})"
        )
    uncertainty = (
        (nominal.upper - nominal.lower) / 2.0
        if nominal.lower is not None and nominal.upper is not None
        else None
    )
    return Check(
        experiment=experiment,
        check=check,
        case=case,
        estimate_kind="media de repeticiones (Student)",
        prediction=prediction,
        mean=observed,
        ci_lower=nominal.lower,
        ci_upper=nominal.upper,
        uncertainty=uncertainty,
        difference=None if observed is None else observed - prediction,
        numerator=None,
        denominator=None,
        repetitions=len(values),
        sample_size=len(values),
        classification=classification,
        criterion=criterion,
        notes=notes,
    )


def _assertion_check(
    *,
    experiment: str,
    check: str,
    case: str,
    passed: bool | None,
    observed: float | None,
    prediction: float | None,
    repetitions: int,
    sample_size: int,
    criterion: str,
    notes: str = "",
    limitations: bool = False,
) -> Check:
    classification = (
        "no concluyente"
        if passed is None
        else "superada con limitaciones"
        if passed and limitations
        else "superada"
        if passed
        else "discrepancia detectada"
    )
    return Check(
        experiment=experiment,
        check=check,
        case=case,
        estimate_kind="comprobación determinista",
        prediction=prediction,
        mean=observed,
        ci_lower=None,
        ci_upper=None,
        uncertainty=None,
        difference=(
            None
            if observed is None or prediction is None
            else observed - prediction
        ),
        numerator=None,
        denominator=None,
        repetitions=repetitions,
        sample_size=sample_size,
        classification=classification,
        criterion=criterion,
        notes=notes,
    )


def _has_discrepancy(checks: Sequence[Check]) -> bool:
    return any(check.classification == "discrepancia detectada" for check in checks)


def experiment_bb84(seeds: Sequence[int]) -> ExperimentResult:
    experiment_id = "exp01_bb84_ideal"
    raw: list[dict[str, Any]] = []
    checks: list[Check] = []
    widths: list[float] = []
    for pulses in (256, 1_024, 4_096):
        total_sifted = total_detected = total_errors = 0
        defined = 0
        for repetition, seed in enumerate(seeds):
            scenario = replace(base_bb84_scenario(), pulses=pulses, seed=seed)
            result = run_scenario(scenario)
            total_sifted += result.metrics.sifted
            total_detected += result.metrics.detected
            total_errors += result.metrics.errors
            defined += int(result.assessment.qber_defined)
            raw.append(
                {
                    "experiment": experiment_id,
                    "case": f"pulses={pulses}",
                    "repetition": repetition,
                    "seed": seed,
                    "pulses": pulses,
                    "detected": result.metrics.detected,
                    "sifted": result.metrics.sifted,
                    "errors": result.metrics.errors,
                    "qber_defined": result.assessment.qber_defined,
                    "qber": result.assessment.qber_value,
                }
            )
        qber_check = _proportion_check(
            experiment=experiment_id,
            check="QBER cribada",
            case=f"N={pulses}",
            prediction=0.0,
            numerator=total_errors,
            denominator=total_sifted,
            repetitions=len(seeds),
            family_tests=7,
            notes="QBER definida por errores/bits cribados; cero no se infiere de ausencia de datos.",
        )
        basis_check = _proportion_check(
            experiment=experiment_id,
            check="coincidencia de bases",
            case=f"N={pulses}",
            prediction=0.5,
            numerator=total_sifted,
            denominator=total_detected,
            repetitions=len(seeds),
            family_tests=7,
        )
        checks.extend((qber_check, basis_check))
        checks.append(
            _assertion_check(
                experiment=experiment_id,
                check="QBER definida",
                case=f"N={pulses}",
                passed=defined == len(seeds) and total_sifted > 0,
                observed=defined / len(seeds),
                prediction=1.0,
                repetitions=len(seeds),
                sample_size=total_sifted,
                criterion="todas las repeticiones tienen al menos un bit cribado",
            )
        )
        widths.append((basis_check.ci_upper or 0.0) - (basis_check.ci_lower or 0.0))
        if _has_discrepancy(checks):
            break
    if not _has_discrepancy(checks):
        converges = len(widths) == 3 and widths[0] > widths[1] > widths[2]
        checks.append(
            _assertion_check(
                experiment=experiment_id,
                check="convergencia de la fracción de bases",
                case="256→1024→4096 pulsos",
                passed=converges,
                observed=widths[-1] / widths[0] if len(widths) == 3 else None,
                prediction=0.25,
                repetitions=len(seeds),
                sample_size=sum(row["detected"] for row in raw),
                criterion="la anchura Wilson decrece estrictamente; razón final/inicial ≈ 1/2²",
            )
        )
    return ExperimentResult(
        experiment_id,
        "BB84 ideal",
        checks,
        raw,
        [],
        ["La convergencia se evalúa por contracción del intervalo, no por percentiles."],
        _has_discrepancy(checks),
    )


def experiment_source(seeds: Sequence[int]) -> ExperimentResult:
    experiment_id = "exp02_fuente_coherente_debil"
    samples = 20_000
    raw: list[dict[str, Any]] = []
    checks: list[Check] = []
    for mu in (0.1, 0.5, 1.0):
        totals = [0, 0, 0]
        source = WeakCoherentDecoySource(
            intensities=(DecoyIntensity("signal", mu, 1.0),)
        )
        for repetition, seed in enumerate(seeds):
            counts = [0, 0, 0]
            rng = make_rng(seed)
            for index in range(samples):
                photons = source.emit(rng=rng, time_s=float(index)).photon_number
                counts[0 if photons == 0 else 1 if photons == 1 else 2] += 1
            totals = [left + right for left, right in zip(totals, counts, strict=True)]
            raw.append(
                {
                    "experiment": experiment_id,
                    "case": f"mu={mu}",
                    "repetition": repetition,
                    "seed": seed,
                    "samples": samples,
                    "n0": counts[0],
                    "n1": counts[1],
                    "n_ge_2": counts[2],
                }
            )
        probabilities = (
            math.exp(-mu),
            mu * math.exp(-mu),
            1.0 - math.exp(-mu) * (1.0 + mu),
        )
        for label, count, prediction in zip(
            ("n=0", "n=1", "n>=2"), totals, probabilities, strict=True
        ):
            checks.append(
                _proportion_check(
                    experiment=experiment_id,
                    check="frecuencia de fotones",
                    case=f"mu={mu}; {label}",
                    prediction=prediction,
                    numerator=count,
                    denominator=samples * len(seeds),
                    repetitions=len(seeds),
                    family_tests=9,
                    notes="Predicción Poisson exacta para fuente coherente débil aleatorizada en fase.",
                )
            )
        if _has_discrepancy(checks):
            break
    return ExperimentResult(
        experiment_id,
        "Fuente coherente débil",
        checks,
        raw,
        [],
        [],
        _has_discrepancy(checks),
    )


def experiment_fiber_detector(seeds: Sequence[int]) -> ExperimentResult:
    experiment_id = "exp03_fibra_detector"
    raw: list[dict[str, Any]] = []
    checks: list[Check] = []
    samples = 20_000
    for loss_db in (0.0, 3.0, 10.0, 20.0):
        channel = FiberChannel(distance_km=0.0, fixed_loss_db=loss_db)
        successes = 0
        for repetition, seed in enumerate(seeds):
            rng = make_rng(seed)
            count = sum(channel.transmit(rng) for _ in range(samples))
            successes += count
            raw.append(
                {
                    "experiment": experiment_id,
                    "model": "fiber",
                    "case": f"loss_db={loss_db}",
                    "repetition": repetition,
                    "seed": seed,
                    "successes": count,
                    "trials": samples,
                }
            )
        checks.append(
            _proportion_check(
                experiment=experiment_id,
                check="transmitancia",
                case=f"L={loss_db:g} dB",
                prediction=10.0 ** (-loss_db / 10.0),
                numerator=successes,
                denominator=samples * len(seeds),
                repetitions=len(seeds),
                family_tests=10,
                notes="η=10^(-L_dB/10).",
            )
        )
        if _has_discrepancy(checks):
            return ExperimentResult(
                experiment_id, "Fibra y detector", checks, raw, [], [], True
            )

    efficiency = 0.3
    for photons in (1, 2, 5):
        successes = 0
        for repetition, seed in enumerate(seeds):
            detector = ThresholdDetector(efficiency=efficiency)
            rng = make_rng(seed)
            count = sum(
                detector.detect(
                    signal_present=True,
                    signal_photon_number=photons,
                    measured_bit=0,
                    rng=rng,
                ).detected
                for _ in range(samples)
            )
            successes += count
            raw.append(
                {
                    "experiment": experiment_id,
                    "model": "detector",
                    "case": f"K={photons}",
                    "repetition": repetition,
                    "seed": seed,
                    "successes": count,
                    "trials": samples,
                }
            )
        checks.append(
            _proportion_check(
                experiment=experiment_id,
                check="detección K fotones",
                case=f"ηd={efficiency}; K={photons}",
                prediction=1.0 - (1.0 - efficiency) ** photons,
                numerator=successes,
                denominator=samples * len(seeds),
                repetitions=len(seeds),
                family_tests=10,
                notes="P(click|K)=1-(1-η_detector)^K.",
            )
        )
        if _has_discrepancy(checks):
            return ExperimentResult(
                experiment_id, "Fibra y detector", checks, raw, [], [], True
            )

    dark_samples = 50_000
    for rate_hz, gate_s in ((1e6, 1e-9), (1e6, 10e-9), (1e7, 1e-9)):
        successes = 0
        for repetition, seed in enumerate(seeds):
            detector = ThresholdDetector(
                efficiency=0.0,
                dark_count_rate_hz=rate_hz,
                gate_width_s=gate_s,
            )
            rng = make_rng(seed)
            count = sum(
                detector.detect(
                    signal_present=False,
                    measured_bit=None,
                    rng=rng,
                ).detection_origin
                == "dark"
                for _ in range(dark_samples)
            )
            successes += count
            raw.append(
                {
                    "experiment": experiment_id,
                    "model": "dark_counts",
                    "case": f"rate={rate_hz};gate={gate_s}",
                    "repetition": repetition,
                    "seed": seed,
                    "successes": count,
                    "trials": dark_samples,
                }
            )
        checks.append(
            _proportion_check(
                experiment=experiment_id,
                check="conteo oscuro por ventana",
                case=f"r={rate_hz:g} Hz; Δt={gate_s:g} s",
                prediction=1.0 - math.exp(-rate_hz * gate_s),
                numerator=successes,
                denominator=dark_samples * len(seeds),
                repetitions=len(seeds),
                family_tests=10,
                notes="P_dark=1-exp(-r_dark·Δt).",
            )
        )
        if _has_discrepancy(checks):
            break
    return ExperimentResult(
        experiment_id,
        "Fibra y detector",
        checks,
        raw,
        [],
        [],
        _has_discrepancy(checks),
    )


def experiment_quantum_noise(seeds: Sequence[int]) -> ExperimentResult:
    experiment_id = "exp04_ruido_cuantico"
    pulses = 4_096
    theta_y = 0.6
    theta_z = 0.8
    cases: list[tuple[str, str, float, float]] = [
        ("despolarización", "channel.depolarizing_probability", 0.2, 0.1),
        (
            "amortiguamiento de fase",
            "channel.phase_damping_probability",
            0.36,
            (1.0 - math.sqrt(1.0 - 0.36)) / 4.0,
        ),
        ("error de lectura", "detector.readout_error_probability", 0.15, 0.15),
        ("rotación Ry", "channel.polarization_rotation_y_rad", theta_y, math.sin(theta_y / 2.0) ** 2),
        ("rotación Rz", "channel.polarization_rotation_z_rad", theta_z, 0.5 * math.sin(theta_z / 2.0) ** 2),
    ]
    raw: list[dict[str, Any]] = []
    checks: list[Check] = []
    from .common import modify_scenario_parameter

    for label, parameter, value, prediction in cases:
        errors = sifted = 0
        for repetition, seed in enumerate(seeds):
            scenario = replace(base_bb84_scenario(), pulses=pulses, seed=seed)
            scenario = modify_scenario_parameter(scenario, parameter, value)
            result = run_scenario(scenario)
            errors += result.metrics.errors
            sifted += result.metrics.sifted
            raw.append(
                {
                    "experiment": experiment_id,
                    "case": label,
                    "parameter": parameter,
                    "value": value,
                    "repetition": repetition,
                    "seed": seed,
                    "errors": result.metrics.errors,
                    "sifted": result.metrics.sifted,
                    "qber": result.assessment.qber_value,
                    "backend": result.provenance.get("backend"),
                }
            )
        formula = {
            "despolarización": "QBER=p/2",
            "amortiguamiento de fase": "QBER=[1-sqrt(1-p)]/4 al promediar Z/X",
            "error de lectura": "QBER=p_readout",
            "rotación Ry": "QBER=sin²(θ/2)",
            "rotación Rz": "QBER=sin²(θ/2)/2 al promediar Z/X",
        }[label]
        checks.append(
            _proportion_check(
                experiment=experiment_id,
                check=label,
                case=f"{parameter}={value}",
                prediction=prediction,
                numerator=errors,
                denominator=sifted,
                repetitions=len(seeds),
                family_tests=len(cases),
                notes=formula,
            )
        )
        if _has_discrepancy(checks):
            break
    return ExperimentResult(
        experiment_id,
        "Ruido cuántico",
        checks,
        raw,
        [],
        [
            "Las fórmulas son para bases Z/X equiprobables y para el orden de operaciones de la implementación congelada.",
            "La amortiguación de fase de Aer atenúa la coherencia por sqrt(1-p), no por (1-p).",
        ],
        _has_discrepancy(checks),
    )


def _normal_gate_probability(
    *, center_offset_s: float, half_width_s: float, sigma_s: float
) -> float:
    if sigma_s == 0.0:
        return float(abs(center_offset_s) <= half_width_s)
    normal = NormalDist()
    return normal.cdf((center_offset_s + half_width_s) / sigma_s) - normal.cdf(
        (center_offset_s - half_width_s) / sigma_s
    )


def experiment_timing(seeds: Sequence[int]) -> ExperimentResult:
    experiment_id = "exp05_sincronizacion"
    pulses = 10_000
    clock_rate_hz = 1_000_000.0
    cases = [
        ("jitter", 1e-9, 0.6e-9, 0.0, 0.0),
        ("ventana estrecha", 0.5e-9, 0.6e-9, 0.0, 0.0),
        ("ventana ancha", 2e-9, 0.6e-9, 0.0, 0.0),
        ("offset", 1e-9, 0.2e-9, 0.4e-9, 0.0),
        ("deriva", 1e-9, 0.2e-9, 0.0, 0.1),
    ]
    raw: list[dict[str, Any]] = []
    checks: list[Check] = []
    for label, gate_s, jitter_s, offset_s, drift_ppm in cases:
        accepted = early = late = 0
        predicted_probabilities: list[float] = []
        for slot in range(pulses):
            drift_offset_s = offset_s + slot * (1.0 / clock_rate_hz) * drift_ppm * 1e-6
            predicted_probabilities.append(
                _normal_gate_probability(
                    center_offset_s=drift_offset_s,
                    half_width_s=gate_s / 2.0,
                    sigma_s=jitter_s,
                )
            )
        prediction = _mean(predicted_probabilities)
        timing = TimingConfig(
            jitter_std_s=jitter_s,
            clock_offset_s=offset_s,
            clock_drift_ppm=drift_ppm,
            slot_assignment_policy="discard",
        )
        for repetition, seed in enumerate(seeds):
            rng = make_rng(seed)
            local = {"in_gate": 0, "early": 0, "late": 0}
            for slot in range(pulses):
                outcome = assign_timing(
                    time_slot=slot,
                    pulses=pulses,
                    clock_rate_hz=clock_rate_hz,
                    gate_width_s=gate_s,
                    timing=timing,
                    transmitted=True,
                    rng=rng,
                )
                local[outcome.timing_status] += 1
            accepted += local["in_gate"]
            early += local["early"]
            late += local["late"]
            raw.append(
                {
                    "experiment": experiment_id,
                    "case": label,
                    "repetition": repetition,
                    "seed": seed,
                    "pulses": pulses,
                    "gate_width_s": gate_s,
                    "jitter_std_s": jitter_s,
                    "clock_offset_s": offset_s,
                    "clock_drift_ppm": drift_ppm,
                    **local,
                }
            )
        checks.append(
            _proportion_check(
                experiment=experiment_id,
                check="aceptación temporal",
                case=label,
                prediction=prediction,
                numerator=accepted,
                denominator=pulses * len(seeds),
                repetitions=len(seeds),
                family_tests=len(cases),
                notes=(
                    "Integral normal dentro de cada puerta; para deriva se promedia "
                    "la predicción dependiente del slot."
                ),
            )
        )
        checks.append(
            _assertion_check(
                experiment=experiment_id,
                check="contabilidad de descartes",
                case=label,
                passed=accepted + early + late == pulses * len(seeds),
                observed=(accepted + early + late) / (pulses * len(seeds)),
                prediction=1.0,
                repetitions=len(seeds),
                sample_size=pulses * len(seeds),
                criterion="in_gate + early + late conserva todos los pulsos transmitidos",
            )
        )
        if _has_discrepancy(checks):
            break
    return ExperimentResult(
        experiment_id,
        "Sincronización",
        checks,
        raw,
        [],
        ["La política ensayada es discard; assigned_nearest queda fuera de estas predicciones."],
        _has_discrepancy(checks),
    )


def experiment_intercept_resend(seeds: Sequence[int]) -> ExperimentResult:
    experiment_id = "exp06_eve_interceptar_reenviar"
    pulses = 4_096
    raw: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
    checks: list[Check] = []
    for probability in (0.0, 0.25, 0.5, 0.75, 1.0):
        errors = sifted = 0
        for repetition, seed in enumerate(seeds):
            scenario = replace(
                base_bb84_scenario(),
                pulses=pulses,
                seed=seed,
                eavesdropper=EveConfig(
                    kind="intercept_resend",
                    intercept_probability=probability,
                ),
            )
            result = run_scenario(scenario)
            errors += result.metrics.errors
            sifted += result.metrics.sifted
            raw.append(
                {
                    "experiment": experiment_id,
                    "case": f"p={probability}",
                    "repetition": repetition,
                    "seed": seed,
                    "errors": result.metrics.errors,
                    "sifted": result.metrics.sifted,
                    "qber": result.assessment.qber_value,
                }
            )
            diagnostics.append(
                {
                    "experiment": experiment_id,
                    "case": f"p={probability}",
                    "repetition": repetition,
                    "seed": seed,
                    "eve_intercepted_fraction": result.metrics.eve_intercepted_fraction,
                    "eve_information_estimate": result.metrics.eve_information_estimate,
                }
            )
        checks.append(
            _proportion_check(
                experiment=experiment_id,
                check="QBER interceptar-reenviar",
                case=f"p={probability}",
                prediction=probability / 4.0,
                numerator=errors,
                denominator=sifted,
                repetitions=len(seeds),
                family_tests=5,
                notes="Predicción BB84 sin ruido adicional: QBER=p/4.",
            )
        )
        if _has_discrepancy(checks):
            break
    return ExperimentResult(
        experiment_id,
        "Eve interceptar-reenviar",
        checks,
        raw,
        diagnostics,
        ["La información de Eve se archiva en eve_diagnostics.csv, separada de métricas observables."],
        _has_discrepancy(checks),
    )


def _pns_pre_gain(mu: float, eta: float, block_single: float) -> float:
    total = 0.0
    mass = math.exp(-mu)
    for photons in range(0, 80):
        if photons > 0:
            mass *= mu / photons
        if photons == 1:
            detection = (1.0 - block_single) * eta
        elif photons >= 2:
            detection = 1.0 - (1.0 - eta) ** (photons - 1)
        else:
            detection = 0.0
        total += mass * detection
    return total


def experiment_decoy_pns(seeds: Sequence[int]) -> ExperimentResult:
    experiment_id = "exp07_senuelo_pns"
    pulses = 10_000
    distance_km = 15.0
    eta = 10.0 ** (-(0.2 * distance_km) / 10.0)
    intensities = (
        DecoyIntensity("signal", 0.6, 0.7),
        DecoyIntensity("decoy", 0.2, 0.2),
        DecoyIntensity("vacuum", 0.0, 0.1),
    )
    cases = [
        ("sin Eve", EveConfig(kind="none"), "none", 0.0),
        (
            "PNS pre_loss",
            EveConfig(kind="photon_number_splitting", attack_position="pre_loss"),
            "pre",
            0.0,
        ),
        (
            "PNS post_loss",
            EveConfig(kind="photon_number_splitting", attack_position="post_loss"),
            "post",
            0.0,
        ),
        (
            "PNS pre_loss + bloqueo mono 0.5",
            EveConfig(
                kind="photon_number_splitting",
                attack_position="pre_loss",
                pns_block_single_photon_probability=0.5,
            ),
            "pre",
            0.5,
        ),
    ]
    raw: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
    checks: list[Check] = []
    for case_label, eve, position, block_single in cases:
        totals = {
            name: {"pulses": 0, "detected": 0, "sifted": 0, "errors": 0}
            for name in ("signal", "decoy", "vacuum")
        }
        security_values: dict[str, list[float]] = {
            "Y1": [],
            "Q1": [],
            "e1": [],
        }
        for repetition, seed in enumerate(seeds):
            scenario = replace(
                base_bb84_scenario(),
                pulses=pulses,
                seed=seed,
                source=SourceConfig(
                    kind="weak_coherent",
                    mean_photon_number=0.6,
                    decoy_intensities=intensities,
                ),
                channel=ChannelConfig(
                    kind="fiber", distance_km=distance_km, attenuation_db_km=0.2
                ),
                detector=DetectorConfig(kind="threshold", efficiency=1.0),
                eavesdropper=eve,
                post_processing=PostProcessingConfig(
                    qber_abort_threshold=None,
                    decoy_security_estimation_enabled=True,
                ),
            )
            result = run_scenario(scenario)
            for intensity_name in totals:
                row = result.decoy[intensity_name]
                for key in totals[intensity_name]:
                    totals[intensity_name][key] += int(row[key])
                raw.append(
                    {
                        "experiment": experiment_id,
                        "case": case_label,
                        "intensity": intensity_name,
                        "repetition": repetition,
                        "seed": seed,
                        **{key: row[key] for key in ("pulses", "detected", "sifted", "errors", "gain", "qber", "zero_photon", "single_photon", "multi_photon")},
                    }
                )
            security = result.decoy.get("security", {})
            mapping = {
                "Y1": "single_photon_yield_lower_bound",
                "Q1": "single_photon_gain_lower_bound",
                "e1": "single_photon_error_rate_upper_bound",
            }
            diagnostic = {
                "experiment": experiment_id,
                "case": case_label,
                "repetition": repetition,
                "seed": seed,
                "valid": security.get("valid"),
            }
            for short, field in mapping.items():
                value = security.get(field)
                diagnostic[short] = value
                if isinstance(value, int | float) and not isinstance(value, bool):
                    security_values[short].append(float(value))
            diagnostic["eve_intercepted_fraction"] = result.metrics.eve_intercepted_fraction
            diagnostic["eve_information_estimate"] = result.metrics.eve_information_estimate
            diagnostics.append(diagnostic)

        for intensity_name, mu in (("signal", 0.6), ("decoy", 0.2), ("vacuum", 0.0)):
            if position == "none" or position == "post":
                prediction = 1.0 - math.exp(-mu * eta)
            else:
                prediction = _pns_pre_gain(mu, eta, block_single)
            counts = totals[intensity_name]
            checks.append(
                _proportion_check(
                    experiment=experiment_id,
                    check="ganancia por intensidad",
                    case=f"{case_label}; {intensity_name}",
                    prediction=prediction,
                    numerator=counts["detected"],
                    denominator=counts["pulses"],
                    repetitions=len(seeds),
                    family_tests=24,
                    notes="Ganancia analítica del modelo Poisson+fibra; detector ideal y sin oscuros.",
                )
            )
            if counts["sifted"] > 0:
                checks.append(
                    _proportion_check(
                        experiment=experiment_id,
                        check="QBER por intensidad",
                        case=f"{case_label}; {intensity_name}",
                        prediction=0.0,
                        numerator=counts["errors"],
                        denominator=counts["sifted"],
                        repetitions=len(seeds),
                        family_tests=24,
                        notes="PNS ideal no cambia la base ni el bit reenviado.",
                    )
                )
            else:
                checks.append(
                    _assertion_check(
                        experiment=experiment_id,
                        check="QBER por intensidad",
                        case=f"{case_label}; {intensity_name}",
                        passed=None,
                        observed=None,
                        prediction=0.0,
                        repetitions=len(seeds),
                        sample_size=0,
                        criterion="sin bits cribados: QBER no definida",
                        notes="Esperado para vacío sin conteos oscuros.",
                    )
                )
        valid_bounds = all(
            len(values) == len(seeds)
            and all(0.0 <= value <= 1.0 for value in values)
            for values in security_values.values()
        )
        for name, values in security_values.items():
            interval = t_interval(values, level=CONFIDENCE_LEVEL)
            observed = _mean(values) if values else None
            checks.append(
                Check(
                    experiment=experiment_id,
                    check=f"diagnóstico {name}",
                    case=case_label,
                    estimate_kind="media de repeticiones (Student)",
                    prediction=None,
                    mean=observed,
                    ci_lower=interval.lower,
                    ci_upper=interval.upper,
                    uncertainty=(
                        (interval.upper - interval.lower) / 2.0
                        if interval.lower is not None and interval.upper is not None
                        else None
                    ),
                    difference=None,
                    numerator=None,
                    denominator=None,
                    repetitions=len(values),
                    sample_size=len(values),
                    classification=(
                        "superada con limitaciones" if valid_bounds else "no concluyente"
                    ),
                    criterion="estimador asintótico válido y dentro de [0,1]",
                    notes="Y1/Q1 son cotas inferiores y e1 una cota superior; no son prueba de seguridad.",
                )
            )
        if _has_discrepancy(checks):
            break
    return ExperimentResult(
        experiment_id,
        "Estados señuelo y PNS",
        checks,
        raw,
        diagnostics,
        [
            "Y1, Q1 y e1 son diagnósticos asintóticos vacuum+weak, no intervalos finite-key ni prueba de seguridad.",
            "La QBER de vacío es no concluyente cuando no hay conteos oscuros ni bits cribados.",
        ],
        _has_discrepancy(checks),
    )


def experiment_e91(seeds: Sequence[int]) -> ExperimentResult:
    experiment_id = "exp08_e91"
    pulses = 4_096
    source_error = 0.15
    depolarizing = 0.2
    cases = [
        ("ideal", base_e91_scenario(), 0.0, 2.0 * math.sqrt(2.0)),
        (
            "ruido de fuente",
            replace(
                base_e91_scenario(),
                source=SourceConfig(
                    kind="entangled_pair",
                    preparation_error_probability=source_error,
                ),
            ),
            2.0 * source_error / 3.0,
            2.0 * math.sqrt(2.0) * (1.0 - 4.0 * source_error / 3.0),
        ),
        (
            "ruido de canal",
            replace(
                base_e91_scenario(),
                channel=ChannelConfig(
                    kind="ideal", depolarizing_probability=depolarizing
                ),
            ),
            depolarizing / 2.0,
            2.0 * math.sqrt(2.0) * (1.0 - depolarizing),
        ),
    ]
    raw: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
    checks: list[Check] = []
    for label, template, qber_prediction, chsh_prediction in cases:
        errors = sifted = 0
        chsh_values: list[float] = []
        term_totals: dict[str, int] = {}
        for repetition, seed in enumerate(seeds):
            scenario = replace(template, pulses=pulses, seed=seed)
            result = run_scenario(scenario)
            errors += result.metrics.errors
            sifted += result.metrics.sifted
            if result.metrics.chsh_s is not None:
                chsh_values.append(result.metrics.chsh_s)
            by_term = result.bell["chsh_sample_size_by_term"]
            for term, count in by_term.items():
                term_totals[term] = term_totals.get(term, 0) + int(count)
            raw.append(
                {
                    "experiment": experiment_id,
                    "case": label,
                    "repetition": repetition,
                    "seed": seed,
                    "errors": result.metrics.errors,
                    "sifted": result.metrics.sifted,
                    "qber": result.assessment.qber_value,
                    "chsh_s": result.metrics.chsh_s,
                    "chsh_sample_size": result.bell["chsh_sample_size"],
                }
            )
            diagnostics.append(
                {
                    "experiment": experiment_id,
                    "case": label,
                    "repetition": repetition,
                    "seed": seed,
                    "chsh_sample_size_by_term": by_term,
                }
            )
        checks.append(
            _proportion_check(
                experiment=experiment_id,
                check="QBER de clave",
                case=label,
                prediction=qber_prediction,
                numerator=errors,
                denominator=sifted,
                repetitions=len(seeds),
                family_tests=6,
            )
        )
        checks.append(
            _mean_check(
                experiment=experiment_id,
                check="CHSH",
                case=label,
                prediction=chsh_prediction,
                values=chsh_values,
                family_tests=6,
                notes="Media entre semillas con intervalo de Student; S ideal=2√2.",
            )
        )
        checks.append(
            _assertion_check(
                experiment=experiment_id,
                check="muestra por término CHSH",
                case=label,
                passed=len(term_totals) == 4 and min(term_totals.values(), default=0) > 0,
                observed=float(min(term_totals.values(), default=0)),
                prediction=None,
                repetitions=len(seeds),
                sample_size=sum(term_totals.values()),
                criterion="los cuatro términos tienen coincidencias; mínimos registrados por separado",
                notes=json.dumps(term_totals, ensure_ascii=False, sort_keys=True),
            )
        )
        if _has_discrepancy(checks):
            break

    if not _has_discrepancy(checks):
        no_coincidence_defined: list[bool] = []
        for repetition, seed in enumerate(seeds):
            scenario = replace(
                base_e91_scenario(),
                pulses=256,
                seed=seed,
                detector=DetectorConfig(kind="threshold", efficiency=0.0),
            )
            result = run_scenario(scenario)
            no_coincidence_defined.append(result.bell["observed_chsh_s"] is not None)
            raw.append(
                {
                    "experiment": experiment_id,
                    "case": "sin coincidencias",
                    "repetition": repetition,
                    "seed": seed,
                    "errors": result.metrics.errors,
                    "sifted": result.metrics.sifted,
                    "qber": result.assessment.qber_value,
                    "chsh_s": result.bell["observed_chsh_s"],
                    "chsh_sample_size": result.bell["chsh_sample_size"],
                }
            )
        checks.append(
            _assertion_check(
                experiment=experiment_id,
                check="ausencia de conclusión",
                case="eficiencia detector=0",
                passed=not any(no_coincidence_defined),
                observed=float(sum(no_coincidence_defined)),
                prediction=0.0,
                repetitions=len(seeds),
                sample_size=256 * len(seeds),
                criterion="observed_chsh_s es null en todas las semillas sin coincidencias",
            )
        )
    return ExperimentResult(
        experiment_id,
        "E91",
        checks,
        raw,
        diagnostics,
        [
            "CHSH es un diagnóstico observado bajo fair sampling, sin test de significación ni cierre de loopholes.",
            "Las predicciones de ruido usan el canal Pauli/despolarizante exacto de la implementación congelada.",
        ],
        _has_discrepancy(checks),
    )


EXPERIMENTS: tuple[Callable[[Sequence[int]], ExperimentResult], ...] = (
    experiment_bb84,
    experiment_source,
    experiment_fiber_detector,
    experiment_quantum_noise,
    experiment_timing,
    experiment_intercept_resend,
    experiment_decoy_pns,
    experiment_e91,
)


def _json_safe(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, tuple | list):
        return [_json_safe(item) for item in value]
    return value


def _write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    keys = sorted({str(key) for row in rows for key in row})
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=keys)
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    key: (
                        json.dumps(_json_safe(row.get(key)), ensure_ascii=False, sort_keys=True)
                        if isinstance(row.get(key), dict | list | tuple)
                        else row.get(key)
                    )
                    for key in keys
                }
            )


def _save_figure(result: ExperimentResult, directory: Path) -> None:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as exc:
        raise RuntimeError("matplotlib is required for verification figures") from exc

    groups: dict[str, list[Check]] = {}
    for check in result.checks:
        if check.mean is not None:
            groups.setdefault(check.check, []).append(check)
    if not groups:
        raise ValueError(f"{result.experiment_id} has no finite values to plot")
    maximum_group_size = max(len(group) for group in groups.values())
    with plt.rc_context(
        {
            "figure.figsize": (
                max(8.0, maximum_group_size * 0.8),
                max(5.0, len(groups) * 2.8),
            ),
            "font.size": 8,
            "svg.hashsalt": result.experiment_id,
        }
    ):
        figure, axes = plt.subplots(
            len(groups),
            1,
            squeeze=False,
            constrained_layout=True,
        )
        for axis, (check_name, plotted) in zip(
            axes[:, 0], groups.items(), strict=True
        ):
            positions = list(range(len(plotted)))
            observed = [float(check.mean) for check in plotted]
            lower = [
                0.0
                if check.ci_lower is None
                else max(0.0, float(check.mean) - check.ci_lower)
                for check in plotted
            ]
            upper = [
                0.0
                if check.ci_upper is None
                else max(0.0, check.ci_upper - float(check.mean))
                for check in plotted
            ]
            axis.errorbar(
                positions,
                observed,
                yerr=[lower, upper],
                fmt="o",
                capsize=3,
                label="simulación ± IC 95 %",
            )
            predicted_points = [
                (position, check.prediction)
                for position, check in zip(positions, plotted, strict=True)
                if check.prediction is not None
            ]
            if predicted_points:
                axis.scatter(
                    [point[0] for point in predicted_points],
                    [point[1] for point in predicted_points],
                    marker="x",
                    color="black",
                    label="predicción",
                    zorder=3,
                )
            axis.set_xticks(
                positions,
                [check.case for check in plotted],
                rotation=25,
                ha="right",
            )
            axis.set_ylabel(check_name)
            axis.grid(alpha=0.25)
            axis.legend(loc="best")
        figure.suptitle(f"{result.title} — {result.classification}")
        for suffix, kwargs in (
            ("svg", {"format": "svg", "metadata": {"Date": None}}),
            ("png", {"format": "png", "dpi": 180}),
        ):
            figure.savefig(directory / f"{result.experiment_id}.{suffix}", **kwargs)
        plt.close(figure)


def _fmt(value: float | None) -> str:
    return "—" if value is None else f"{value:.8g}"


def _report(
    results: Sequence[ExperimentResult],
    commit: str,
    dirty: bool,
    simulator_source_dirty: bool,
) -> str:
    lines = [
        "# Informe de verificación interna",
        "",
        f"Versión congelada: `{commit}`. Estado dirty global durante la campaña: `{str(dirty).lower()}`; cambios bajo `src/`: `{str(simulator_source_dirty).lower()}`.",
        "",
        "Se usaron las mismas 20 semillas en todos los puntos comparables. Las proporciones se agruparon por conteos y se acompañan de intervalos de Wilson al 95 %; las medias entre semillas usan Student al 95 %. Los percentiles no se usan como intervalos de confianza. Para decidir discrepancias en familias con varios puntos se aplicó una banda simultánea Bonferroni al 95 %; un fallo del intervalo individual que aún queda dentro de esa banda se clasifica como ‘superada con limitaciones’.",
        "",
        "Este informe valida consistencia interna y predicciones analíticas del modelo educativo. No convierte tasas asintóticas, estimadores señuelo ni CHSH observado en una prueba de seguridad.",
        "",
        "## Resumen",
        "",
        "| Experimento | Clasificación | Comprobaciones | Ejecución detenida |",
        "| --- | --- | ---: | --- |",
    ]
    for result in results:
        lines.append(
            f"| {result.title} | {result.classification} | {len(result.checks)} | {'sí' if result.stopped_early else 'no'} |"
        )
    for result in results:
        lines.extend(
            [
                "",
                f"## {result.title}",
                "",
                f"Clasificación global: **{result.classification}**.",
                "",
                "| Comprobación | Caso | Predicción | Media | Incertidumbre 95 % | Diferencia | Clasificación |",
                "| --- | --- | ---: | ---: | ---: | ---: | --- |",
            ]
        )
        for check in result.checks:
            lines.append(
                f"| {check.check} | {check.case} | {_fmt(check.prediction)} | {_fmt(check.mean)} | {_fmt(check.uncertainty)} | {_fmt(check.difference)} | {check.classification} |"
            )
        lines.extend(["", "Criterios y observaciones:", ""])
        for check in result.checks:
            note = f" {check.notes}" if check.notes else ""
            lines.append(f"- **{check.check} / {check.case}:** {check.criterion}.{note}")
        if result.limitations:
            lines.extend(["", "Limitaciones:", ""])
            lines.extend(f"- {item}" for item in result.limitations)
        lines.append(
            f"\nFigura principal: [{result.experiment_id}.svg]({result.experiment_id}.svg). Tabla: [{result.experiment_id}_summary.csv]({result.experiment_id}_summary.csv)."
        )
    lines.extend(
        [
            "",
            "## Interpretación final",
            "",
            "Las clasificaciones anteriores describen únicamente las comprobaciones ejecutadas sobre el snapshot congelado. Una comprobación ‘superada’ indica compatibilidad estadística con la predicción especificada; no demuestra completitud del simulador ni seguridad criptográfica. Toda discrepancia se conserva como resultado negativo y no se corrige en esta rama.",
            "",
        ]
    )
    return "\n".join(lines)


def _git_state() -> tuple[str, bool, bool]:
    import subprocess

    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    dirty = bool(
        subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=REPO_ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    )
    simulator_source_dirty = bool(
        subprocess.run(
            ["git", "status", "--porcelain", "--", "src"],
            cwd=REPO_ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    )
    return commit, dirty, simulator_source_dirty


def run_campaign(
    output_dir: Path = DEFAULT_ARTIFACT_DIR,
    *,
    allow_simulator_source_dirty: bool = False,
) -> list[ExperimentResult]:
    """Run all independent experiments and atomically publish their evidence."""

    if len(DEFAULT_SEEDS) != 20:
        raise RuntimeError("the internal campaign requires exactly 20 default seeds")
    output_dir = Path(output_dir)
    if output_dir.exists():
        raise FileExistsError(f"verification output already exists: {output_dir}")
    commit, dirty, simulator_source_dirty = _git_state()
    if simulator_source_dirty and not allow_simulator_source_dirty:
        raise RuntimeError(
            "the campaign refuses to run with changes under src/; use a clean "
            "worktree at the frozen commit or pass the explicit source-dirty "
            "override when validating intentional model changes"
        )
    results: list[ExperimentResult] = []
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".internal_verification-", dir=output_dir.parent))
    try:
        for experiment in EXPERIMENTS:
            result = experiment(DEFAULT_SEEDS)
            results.append(result)
            _write_csv(
                stage / f"{result.experiment_id}_raw.csv",
                result.raw_rows,
            )
            _write_csv(
                stage / f"{result.experiment_id}_summary.csv",
                [asdict(check) for check in result.checks],
            )
            if result.diagnostics:
                _write_csv(
                    stage / f"{result.experiment_id}_diagnostics.csv",
                    result.diagnostics,
                )
            _save_figure(result, stage)
            print(f"{result.experiment_id}: {result.classification}", flush=True)
        payload = {
            "schema_version": 1,
            "frozen_commit": commit,
            "dirty": dirty,
            "simulator_source_dirty": simulator_source_dirty,
            "confidence_level": CONFIDENCE_LEVEL,
            "seeds": list(DEFAULT_SEEDS),
            "results": [
                {
                    "experiment_id": result.experiment_id,
                    "title": result.title,
                    "classification": result.classification,
                    "stopped_early": result.stopped_early,
                    "limitations": result.limitations,
                    "checks": [asdict(check) for check in result.checks],
                }
                for result in results
            ],
        }
        (stage / "internal_verification_results.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        (stage / "internal_verification_report.md").write_text(
            _report(results, commit, dirty, simulator_source_dirty),
            encoding="utf-8",
            newline="\n",
        )
        os.replace(stage, output_dir)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_ARTIFACT_DIR)
    parser.add_argument(
        "--allow-source-dirty",
        action="store_true",
        help=(
            "run against intentional uncommitted src changes and record the "
            "dirty state in the report"
        ),
    )
    args = parser.parse_args(argv)
    results = run_campaign(
        args.output_dir,
        allow_simulator_source_dirty=args.allow_source_dirty,
    )
    print(f"Artefactos publicados en {args.output_dir}")
    return int(any(result.classification == "discrepancia detectada" for result in results))


if __name__ == "__main__":
    raise SystemExit(main())
