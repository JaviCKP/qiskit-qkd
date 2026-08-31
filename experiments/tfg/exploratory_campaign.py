"""Reproducible sensitivity and stress campaign for the TFG.

The campaign complements analytical verification with exploratory sweeps.  Its
outputs describe the frozen simulator under declared assumptions; they are not
finite-key bounds, hardware validation, or security certification.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from importlib import metadata
from pathlib import Path
from typing import Any

from qiskit_qkd import (
    ChannelConfig,
    DecoyIntensity,
    DetectorConfig,
    EveConfig,
    PostProcessingConfig,
    Scenario,
    SourceConfig,
    TimingConfig,
    t_interval,
    wilson_interval,
)

from .common import extract_run_row, run_scenario
from .configuration import DEFAULT_SEEDS, base_bb84_scenario, base_e91_scenario
from .exploratory_plotting import FIGURE_NAMES, save_exploratory_figure

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT_DIR = REPO_ROOT / "artifacts" / "tfg_exploratory_campaign"
CONFIDENCE_LEVEL = 0.95


def _validated_grid(
    name: str,
    values: Sequence[float],
    *,
    positive: bool = False,
    probability: bool = False,
) -> tuple[float, ...]:
    materialized = tuple(values)
    if not materialized:
        raise ValueError(f"{name} must not be empty")
    normalized: list[float] = []
    for value in materialized:
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise TypeError(f"{name} must contain numbers")
        numeric = float(value)
        if not math.isfinite(numeric):
            raise ValueError(f"{name} must contain finite numbers")
        if positive and numeric <= 0.0:
            raise ValueError(f"{name} must contain positive values")
        if not positive and numeric < 0.0:
            raise ValueError(f"{name} must contain non-negative values")
        if probability and numeric > 1.0:
            raise ValueError(f"{name} must contain probabilities in [0, 1]")
        normalized.append(numeric)
    if len(set(normalized)) != len(normalized):
        raise ValueError(f"{name} must not contain duplicate values")
    return tuple(normalized)


@dataclass(frozen=True, slots=True)
class CampaignProfile:
    """Execution scale and grids for one reproducible campaign profile."""

    name: str
    seeds: tuple[int, ...]
    pulses: int
    detailed_pulses: int
    decoy_pulses: int
    distance_km: tuple[float, ...]
    dark_count_rates_hz: tuple[float, ...]
    gate_widths_s: tuple[float, ...]
    jitters_s: tuple[float, ...]
    clock_rates_hz: tuple[float, ...]
    signal_intensities: tuple[float, ...]
    decoy_distances_km: tuple[float, ...]
    e91_noise_probabilities: tuple[float, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("name must be a non-empty string")
        seeds = tuple(self.seeds)
        if not seeds or any(
            isinstance(seed, bool) or not isinstance(seed, int) or seed < 0
            for seed in seeds
        ):
            raise ValueError("seeds must contain non-negative integers")
        if len(set(seeds)) != len(seeds):
            raise ValueError("seeds must be unique")
        for field_name in ("pulses", "detailed_pulses", "decoy_pulses"):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{field_name} must be positive")
        object.__setattr__(self, "seeds", seeds)
        object.__setattr__(
            self,
            "distance_km",
            _validated_grid("distance_km", self.distance_km),
        )
        object.__setattr__(
            self,
            "dark_count_rates_hz",
            _validated_grid(
                "dark_count_rates_hz",
                self.dark_count_rates_hz,
            ),
        )
        object.__setattr__(
            self,
            "gate_widths_s",
            _validated_grid("gate_widths_s", self.gate_widths_s, positive=True),
        )
        object.__setattr__(
            self,
            "jitters_s",
            _validated_grid("jitters_s", self.jitters_s),
        )
        object.__setattr__(
            self,
            "clock_rates_hz",
            _validated_grid(
                "clock_rates_hz",
                self.clock_rates_hz,
                positive=True,
            ),
        )
        object.__setattr__(
            self,
            "signal_intensities",
            _validated_grid(
                "signal_intensities",
                self.signal_intensities,
                positive=True,
            ),
        )
        object.__setattr__(
            self,
            "decoy_distances_km",
            _validated_grid("decoy_distances_km", self.decoy_distances_km),
        )
        object.__setattr__(
            self,
            "e91_noise_probabilities",
            _validated_grid(
                "e91_noise_probabilities",
                self.e91_noise_probabilities,
                probability=True,
            ),
        )


QUICK_PROFILE = CampaignProfile(
    name="quick",
    seeds=DEFAULT_SEEDS[:2],
    pulses=512,
    detailed_pulses=1_024,
    decoy_pulses=2_000,
    distance_km=(0.0, 50.0, 100.0),
    dark_count_rates_hz=(0.0, 1e5, 1e7),
    gate_widths_s=(0.25e-9, 1e-9, 4e-9),
    jitters_s=(0.0, 0.25e-9, 1e-9),
    clock_rates_hz=(0.5e6, 2e6, 10e6),
    signal_intensities=(0.2, 0.6, 1.0),
    decoy_distances_km=(0.0, 40.0, 80.0),
    e91_noise_probabilities=(0.0, 0.2, 0.3, 0.4),
)

THESIS_PROFILE = CampaignProfile(
    name="thesis",
    seeds=DEFAULT_SEEDS[:10],
    pulses=4_096,
    detailed_pulses=8_192,
    decoy_pulses=12_000,
    distance_km=(0.0, 25.0, 50.0, 75.0, 100.0),
    dark_count_rates_hz=(0.0, 1e4, 1e5, 1e6, 1e7),
    gate_widths_s=(0.25e-9, 0.5e-9, 1e-9, 2e-9, 4e-9),
    jitters_s=(0.0, 0.1e-9, 0.25e-9, 0.5e-9, 1e-9),
    clock_rates_hz=(0.25e6, 0.5e6, 1e6, 2e6, 5e6, 10e6),
    signal_intensities=(0.2, 0.4, 0.6, 0.8, 1.0),
    decoy_distances_km=(0.0, 20.0, 40.0, 60.0, 80.0),
    e91_noise_probabilities=(0.0, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4),
)

PROFILES = {profile.name: profile for profile in (QUICK_PROFILE, THESIS_PROFILE)}


@dataclass(slots=True)
class ExploratoryResult:
    """Rows, summaries, and interpretation boundary for one experiment."""

    experiment_id: str
    title: str
    raw_rows: list[dict[str, Any]]
    summary_rows: list[dict[str, Any]]
    limitations: list[str]


def _finite_values(rows: Iterable[Mapping[str, Any]], key: str) -> list[float]:
    values: list[float] = []
    for row in rows:
        value = row.get(key)
        if isinstance(value, bool) or not isinstance(value, int | float):
            continue
        numeric = float(value)
        if math.isfinite(numeric):
            values.append(numeric)
    return values


def _mean_summary(
    rows: Sequence[Mapping[str, Any]],
    key: str,
) -> dict[str, int | float | None]:
    values = _finite_values(rows, key)
    interval = t_interval(values, level=CONFIDENCE_LEVEL)
    return {
        "n": len(values),
        "estimate": math.fsum(values) / len(values) if values else None,
        "ci_lower": interval.lower,
        "ci_upper": interval.upper,
    }


def _pooled_summary(
    rows: Sequence[Mapping[str, Any]],
    *,
    numerator_key: str,
    denominator_key: str,
) -> dict[str, int | float | None]:
    numerator = 0
    denominator = 0
    for row in rows:
        left = row.get(numerator_key)
        right = row.get(denominator_key)
        if left is None and right == 0:
            left = 0
        if not all(
            isinstance(value, int) and not isinstance(value, bool) and value >= 0
            for value in (left, right)
        ):
            raise ValueError(
                f"{numerator_key}/{denominator_key} require non-negative counts"
            )
        if int(left) > int(right):
            raise ValueError(
                f"{numerator_key} cannot exceed {denominator_key}: {left}>{right}"
            )
        numerator += int(left)
        denominator += int(right)
    if denominator == 0:
        return {
            "numerator": numerator,
            "denominator": denominator,
            "estimate": None,
            "ci_lower": None,
            "ci_upper": None,
        }
    interval = wilson_interval(numerator, denominator, level=CONFIDENCE_LEVEL)
    return {
        "numerator": numerator,
        "denominator": denominator,
        "estimate": numerator / denominator,
        "ci_lower": interval.lower,
        "ci_upper": interval.upper,
    }


def _basis_qber(events: Iterable[Any]) -> dict[str, dict[str, int | float | None]]:
    counts = {
        "Z": {"errors": 0, "bits": 0},
        "X": {"errors": 0, "bits": 0},
    }
    for event in events:
        basis = getattr(event, "alice_basis", None)
        if basis not in counts or getattr(event, "sifted", False) is not True:
            continue
        error = getattr(event, "error", None)
        if not isinstance(error, bool):
            continue
        counts[basis]["bits"] += 1
        counts[basis]["errors"] += int(error)
    return {
        basis: {
            **row,
            "qber": row["errors"] / row["bits"] if row["bits"] else None,
        }
        for basis, row in counts.items()
    }


def _base_row(
    *,
    experiment_id: str,
    case_label: str,
    repetition: int,
    requested_scenario: Scenario,
    result: Any,
) -> dict[str, Any]:
    row = extract_run_row(
        experiment_id=experiment_id,
        case_label=case_label,
        repetition=repetition,
        requested_scenario=requested_scenario,
        result=result,
    )
    row["assessment_scope"] = result.assessment.security_scope
    row["finite_key"] = result.assessment.finite_key
    row["composable"] = result.assessment.composable
    row["timing_discards"] = result.metrics.timing_discards
    row["dead_time_discards"] = result.metrics.dead_time_discards
    row["afterpulse_clicks"] = result.metrics.afterpulse_clicks
    return row


def _group_summary(
    rows: Sequence[dict[str, Any]],
    *,
    group_keys: Sequence[str],
    proportions: Mapping[str, tuple[str, str]],
    means: Sequence[str] = (),
) -> list[dict[str, Any]]:
    grouped: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(tuple(row[key] for key in group_keys), []).append(row)
    summaries: list[dict[str, Any]] = []
    for group_values, group in grouped.items():
        summary = dict(zip(group_keys, group_values, strict=True))
        summary["repetitions"] = len(group)
        summary["seeds"] = [row["seed"] for row in group]
        for name, (numerator, denominator) in proportions.items():
            values = _pooled_summary(
                group,
                numerator_key=numerator,
                denominator_key=denominator,
            )
            summary.update({f"{name}_{key}": value for key, value in values.items()})
        for name in means:
            values = _mean_summary(group, name)
            summary.update({f"{name}_{key}": value for key, value in values.items()})
        summaries.append(summary)
    return sorted(summaries, key=lambda row: tuple(str(row[key]) for key in group_keys))


def experiment_distance_dark_counts(profile: CampaignProfile) -> ExploratoryResult:
    """Map BB84 gain and QBER over distance and detector dark noise."""

    experiment_id = "exp11_distancia_ruido"
    rows: list[dict[str, Any]] = []
    for distance_km in profile.distance_km:
        for dark_rate_hz in profile.dark_count_rates_hz:
            for repetition, seed in enumerate(profile.seeds):
                scenario = replace(
                    base_bb84_scenario(),
                    pulses=profile.pulses,
                    seed=seed,
                    channel=ChannelConfig(
                        kind="fiber",
                        distance_km=distance_km,
                        attenuation_db_km=0.2,
                    ),
                    detector=DetectorConfig(
                        kind="threshold",
                        efficiency=0.25,
                        dark_count_rate_hz=dark_rate_hz,
                        gate_width_s=1e-9,
                    ),
                    event_sample_size=0,
                )
                result = run_scenario(scenario)
                row = _base_row(
                    experiment_id=experiment_id,
                    case_label=f"L={distance_km:g};dark={dark_rate_hz:g}",
                    repetition=repetition,
                    requested_scenario=scenario,
                    result=result,
                )
                row.update(
                    {
                        "distance_km": distance_km,
                        "dark_count_rate_hz": dark_rate_hz,
                    }
                )
                rows.append(row)
    summary = _group_summary(
        rows,
        group_keys=("distance_km", "dark_count_rate_hz"),
        proportions={
            "qber": ("qber_error_count", "qber_bit_count"),
            "gain": ("detected", "pulses"),
        },
        means=("rate_estimate_bps",),
    )
    return ExploratoryResult(
        experiment_id,
        "Distancia y cuentas oscuras",
        rows,
        summary,
        [
            "El mapa usa una fibra homogénea de 0,2 dB/km y un detector efectivo de eficiencia 0,25.",
            "Las tasas oscuras altas son puntos de estrés del modelo, no la ficha de un detector comercial concreto.",
            "La tasa es un diagnóstico pedagógico asintótico y no una cota finite-key.",
        ],
    )


def experiment_timing_window(profile: CampaignProfile) -> ExploratoryResult:
    """Map the trade-off between timing acceptance and integrated noise."""

    experiment_id = "exp12_ventana_jitter"
    rows: list[dict[str, Any]] = []
    for gate_width_s in profile.gate_widths_s:
        for jitter_s in profile.jitters_s:
            for repetition, seed in enumerate(profile.seeds):
                scenario = replace(
                    base_bb84_scenario(),
                    pulses=profile.pulses,
                    seed=seed,
                    channel=ChannelConfig(
                        kind="fiber",
                        distance_km=20.0,
                        attenuation_db_km=0.2,
                        background_count_rate_hz=5e6,
                    ),
                    detector=DetectorConfig(
                        kind="threshold",
                        efficiency=0.6,
                        dark_count_rate_hz=500.0,
                        gate_width_s=gate_width_s,
                    ),
                    timing=TimingConfig(
                        jitter_std_s=jitter_s,
                        slot_assignment_policy="discard",
                    ),
                    event_sample_size=0,
                )
                result = run_scenario(scenario)
                row = _base_row(
                    experiment_id=experiment_id,
                    case_label=(
                        f"gate_ns={gate_width_s * 1e9:g};"
                        f"jitter_ns={jitter_s * 1e9:g}"
                    ),
                    repetition=repetition,
                    requested_scenario=scenario,
                    result=result,
                )
                accepted = max(0, result.metrics.transmitted - result.metrics.timing_discards)
                row.update(
                    {
                        "gate_width_s": gate_width_s,
                        "gate_width_ns": gate_width_s * 1e9,
                        "jitter_s": jitter_s,
                        "jitter_ns": jitter_s * 1e9,
                        "timing_accepted": accepted,
                        "timing_trials": result.metrics.transmitted,
                    }
                )
                rows.append(row)
    summary = _group_summary(
        rows,
        group_keys=("gate_width_ns", "jitter_ns"),
        proportions={
            "qber": ("qber_error_count", "qber_bit_count"),
            "gain": ("detected", "pulses"),
            "timing_acceptance": ("timing_accepted", "timing_trials"),
        },
        means=("rate_estimate_bps",),
    )
    return ExploratoryResult(
        experiment_id,
        "Ventana temporal y jitter",
        rows,
        summary,
        [
            "La política temporal es discard y los puntos son escenarios estáticos independientes.",
            "La tasa de fondo de 5 MHz fuerza a que una ventana ancha tenga un coste visible; no representa por sí sola un montaje concreto.",
            "El barrido no conserva memoria del detector entre celdas.",
        ],
    )


def experiment_detector_memory(profile: CampaignProfile) -> ExploratoryResult:
    """Study clock-rate interactions with dead time and afterpulsing."""

    experiment_id = "exp13_memoria_detector"
    conditions = (
        ("sin_memoria", 0.0, 0.0, None),
        ("postpulso", 0.0, 0.12, 2e-6),
        ("tiempo_muerto", 1e-6, 0.0, None),
        ("combinado", 1e-6, 0.12, 2e-6),
    )
    rows: list[dict[str, Any]] = []
    for condition, dead_time_s, afterpulse_probability, afterpulse_tau_s in conditions:
        for clock_rate_hz in profile.clock_rates_hz:
            for repetition, seed in enumerate(profile.seeds):
                scenario = replace(
                    base_bb84_scenario(),
                    pulses=profile.pulses,
                    clock_rate_hz=clock_rate_hz,
                    seed=seed,
                    detector=DetectorConfig(
                        kind="threshold",
                        efficiency=0.55,
                        dead_time_s=dead_time_s,
                        afterpulse_probability=afterpulse_probability,
                        afterpulse_tau_s=afterpulse_tau_s,
                    ),
                    post_processing=PostProcessingConfig(
                        qber_abort_threshold=None,
                        qber_sample_fraction=0.0,
                    ),
                    event_sample_size=0,
                )
                result = run_scenario(scenario)
                row = _base_row(
                    experiment_id=experiment_id,
                    case_label=f"{condition};clock={clock_rate_hz:g}",
                    repetition=repetition,
                    requested_scenario=scenario,
                    result=result,
                )
                row.update(
                    {
                        "condition": condition,
                        "clock_rate_hz": clock_rate_hz,
                        "clock_rate_mhz": clock_rate_hz / 1e6,
                        "dead_time_s": dead_time_s,
                        "afterpulse_probability": afterpulse_probability,
                        "afterpulse_tau_s": afterpulse_tau_s,
                        "detected_rate_hz": (
                            result.metrics.detected / profile.pulses * clock_rate_hz
                        ),
                        "sifted_rate_hz": (
                            result.metrics.sifted / profile.pulses * clock_rate_hz
                        ),
                        "dead_time_trials": profile.pulses,
                        "afterpulse_trials": profile.pulses,
                    }
                )
                rows.append(row)
    summary = _group_summary(
        rows,
        group_keys=("condition", "clock_rate_mhz"),
        proportions={
            "qber": ("qber_error_count", "qber_bit_count"),
            "dead_time_fraction": ("dead_time_discards", "dead_time_trials"),
            "afterpulse_fraction": ("afterpulse_clicks", "afterpulse_trials"),
        },
        means=("detected_rate_hz", "sifted_rate_hz"),
    )
    return ExploratoryResult(
        experiment_id,
        "Memoria del detector",
        rows,
        summary,
        [
            "El tiempo muerto es de 1 microsegundo y el postpulso parte de 0,12 con decaimiento de 2 microsegundos en los casos correspondientes.",
            "Se mantienen constantes la fuente, el canal y la eficiencia; la comparación describe el detector efectivo de la librería.",
            "La saturación observada no se generaliza a toda arquitectura de detector.",
        ],
    )


def experiment_same_qber(profile: CampaignProfile) -> ExploratoryResult:
    """Compare distinct mechanisms tuned to about ten percent aggregate QBER."""

    experiment_id = "exp14_qber_misma_causas"
    theta_z = 2.0 * math.asin(math.sqrt(0.2))
    templates = (
        ("ideal", "Ideal", {}),
        (
            "preparacion",
            "Preparación",
            {"source": SourceConfig(preparation_error_probability=0.1)},
        ),
        (
            "eve",
            "Eve",
            {
                "eavesdropper": EveConfig(
                    kind="intercept_resend",
                    intercept_probability=0.4,
                )
            },
        ),
        (
            "lectura",
            "Lectura",
            {
                "detector": DetectorConfig(
                    kind="threshold",
                    efficiency=1.0,
                    readout_error_probability=0.1,
                )
            },
        ),
        (
            "despolarizacion",
            "Despolarización",
            {"channel": ChannelConfig(depolarizing_probability=0.2)},
        ),
        (
            "rotacion_rz",
            "Rotación Rz",
            {"channel": ChannelConfig(polarization_rotation_z_rad=theta_z)},
        ),
    )
    rows: list[dict[str, Any]] = []
    for cause, cause_label, overrides in templates:
        for repetition, seed in enumerate(profile.seeds):
            scenario = replace(
                base_bb84_scenario(),
                pulses=profile.detailed_pulses,
                seed=seed,
                post_processing=PostProcessingConfig(
                    qber_abort_threshold=None,
                    qber_sample_fraction=0.0,
                ),
                event_sample_size=profile.detailed_pulses,
                **overrides,
            )
            result = run_scenario(scenario)
            by_basis = _basis_qber(result.event_sample)
            row = _base_row(
                experiment_id=experiment_id,
                case_label=cause,
                repetition=repetition,
                requested_scenario=scenario,
                result=result,
            )
            row.update(
                {
                    "cause": cause,
                    "cause_label": cause_label,
                    "z_errors": by_basis["Z"]["errors"],
                    "z_bits": by_basis["Z"]["bits"],
                    "x_errors": by_basis["X"]["errors"],
                    "x_bits": by_basis["X"]["bits"],
                    "eve_information_estimate": (
                        result.metrics.eve_information_estimate
                    ),
                }
            )
            rows.append(row)
    summary = _group_summary(
        rows,
        group_keys=("cause", "cause_label"),
        proportions={
            "qber": ("qber_error_count", "qber_bit_count"),
            "qber_z": ("z_errors", "z_bits"),
            "qber_x": ("x_errors", "x_bits"),
            "gain": ("detected", "pulses"),
        },
        means=("eve_information_estimate", "rate_estimate_bps"),
    )
    return ExploratoryResult(
        experiment_id,
        "Mismo QBER y causas diferentes",
        rows,
        summary,
        [
            "Los parámetros se escogieron para producir cerca de un 10 % de QBER agregada bajo las fórmulas del modelo.",
            "La información de Eve es un diagnóstico interno y no una variable observada directamente por Alice y Bob.",
            "La comparación demuestra no identificabilidad dentro de este conjunto; no enumera todas las causas posibles de una QBER dada.",
        ],
    )


def experiment_decoy_mu_distance(profile: CampaignProfile) -> ExploratoryResult:
    """Sweep signal intensity and distance with and without a PNS stress case."""

    experiment_id = "exp15_mu_distancia_pns"
    attacks = (
        ("sin_eve", EveConfig(kind="none")),
        (
            "pns_bloqueo_05",
            EveConfig(
                kind="photon_number_splitting",
                attack_position="pre_loss",
                pns_block_single_photon_probability=0.5,
            ),
        ),
    )
    rows: list[dict[str, Any]] = []
    for attack, eve in attacks:
        for distance_km in profile.decoy_distances_km:
            for signal_mu in profile.signal_intensities:
                intensities = (
                    DecoyIntensity("signal", signal_mu, 0.7),
                    DecoyIntensity("decoy", 0.1, 0.2),
                    DecoyIntensity("vacuum", 0.0, 0.1),
                )
                for repetition, seed in enumerate(profile.seeds):
                    scenario = replace(
                        base_bb84_scenario(),
                        pulses=profile.decoy_pulses,
                        seed=seed,
                        source=SourceConfig(
                            kind="weak_coherent",
                            decoy_intensities=intensities,
                        ),
                        channel=ChannelConfig(
                            kind="fiber",
                            distance_km=distance_km,
                            attenuation_db_km=0.2,
                        ),
                        detector=DetectorConfig(
                            kind="threshold",
                            efficiency=0.6,
                            dark_count_rate_hz=500.0,
                            gate_width_s=1e-9,
                        ),
                        eavesdropper=eve,
                        post_processing=PostProcessingConfig(
                            qber_abort_threshold=None,
                            qber_sample_fraction=0.0,
                            decoy_security_estimation_enabled=True,
                        ),
                        event_sample_size=0,
                    )
                    result = run_scenario(scenario)
                    signal = result.decoy["signal"]
                    security = result.decoy.get("security", {})
                    decoy_rate = security.get("secret_key_rate_bps")
                    if isinstance(decoy_rate, bool) or not isinstance(
                        decoy_rate,
                        int | float,
                    ):
                        decoy_rate = None
                    row = _base_row(
                        experiment_id=experiment_id,
                        case_label=(
                            f"{attack};L={distance_km:g};mu={signal_mu:g}"
                        ),
                        repetition=repetition,
                        requested_scenario=scenario,
                        result=result,
                    )
                    row.update(
                        {
                            "attack": attack,
                            "distance_km": distance_km,
                            "signal_mu": signal_mu,
                            "signal_pulses": int(signal["pulses"]),
                            "signal_detected": int(signal["detected"]),
                            "signal_sifted": int(signal["sifted"]),
                            "signal_errors": int(signal["errors"]),
                            "signal_multi_photon": int(signal["multi_photon"]),
                            "decoy_rate_bps": decoy_rate,
                            "decoy_valid": security.get("valid"),
                            "decoy_data_status": security.get("data_status"),
                            "eve_information_estimate": (
                                result.metrics.eve_information_estimate
                            ),
                        }
                    )
                    rows.append(row)
    summary = _group_summary(
        rows,
        group_keys=("attack", "distance_km", "signal_mu"),
        proportions={
            "signal_gain": ("signal_detected", "signal_pulses"),
            "signal_qber": ("signal_errors", "signal_sifted"),
            "multi_photon_fraction": (
                "signal_multi_photon",
                "signal_pulses",
            ),
        },
        means=("decoy_rate_bps", "eve_information_estimate"),
    )
    return ExploratoryResult(
        experiment_id,
        "Intensidad, distancia y PNS",
        rows,
        summary,
        [
            "El estimador es el diagnóstico asintótico vacuum+weak implementado por la librería.",
            "Las celdas sin estimación disponible se conservan como datos ausentes y no se reemplazan por cero.",
            "El ataque PNS con bloqueo 0,5 es un caso de estrés parametrizado, no una estrategia óptima universal.",
        ],
    )


def experiment_e91_noise(profile: CampaignProfile) -> ExploratoryResult:
    """Trace QBER and observed CHSH through a depolarizing-noise sweep."""

    experiment_id = "exp16_e91_transicion_ruido"
    rows: list[dict[str, Any]] = []
    for probability in profile.e91_noise_probabilities:
        for repetition, seed in enumerate(profile.seeds):
            scenario = replace(
                base_e91_scenario(),
                pulses=profile.pulses,
                seed=seed,
                channel=ChannelConfig(
                    kind="ideal",
                    depolarizing_probability=probability,
                ),
                event_sample_size=0,
            )
            result = run_scenario(scenario)
            row = _base_row(
                experiment_id=experiment_id,
                case_label=f"p={probability:g}",
                repetition=repetition,
                requested_scenario=scenario,
                result=result,
            )
            chsh_s = result.metrics.chsh_s
            row.update(
                {
                    "depolarizing_probability": probability,
                    "chsh_s": chsh_s,
                    "chsh_violation": int(
                        chsh_s is not None and abs(chsh_s) > 2.0
                    ),
                    "chsh_defined": int(chsh_s is not None),
                    "chsh_sample_size": result.bell["chsh_sample_size"],
                }
            )
            rows.append(row)
    summary = _group_summary(
        rows,
        group_keys=("depolarizing_probability",),
        proportions={
            "qber": ("qber_error_count", "qber_bit_count"),
            "chsh_violation_fraction": (
                "chsh_violation",
                "chsh_defined",
            ),
        },
        means=("chsh_s", "chsh_sample_size"),
    )
    for row in summary:
        probability = float(row["depolarizing_probability"])
        row["predicted_qber"] = probability / 2.0
        row["predicted_chsh_s"] = 2.0 * math.sqrt(2.0) * (1.0 - probability)
    return ExploratoryResult(
        experiment_id,
        "Transición de E91 bajo ruido",
        rows,
        summary,
        [
            "CHSH se calcula sobre coincidencias postseleccionadas bajo fair sampling.",
            "La fracción de semillas con S mayor que 2 es descriptiva y no sustituye un test de significación.",
            "El barrido no cierra las lagunas de detección o localidad ni demuestra seguridad independiente del dispositivo.",
        ],
    )


EXPERIMENTS = (
    experiment_distance_dark_counts,
    experiment_timing_window,
    experiment_detector_memory,
    experiment_same_qber,
    experiment_decoy_mu_distance,
    experiment_e91_noise,
)


def _json_safe(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, tuple | list):
        return [_json_safe(item) for item in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(
        json.dumps(
            _json_safe(payload),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    keys = sorted({str(key) for row in rows for key in row})
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=keys)
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    key: (
                        json.dumps(
                            _json_safe(row.get(key)),
                            ensure_ascii=False,
                            sort_keys=True,
                        )
                        if isinstance(row.get(key), dict | list | tuple)
                        else row.get(key)
                    )
                    for key in keys
                }
            )


def _git_state() -> dict[str, Any]:
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    source_status = subprocess.run(
        ["git", "status", "--porcelain", "--", "src/qiskit_qkd"],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    return {
        "commit": commit,
        "dirty": bool(status),
        "dirty_paths": status,
        "simulator_source_dirty": bool(source_status),
        "simulator_source_dirty_paths": source_status,
    }


def _version(package: str) -> str:
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return "unavailable"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _report(
    results: Sequence[ExploratoryResult],
    profile: CampaignProfile,
    provenance: Mapping[str, Any],
) -> str:
    lines = [
        "# Campaña exploratoria del TFG",
        "",
        (
            f"Perfil `{profile.name}` con {len(profile.seeds)} semillas comunes "
            f"por punto. Commit `{provenance['commit']}`; estado dirty: "
            f"`{str(provenance['dirty']).lower()}`."
        ),
        "",
        (
            "Las proporciones se agrupan por numeradores y denominadores y usan "
            "intervalos de Wilson del 95 %. Las medias entre semillas usan "
            "intervalos de Student del 95 %. Estos intervalos cuantifican la "
            "variación Monte Carlo, no incertidumbre de hardware ni seguridad "
            "finite-key."
        ),
        "",
        "| Experimento | Ejecuciones | Celdas | Figura |",
        "| --- | ---: | ---: | --- |",
    ]
    for result in results:
        figure = FIGURE_NAMES[result.experiment_id]
        lines.append(
            f"| {result.title} | {len(result.raw_rows)} | "
            f"{len(result.summary_rows)} | `figures/{figure}.svg` |"
        )
    for result in results:
        lines.extend(
            [
                "",
                f"## {result.title}",
                "",
                (
                    f"Se publicaron {len(result.raw_rows)} ejecuciones y "
                    f"{len(result.summary_rows)} puntos agregados."
                ),
                "",
                "Limitaciones:",
                "",
            ]
        )
        lines.extend(f"- {item}" for item in result.limitations)
    lines.extend(
        [
            "",
            "## Alcance",
            "",
            (
                "Los barridos son verificaciones de sensibilidad y pruebas de "
                "estrés del modelo. No validan un dispositivo comercial, no "
                "producen cotas de clave finita y no convierten CHSH en una "
                "prueba de Bell sin lagunas."
            ),
            "",
        ]
    )
    return "\n".join(lines)


def run_campaign(
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    *,
    profile: CampaignProfile = THESIS_PROFILE,
    allow_simulator_source_dirty: bool = False,
) -> list[ExploratoryResult]:
    """Execute all families and publish one complete, non-overwriting bundle."""

    output_dir = Path(output_dir)
    if output_dir.exists():
        raise FileExistsError(f"campaign output already exists: {output_dir}")
    provenance = _git_state()
    if provenance["simulator_source_dirty"] and not allow_simulator_source_dirty:
        raise RuntimeError(
            "the campaign refuses source changes under src/qiskit_qkd; use a "
            "clean worktree or pass --allow-source-dirty and retain the manifest"
        )
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(
        tempfile.mkdtemp(
            prefix=f".{output_dir.name}-",
            dir=output_dir.parent,
        )
    )
    results: list[ExploratoryResult] = []
    try:
        (stage / "figures").mkdir()
        (stage / "experiments").mkdir()
        for experiment in EXPERIMENTS:
            result = experiment(profile)
            results.append(result)
            experiment_dir = stage / "experiments" / result.experiment_id
            experiment_dir.mkdir()
            _write_csv(experiment_dir / "raw.csv", result.raw_rows)
            _write_csv(experiment_dir / "summary.csv", result.summary_rows)
            _write_json(
                experiment_dir / "result.json",
                {
                    "experiment_id": result.experiment_id,
                    "title": result.title,
                    "limitations": result.limitations,
                    "summary": result.summary_rows,
                },
            )
            save_exploratory_figure(
                result.experiment_id,
                result.summary_rows,
                stage / "figures",
            )
            print(
                f"{result.experiment_id}: {len(result.raw_rows)} ejecuciones",
                flush=True,
            )
        all_raw = [row for result in results for row in result.raw_rows]
        all_summary = [
            {"experiment_id": result.experiment_id, **row}
            for result in results
            for row in result.summary_rows
        ]
        _write_csv(stage / "raw_runs.csv", all_raw)
        _write_csv(stage / "summary.csv", all_summary)
        provenance = {
            **provenance,
            "python": sys.version,
            "versions": {
                "qiskit-qkd": _version("qiskit-qkd"),
                "qiskit": _version("qiskit"),
                "qiskit-aer": _version("qiskit-aer"),
                "matplotlib": _version("matplotlib"),
            },
            "command": [sys.executable, *sys.argv],
            "generator": str(Path(__file__).resolve()),
            "generator_sha256": _sha256(Path(__file__).resolve()),
        }
        _write_json(
            stage / "configuration.json",
            {
                "confidence_level": CONFIDENCE_LEVEL,
                "profile": asdict(profile),
                "provenance": provenance,
            },
        )
        _write_json(
            stage / "results.json",
            {
                "schema_version": 1,
                "experiments": [
                    {
                        "experiment_id": result.experiment_id,
                        "title": result.title,
                        "limitations": result.limitations,
                        "summary": result.summary_rows,
                    }
                    for result in results
                ],
            },
        )
        (stage / "report.md").write_text(
            _report(results, profile, provenance),
            encoding="utf-8",
            newline="\n",
        )
        files = sorted(path for path in stage.rglob("*") if path.is_file())
        _write_json(
            stage / "manifest.json",
            {
                "schema_version": 1,
                "profile": profile.name,
                "provenance": provenance,
                "files": {
                    path.relative_to(stage).as_posix(): _sha256(path)
                    for path in files
                },
            },
        )
        os.replace(stage, output_dir)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=sorted(PROFILES), default="thesis")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument(
        "--allow-source-dirty",
        action="store_true",
        help="run deliberately against source changes and record their paths",
    )
    args = parser.parse_args(argv)
    run_campaign(
        args.output_dir,
        profile=PROFILES[args.profile],
        allow_simulator_source_dirty=args.allow_source_dirty,
    )
    print(f"Artefactos publicados en {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "CampaignProfile",
    "ExploratoryResult",
    "PROFILES",
    "QUICK_PROFILE",
    "THESIS_PROFILE",
    "experiment_decoy_mu_distance",
    "experiment_detector_memory",
    "experiment_distance_dark_counts",
    "experiment_e91_noise",
    "experiment_same_qber",
    "experiment_timing_window",
    "run_campaign",
]
