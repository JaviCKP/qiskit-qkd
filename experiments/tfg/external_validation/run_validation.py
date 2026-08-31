"""Partial external validation against Zhao et al. quant-ph/0601168v2.

This module intentionally keeps reported, derived, and assumed quantities
separate. It never optimizes scenario inputs against the published outputs.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import shutil
import statistics
import sys
import tempfile
from pathlib import Path
from typing import Any

from experiments.tfg.common import run_scenario
from experiments.tfg.configuration import DEFAULT_SEEDS
from qiskit_qkd import (
    ChannelConfig,
    DecoyIntensity,
    DetectorConfig,
    PostProcessingConfig,
    ProtocolConfig,
    Scenario,
    SourceConfig,
)

PAPER_URL = "https://arxiv.org/abs/quant-ph/0601168"
PAPER_N = 105_000_000
CLOCK_RATE_HZ = 5_000_000.0
MU = 0.55
NU = 0.152
SELECTION = {"signal": 0.635, "decoy": 0.203, "vacuum": 0.162}
DISTANCE_KM = 60.0
ATTENUATION_DB_KM = 0.21
ETA_BOB = 0.0582
Y0_INTRINSIC = 6.14e-5
E_DETECTOR = 1.38e-2
ERROR_CORRECTION_EFFICIENCY = 1.22
U_ALPHA = 10.0
DEFAULT_MC_PULSES = 250_000
DEFAULT_OUTPUT = Path("artifacts/external_validation")

PUBLISHED = {
    "gain_signal": 1.81e-3,
    "gain_decoy": 5.47e-4,
    "gain_vacuum": 6.02e-5,
    "qber_signal": 3.05e-2,
    "qber_decoy": 7.78e-2,
    "qber_vacuum": 0.51,
    "q_factor": 0.319,
    "final_rate_per_pulse": 8.45e-5,
}


def binary_entropy(probability: float) -> float:
    """Return H2 with physical endpoint handling."""

    if probability <= 0.0 or probability >= 1.0:
        return 0.0
    return -probability * math.log2(probability) - (
        1.0 - probability
    ) * math.log2(1.0 - probability)


def total_efficiency(*, fixed_loss_db: float = 0.0, detector_efficiency: float = ETA_BOB) -> float:
    """Return the fiber-plus-receiver photon detection efficiency."""

    loss_db = ATTENUATION_DB_KM * DISTANCE_KM + fixed_loss_db
    return detector_efficiency * 10.0 ** (-loss_db / 10.0)


def expected_gain_qber(
    intensity: float,
    *,
    eta: float,
    y0: float = Y0_INTRINSIC,
    error: float = E_DETECTOR,
) -> tuple[float, float]:
    """Evaluate Zhao et al. Eq. (7) using dB-consistent transmission."""

    signal_click = 1.0 - math.exp(-eta * intensity)
    gain = y0 + signal_click
    qber = (0.5 * y0 + error * signal_click) / gain if gain > 0.0 else math.nan
    return gain, qber


def article_finite_estimate() -> dict[str, float]:
    """Substitute Table III into Eqs. (3)-(6), without fitting."""

    q_mu = PUBLISHED["gain_signal"]
    q_nu = PUBLISHED["gain_decoy"]
    e_mu = PUBLISHED["qber_signal"]
    y0 = PUBLISHED["gain_vacuum"]
    n_nu = SELECTION["decoy"] * PAPER_N
    n_0 = SELECTION["vacuum"] * PAPER_N
    q_nu_lower = q_nu * (1.0 - U_ALPHA / math.sqrt(n_nu * q_nu))
    y0_lower = y0 * (1.0 - U_ALPHA / math.sqrt(n_0 * y0))
    y0_upper = y0 * (1.0 + U_ALPHA / math.sqrt(n_0 * y0))
    denominator = MU * NU - NU**2
    q1_lower = MU**2 * math.exp(-MU) / denominator * (
        q_nu_lower * math.exp(NU)
        - q_mu * math.exp(MU) * NU**2 / MU**2
        - y0_upper * (MU**2 - NU**2) / MU**2
    )
    y1_lower = q1_lower / (MU * math.exp(-MU))
    e1_upper = (
        e_mu * q_mu - 0.5 * y0_lower * math.exp(-MU)
    ) / q1_lower
    rate_per_pulse = PUBLISHED["q_factor"] * (
        -q_mu
        * ERROR_CORRECTION_EFFICIENCY
        * binary_entropy(e_mu)
        + q1_lower * (1.0 - binary_entropy(e1_upper))
    )
    return {
        "q_nu_lower": q_nu_lower,
        "y0_lower": y0_lower,
        "y0_upper": y0_upper,
        "q1_lower": q1_lower,
        "y1_lower": y1_lower,
        "e1_upper": e1_upper,
        "rate_per_pulse": max(0.0, rate_per_pulse),
        "rate_bps": max(0.0, rate_per_pulse) * CLOCK_RATE_HZ,
    }


def asymptotic_estimate(
    *,
    q_mu: float,
    q_nu: float,
    y0: float,
    e_mu: float,
    e_nu: float,
    basis_sift_factor: float,
    signal_fraction: float,
) -> dict[str, float]:
    """Mirror qiskit-qkd's vacuum+weak asymptotic diagnostic formula."""

    denominator = MU * NU - NU**2
    y1_raw = MU / denominator * (
        q_nu * math.exp(NU)
        - q_mu * math.exp(MU) * NU**2 / MU**2
        - (MU**2 - NU**2) / MU**2 * y0
    )
    y1_lower = min(1.0, max(0.0, y1_raw))
    q1_lower = MU * math.exp(-MU) * y1_lower
    if y1_lower == 0.0:
        e1_upper = 1.0
    else:
        e1_raw = (
            e_nu * q_nu * math.exp(NU) - 0.5 * y0
        ) / (NU * y1_lower)
        e1_upper = min(1.0, max(0.0, e1_raw))
    per_signal = basis_sift_factor * max(
        0.0,
        q1_lower * (1.0 - binary_entropy(e1_upper))
        - ERROR_CORRECTION_EFFICIENCY * q_mu * binary_entropy(e_mu),
    )
    per_emitted = signal_fraction * per_signal
    return {
        "y1_lower": y1_lower,
        "q1_lower": q1_lower,
        "e1_upper": e1_upper,
        "rate_per_signal_pulse": per_signal,
        "rate_per_emitted_pulse": per_emitted,
        "rate_bps": CLOCK_RATE_HZ * per_emitted,
    }


def effective_dark_rate_hz(gate_width_s: float) -> float:
    """Convert the reported per-gate yield to Scenario's Poisson rate."""

    return -math.log1p(-Y0_INTRINSIC) / gate_width_s


def build_scenario(*, pulses: int, seed: int) -> Scenario:
    """Build the nearest directly executable Scenario."""

    gate_width_s = 1.0 / CLOCK_RATE_HZ
    return Scenario(
        pulses=pulses,
        clock_rate_hz=CLOCK_RATE_HZ,
        seed=seed,
        protocol=ProtocolConfig(name="bb84", basis_choices=("Z", "X")),
        source=SourceConfig(
            kind="decoy_weak_coherent",
            decoy_intensities=(
                DecoyIntensity("signal", MU, SELECTION["signal"]),
                DecoyIntensity("decoy", NU, SELECTION["decoy"]),
                DecoyIntensity("vacuum", 0.0, SELECTION["vacuum"]),
            ),
        ),
        channel=ChannelConfig(
            kind="fiber",
            distance_km=DISTANCE_KM,
            attenuation_db_km=ATTENUATION_DB_KM,
            fixed_loss_db=0.0,
            wavelength_nm=1550.0,
        ),
        detector=DetectorConfig(
            kind="threshold",
            efficiency=ETA_BOB,
            dark_count_rate_hz=effective_dark_rate_hz(gate_width_s),
            gate_width_s=gate_width_s,
            dead_time_s=0.0,
            afterpulse_probability=0.0,
            readout_error_probability=E_DETECTOR,
            double_click_policy="random",
        ),
        post_processing=PostProcessingConfig(
            qber_abort_threshold=None,
            qber_sample_fraction=0.0,
            error_correction_efficiency=ERROR_CORRECTION_EFFICIENCY,
            privacy_amplification_enabled=False,
            decoy_security_estimation_enabled=True,
            decoy_security_method="vacuum_weak_asymptotic",
        ),
        event_sample_size=0,
        metadata={
            "purpose": "partial_external_validation",
            "reference": "Zhao et al. quant-ph/0601168v2",
            "value_status": {
                "reported": [
                    "pulses",
                    "clock_rate_hz",
                    "source.decoy_intensities",
                    "channel.distance_km",
                    "channel.attenuation_db_km",
                    "channel.wavelength_nm",
                    "detector.efficiency",
                    "detector.readout_error_probability",
                    "post_processing.error_correction_efficiency",
                ],
                "derived": [
                    "channel.fixed_loss_db",
                    "detector.dark_count_rate_hz",
                ],
                "assumed": [
                    "detector.gate_width_s",
                    "detector.dead_time_s",
                    "detector.afterpulse_probability",
                    "uniform_basis_selection",
                ],
                "adjusted": [],
            },
        },
    )


def wilson_interval(successes: int, trials: int) -> tuple[float, float]:
    """Return a two-sided 95% Wilson interval."""

    if trials <= 0:
        return math.nan, math.nan
    z = 1.959963984540054
    p = successes / trials
    denominator = 1.0 + z**2 / trials
    center = (p + z**2 / (2.0 * trials)) / denominator
    half = z / denominator * math.sqrt(
        p * (1.0 - p) / trials + z**2 / (4.0 * trials**2)
    )
    return max(0.0, center - half), min(1.0, center + half)


def mean_t_interval(values: list[float]) -> tuple[float, float, float, float]:
    """Return mean, sample standard deviation, SE, and 95% t half-width."""

    if not values:
        return math.nan, math.nan, math.nan, math.nan
    mean = statistics.fmean(values)
    if len(values) == 1:
        return mean, math.nan, math.nan, math.nan
    std = statistics.stdev(values)
    se = std / math.sqrt(len(values))
    # t(0.975, 19); the production run deliberately uses 20 seeds.
    t_critical = 2.093024054 if len(values) == 20 else 1.959963985
    return mean, std, se, t_critical * se


def run_repetitions(*, pulses: int, seeds: tuple[int, ...]) -> list[dict[str, Any]]:
    """Execute canonical qiskit-qkd runs and flatten requested observables."""

    rows: list[dict[str, Any]] = []
    for repetition, seed in enumerate(seeds):
        scenario = build_scenario(pulses=pulses, seed=seed)
        result = run_scenario(scenario)
        security = result.decoy["security"]
        row: dict[str, Any] = {
            "repetition": repetition,
            "seed": seed,
            "pulses": pulses,
            "scenario_digest": scenario.digest(),
            "backend_primitive": result.qiskit.get("primitive"),
            "global_detected": result.metrics.detected,
            "global_sifted": result.metrics.sifted,
            "global_errors": result.metrics.errors,
            "global_sifted_rate_bps": result.metrics.sifted_key_rate_bps,
            "global_legacy_secret_rate_bps": result.metrics.secret_key_rate_bps,
            "y1_lower": security["single_photon_yield_lower_bound"],
            "q1_lower": security["single_photon_gain_lower_bound"],
            "e1_upper": security["single_photon_error_rate_upper_bound"],
            "estimated_rate_per_signal_pulse": security[
                "secret_fraction_per_signal_pulse"
            ],
            "estimated_rate_bps": security["secret_key_rate_bps"],
        }
        for name in ("signal", "decoy", "vacuum"):
            intensity = result.decoy[name]
            row[f"{name}_pulses"] = intensity["pulses"]
            row[f"{name}_detected"] = intensity["detected"]
            row[f"{name}_sifted"] = intensity["sifted"]
            row[f"{name}_errors"] = intensity["errors"]
            row[f"{name}_gain"] = intensity["gain"]
            row[f"{name}_qber"] = intensity["qber"]
        rows.append(row)
        print(
            f"completed seed {seed} ({repetition + 1}/{len(seeds)}): "
            f"Qmu={row['signal_gain']:.6g}, rate={row['estimated_rate_bps']:.3f} bps",
            flush=True,
        )
    return rows


def aggregate_rows(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Pool binomial observables and summarize nonlinear estimates by seed."""

    summary: list[dict[str, Any]] = []
    pooled: dict[str, Any] = {}
    for name in ("signal", "decoy", "vacuum"):
        pulses = sum(int(row[f"{name}_pulses"]) for row in rows)
        detected = sum(int(row[f"{name}_detected"]) for row in rows)
        sifted = sum(int(row[f"{name}_sifted"]) for row in rows)
        errors = sum(int(row[f"{name}_errors"]) for row in rows)
        gain = detected / pulses
        qber = errors / sifted if sifted else math.nan
        gain_low, gain_high = wilson_interval(detected, pulses)
        qber_low, qber_high = wilson_interval(errors, sifted)
        pooled[name] = {
            "pulses": pulses,
            "detected": detected,
            "sifted": sifted,
            "errors": errors,
            "gain": gain,
            "qber": qber,
            "basis_sift_factor": sifted / detected if detected else math.nan,
            "selection_fraction": pulses / sum(int(row["pulses"]) for row in rows),
        }
        summary.extend(
            (
                {
                    "metric": f"gain_{name}",
                    "estimate": gain,
                    "ci95_low": gain_low,
                    "ci95_high": gain_high,
                    "uncertainty_method": "pooled Wilson 95%",
                    "numerator": detected,
                    "denominator": pulses,
                },
                {
                    "metric": f"qber_{name}",
                    "estimate": qber,
                    "ci95_low": qber_low,
                    "ci95_high": qber_high,
                    "uncertainty_method": "pooled Wilson 95%",
                    "numerator": errors,
                    "denominator": sifted,
                },
            )
        )
    pooled_asymptotic = asymptotic_estimate(
        q_mu=pooled["signal"]["gain"],
        q_nu=pooled["decoy"]["gain"],
        y0=pooled["vacuum"]["gain"],
        e_mu=pooled["signal"]["qber"],
        e_nu=pooled["decoy"]["qber"],
        basis_sift_factor=pooled["signal"]["basis_sift_factor"],
        signal_fraction=pooled["signal"]["selection_fraction"],
    )
    pooled["security"] = pooled_asymptotic
    per_seed_metrics = {
        "y1_lower": [float(row["y1_lower"]) for row in rows],
        "e1_upper": [float(row["e1_upper"]) for row in rows],
        "estimated_rate_bps": [float(row["estimated_rate_bps"]) for row in rows],
        "signal_sifted_rate_bps": [
            float(row["signal_sifted"]) / float(row["pulses"]) * CLOCK_RATE_HZ
            for row in rows
        ],
        "q_factor": [
            0.5 * float(row["signal_pulses"]) / float(row["pulses"])
            for row in rows
        ],
    }
    for metric, values in per_seed_metrics.items():
        mean, std, se, half = mean_t_interval(values)
        summary.append(
            {
                "metric": metric,
                "estimate": mean,
                "ci95_low": mean - half,
                "ci95_high": mean + half,
                "uncertainty_method": "mean across seeds; t 95%",
                "numerator": "",
                "denominator": len(values),
                "sample_std": std,
                "standard_error": se,
                "pooled_estimate": pooled_asymptotic.get(metric, ""),
            }
        )
    return summary, pooled


def expected_article_model() -> dict[str, float]:
    """Return the deterministic Eq. (7) prediction for the mapped scenario."""

    eta = total_efficiency()
    q_mu, e_mu = expected_gain_qber(MU, eta=eta)
    q_nu, e_nu = expected_gain_qber(NU, eta=eta)
    q_0, e_0 = expected_gain_qber(0.0, eta=eta)
    asymptotic = asymptotic_estimate(
        q_mu=q_mu,
        q_nu=q_nu,
        y0=q_0,
        e_mu=e_mu,
        e_nu=e_nu,
        basis_sift_factor=0.5,
        signal_fraction=SELECTION["signal"],
    )
    return {
        "eta_total": eta,
        "gain_signal": q_mu,
        "gain_decoy": q_nu,
        "gain_vacuum": q_0,
        "qber_signal": e_mu,
        "qber_decoy": e_nu,
        "qber_vacuum": e_0,
        **asymptotic,
    }


def comparison_rows(
    summary: list[dict[str, Any]], pooled: dict[str, Any]
) -> list[dict[str, Any]]:
    """Build the article-versus-simulator comparison with compatibility labels."""

    by_metric = {row["metric"]: row for row in summary}
    finite = article_finite_estimate()
    specifications = [
        ("gain_signal", PUBLISHED["gain_signal"], "directa", "1", "Tabla III frente a detecciones/pulsos de señal."),
        ("gain_decoy", PUBLISHED["gain_decoy"], "directa", "1", "Tabla III frente a detecciones/pulsos de señuelo."),
        ("gain_vacuum", PUBLISHED["gain_vacuum"], "directa", "1", "Tabla III frente a detecciones/pulsos de vacío."),
        ("qber_signal", PUBLISHED["qber_signal"], "directa", "1", "Errores/sifted por intensidad."),
        ("qber_decoy", PUBLISHED["qber_decoy"], "directa", "1", "Errores/sifted por intensidad."),
        ("qber_vacuum", PUBLISHED["qber_vacuum"], "aproximada", "1", "Muy pocos clics de vacío; ambos son diagnósticos."),
        ("y1_lower", finite["y1_lower"], "aproximada", "1", "Artículo derivado con u_alpha=10; simulador asintótico."),
        ("e1_upper", finite["e1_upper"], "aproximada", "1", "Artículo usa E_mu y correcciones finitas; simulador usa E_nu asintótico."),
        ("signal_sifted_rate_bps", PUBLISHED["q_factor"] * PUBLISHED["gain_signal"] * CLOCK_RATE_HZ, "aproximada", "bit/s", "Tasa del artículo derivada; escenario usa bases uniformes."),
        ("estimated_rate_bps", PUBLISHED["final_rate_per_pulse"] * CLOCK_RATE_HZ, "aproximada", "bit/s", "R^L publicada con u_alpha=10 frente a diagnóstico asintótico del simulador."),
    ]
    rows: list[dict[str, Any]] = []
    for metric, article, category, unit, note in specifications:
        simulation = by_metric[metric]
        estimate = float(simulation["estimate"])
        absolute = estimate - article
        rows.append(
            {
                "metric": metric,
                "comparison": category,
                "article_value": article,
                "simulator_estimate": estimate,
                "simulator_ci95_low": simulation["ci95_low"],
                "simulator_ci95_high": simulation["ci95_high"],
                "absolute_difference_sim_minus_article": absolute,
                "relative_difference": absolute / article if article != 0.0 else "",
                "unit": unit,
                "notes": note,
            }
        )
    rows.append(
        {
            "metric": "q_factor",
            "comparison": "aproximada",
            "article_value": PUBLISHED["q_factor"],
            "simulator_estimate": by_metric["q_factor"]["estimate"],
            "simulator_ci95_low": by_metric["q_factor"]["ci95_low"],
            "simulator_ci95_high": by_metric["q_factor"]["ci95_high"],
            "absolute_difference_sim_minus_article": by_metric["q_factor"]["estimate"] - PUBLISHED["q_factor"],
            "relative_difference": (by_metric["q_factor"]["estimate"] - PUBLISHED["q_factor"]) / PUBLISHED["q_factor"],
            "unit": "1",
            "notes": "Selección de señal observada por 0.5; Scenario impone bases uniformes y no exporta coincidencias sin detección.",
        }
    )
    return rows


def sensitivity_rows() -> list[dict[str, Any]]:
    """Evaluate declared non-fitted sensitivity intervals."""

    rows: list[dict[str, Any]] = []
    for fixed_loss_db in (0.0, 1.5, 3.0):
        detector_efficiency = ETA_BOB * 10.0 ** (fixed_loss_db / 10.0)
        eta = total_efficiency(
            fixed_loss_db=fixed_loss_db,
            detector_efficiency=detector_efficiency,
        )
        q_mu, e_mu = expected_gain_qber(MU, eta=eta)
        q_nu, e_nu = expected_gain_qber(NU, eta=eta)
        estimate = asymptotic_estimate(
            q_mu=q_mu,
            q_nu=q_nu,
            y0=Y0_INTRINSIC,
            e_mu=e_mu,
            e_nu=e_nu,
            basis_sift_factor=0.5,
            signal_fraction=SELECTION["signal"],
        )
        rows.append(
            {
                "sensitivity": "receiver_efficiency_split_fixed_product",
                "case": f"internal_loss={fixed_loss_db:g} dB",
                "value_status": "supuesto para sensibilidad",
                "eta_total": eta,
                "gain_signal": q_mu,
                "qber_signal": e_mu,
                "estimated_rate_bps": estimate["rate_bps"],
                "notes": f"detector_efficiency={detector_efficiency:.9g}; producto eta_Bob conservado",
            }
        )
    for extra_loss_db in (0.0, 1.5, 3.0):
        eta = total_efficiency(fixed_loss_db=extra_loss_db)
        q_mu, e_mu = expected_gain_qber(MU, eta=eta)
        q_nu, e_nu = expected_gain_qber(NU, eta=eta)
        estimate = asymptotic_estimate(
            q_mu=q_mu,
            q_nu=q_nu,
            y0=Y0_INTRINSIC,
            e_mu=e_mu,
            e_nu=e_nu,
            basis_sift_factor=0.5,
            signal_fraction=SELECTION["signal"],
        )
        rows.append(
            {
                "sensitivity": "unreported_extra_internal_loss_stress_test",
                "case": f"extra_loss={extra_loss_db:g} dB",
                "value_status": "supuesto; no usado en principal",
                "eta_total": eta,
                "gain_signal": q_mu,
                "qber_signal": e_mu,
                "estimated_rate_bps": estimate["rate_bps"],
                "notes": "Cuenta pérdida adicional sin compensar; no es una inferencia del artículo.",
            }
        )
    eta = total_efficiency()
    q_mu, e_mu = expected_gain_qber(MU, eta=eta)
    q_nu, e_nu = expected_gain_qber(NU, eta=eta)
    for residual_mu in (0.0, 0.001, 0.002):
        q_vacuum, e_vacuum = expected_gain_qber(residual_mu, eta=eta)
        naive = asymptotic_estimate(
            q_mu=q_mu,
            q_nu=q_nu,
            y0=q_vacuum,
            e_mu=e_mu,
            e_nu=e_nu,
            basis_sift_factor=0.5,
            signal_fraction=SELECTION["signal"],
        )
        rows.append(
            {
                "sensitivity": "residual_vacuum_intensity",
                "case": f"vacuum_mu={residual_mu:g}",
                "value_status": "supuesto para sensibilidad",
                "eta_total": eta,
                "gain_signal": q_mu,
                "qber_signal": e_mu,
                "gain_vacuum": q_vacuum,
                "qber_vacuum": e_vacuum,
                "estimated_rate_bps": naive["rate_bps"],
                "notes": "Tasa sólo diagnóstica si el residual se interpreta ingenuamente como Y0; Scenario no lo representa como vacío exacto.",
            }
        )
    for gate_ns in (1.0, 10.0, 200.0):
        gate_s = gate_ns * 1e-9
        rate_hz = effective_dark_rate_hz(gate_s)
        recovered_y0 = 1.0 - math.exp(-rate_hz * gate_s)
        rows.append(
            {
                "sensitivity": "dark_gate_parameterization",
                "case": f"gate={gate_ns:g} ns",
                "value_status": "supuesto + derivado",
                "dark_count_rate_hz": rate_hz,
                "recovered_y0": recovered_y0,
                "estimated_rate_bps": expected_article_model()["rate_bps"],
                "notes": "Y0 por pulso conservado exactamente; observables invariantes salvo redondeo.",
            }
        )
    return rows


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    """Write the union of row keys in deterministic first-seen order."""

    fieldnames: list[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def save_plots(
    output: Path,
    comparison: list[dict[str, Any]],
    sensitivity: list[dict[str, Any]],
) -> None:
    """Create publication-ready PNG and SVG comparisons."""

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    direct = {row["metric"]: row for row in comparison}
    with plt.rc_context(
        {
            "font.size": 9,
            "figure.figsize": (9.2, 6.4),
            "svg.hashsalt": "zhao-qiskit-qkd-external-validation",
        }
    ):
        figure, axes = plt.subplots(2, 1, constrained_layout=True)
        for axis, prefix, labels, ylabel in (
            (axes[0], "gain", ["signal", "decoy", "vacuum"], "Ganancia por pulso"),
            (axes[1], "qber", ["signal", "decoy", "vacuum"], "QBER"),
        ):
            positions = list(range(len(labels)))
            article = [direct[f"{prefix}_{name}"]["article_value"] for name in labels]
            simulated = [direct[f"{prefix}_{name}"]["simulator_estimate"] for name in labels]
            lower = [
                simulated[index] - direct[f"{prefix}_{name}"]["simulator_ci95_low"]
                for index, name in enumerate(labels)
            ]
            upper = [
                direct[f"{prefix}_{name}"]["simulator_ci95_high"] - simulated[index]
                for index, name in enumerate(labels)
            ]
            width = 0.36
            axis.bar([p - width / 2 for p in positions], article, width, label="Artículo")
            axis.bar(
                [p + width / 2 for p in positions],
                simulated,
                width,
                yerr=[lower, upper],
                capsize=4,
                label="qiskit-qkd (IC 95%)",
            )
            axis.set_xticks(positions, ["Señal", "Señuelo", "Vacío"])
            axis.set_ylabel(ylabel)
            axis.grid(axis="y", alpha=0.25)
            axis.legend()
        axes[0].set_yscale("log")
        figure.suptitle("Zhao et al. frente a simulación Monte Carlo")
        for extension in ("png", "svg"):
            figure.savefig(
                output / f"article_vs_simulator.{extension}",
                dpi=200 if extension == "png" else None,
                metadata={"Date": None} if extension == "svg" else {"Software": "qiskit-qkd"},
            )
        plt.close(figure)

    finite = article_finite_estimate()
    expected = expected_article_model()
    rate_row = direct["estimated_rate_bps"]
    with plt.rc_context({"font.size": 9, "figure.figsize": (8.6, 4.8)}):
        figure, axis = plt.subplots(constrained_layout=True)
        labels = [
            "Artículo\npublicado",
            "Ecs. (3)-(6)\nrecalculadas",
            "Modelo Ec. (7) +\nestimador asintótico",
            "Monte Carlo\nqiskit-qkd",
        ]
        values = [
            PUBLISHED["final_rate_per_pulse"] * CLOCK_RATE_HZ,
            finite["rate_bps"],
            expected["rate_bps"],
            rate_row["simulator_estimate"],
        ]
        colors = ["#4C78A8", "#F58518", "#54A24B", "#B279A2"]
        axis.bar(range(len(values)), values, color=colors)
        axis.errorbar(
            [3],
            [values[3]],
            yerr=[
                [values[3] - rate_row["simulator_ci95_low"]],
                [rate_row["simulator_ci95_high"] - values[3]],
            ],
            fmt="none",
            color="black",
            capsize=5,
        )
        axis.set_xticks(range(len(labels)), labels)
        axis.set_ylabel("Tasa estimada (bit/s)")
        axis.set_title("Tasas no equivalentes: publicación, sustitución y diagnóstico")
        axis.grid(axis="y", alpha=0.25)
        for extension in ("png", "svg"):
            figure.savefig(
                output / f"rate_formula_comparison.{extension}",
                dpi=200 if extension == "png" else None,
                metadata={"Date": None} if extension == "svg" else {"Software": "qiskit-qkd"},
            )
        plt.close(figure)

    stress = [
        row
        for row in sensitivity
        if row["sensitivity"] == "unreported_extra_internal_loss_stress_test"
    ]
    residual = [
        row
        for row in sensitivity
        if row["sensitivity"] == "residual_vacuum_intensity"
    ]
    with plt.rc_context({"font.size": 9, "figure.figsize": (9.0, 4.6)}):
        figure, axes = plt.subplots(1, 2, constrained_layout=True)
        axes[0].plot(
            [float(row["case"].split("=")[1].split()[0]) for row in stress],
            [row["estimated_rate_bps"] for row in stress],
            marker="o",
        )
        axes[0].set_xlabel("Pérdida interna extra supuesta (dB)")
        axes[0].set_ylabel("Tasa asintótica diagnóstica (bit/s)")
        axes[0].set_title("Estrés: pérdida no reportada")
        axes[1].plot(
            [float(row["case"].split("=")[1]) for row in residual],
            [row["gain_vacuum"] for row in residual],
            marker="o",
        )
        axes[1].axhline(PUBLISHED["gain_vacuum"], color="black", linestyle="--", label="Vacío publicado")
        axes[1].set_xlabel("Intensidad residual supuesta (fotones/pulso)")
        axes[1].set_ylabel("Ganancia de vacío esperada")
        axes[1].set_title("Sensibilidad a extinción finita")
        axes[1].legend()
        for axis in axes:
            axis.grid(alpha=0.25)
        for extension in ("png", "svg"):
            figure.savefig(
                output / f"assumption_sensitivity.{extension}",
                dpi=200 if extension == "png" else None,
                metadata={"Date": None} if extension == "svg" else {"Software": "qiskit-qkd"},
            )
        plt.close(figure)


def markdown_table(comparison: list[dict[str, Any]]) -> str:
    """Render the compact comparison table used by the report."""

    labels = {
        "gain_signal": "Ganancia señal",
        "gain_decoy": "Ganancia señuelo",
        "gain_vacuum": "Ganancia vacío",
        "qber_signal": "QBER señal",
        "qber_decoy": "QBER señuelo",
        "qber_vacuum": "QBER vacío",
        "y1_lower": "Y1 (cota inferior)",
        "e1_upper": "e1 (cota superior)",
        "signal_sifted_rate_bps": "Tasa cribada señal",
        "estimated_rate_bps": "Tasa estimada",
        "q_factor": "q",
    }
    lines = [
        "| Magnitud | Tipo | Artículo | Simulador (IC 95%) | Dif. abs. | Dif. rel. |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for row in comparison:
        relative = row["relative_difference"]
        relative_text = "—" if relative == "" else f"{100.0 * float(relative):+.2f}%"
        lines.append(
            f"| {labels[row['metric']]} | {row['comparison']} | "
            f"{float(row['article_value']):.6g} | "
            f"{float(row['simulator_estimate']):.6g} "
            f"[{float(row['simulator_ci95_low']):.6g}, {float(row['simulator_ci95_high']):.6g}] | "
            f"{float(row['absolute_difference_sim_minus_article']):+.6g} | {relative_text} |"
        )
    return "\n".join(lines)


def write_report(
    output: Path,
    *,
    rows: list[dict[str, Any]],
    summary: list[dict[str, Any]],
    comparison: list[dict[str, Any]],
    pooled: dict[str, Any],
) -> None:
    """Write a self-contained Spanish validation report."""

    finite = article_finite_estimate()
    expected = expected_article_model()
    total_pulses = sum(int(row["pulses"]) for row in rows)
    direct = [row for row in comparison if row["comparison"] == "directa"]
    direct_covered = sum(
        float(row["simulator_ci95_low"])
        <= float(row["article_value"])
        <= float(row["simulator_ci95_high"])
        for row in direct
    )
    report = f"""# Validación externa parcial frente a Zhao et al. (2006)

## Resumen ejecutivo

Se comparó `qiskit-qkd` con el experimento BB84 de vacío más señuelo débil sobre
60 km de fibra de Zhao et al. La configuración principal usa sólo parámetros
reportados o conversiones dimensionales explícitas; no contiene parámetros
ajustados. Se ejecutaron {len(rows)} semillas de {int(rows[0]['pulses']):,} pulsos,
{total_pulses:,} pulsos Monte Carlo en total, además de conservar un
`scenario_article_scale.json` con los {PAPER_N:,} pulsos del artículo.

Las ganancias y QBER por intensidad son comparaciones directas. `Y1`, `e1`, la
tasa cribada y la tasa estimada son aproximadas porque el artículo y el
simulador aplican convenciones o fórmulas distintas. El resultado constituye
una **validación externa parcial**: prueba coherencia de un subconjunto de
observables agregados bajo un mapeo documentado, no toda la física.

## Fuentes y trazabilidad

La fuente primaria es [Zhao et al., quant-ph/0601168v2]({PAPER_URL}), leída en
su PDF completo de cinco páginas. La formulación de vacío más señuelo débil se
traza también a Ma et al., *Physical Review A* 72, 012326 (2005), DOI
`10.1103/PhysRevA.72.012326`. No se usaron blogs ni resúmenes como fuente de
parámetros. Véanse `source_notes.md`, `parameter_mapping.csv`, `references.bib`
y `hypotheses.md` en este paquete.

## Escenario construido

- BB84 con bases Z/X uniformes y fuente coherente débil aleatorizada en fase.
- Intensidades `mu={MU}`, `nu={NU}`, vacío nominal 0; selección
  `{SELECTION['signal']}/{SELECTION['decoy']}/{SELECTION['vacuum']}`.
- Fibra {DISTANCE_KM:g} km a {ATTENUATION_DB_KM} dB/km (12.6 dB) y 1550 nm.
- `eta_Bob={ETA_BOB}` como eficiencia global efectiva; pérdida interna extra 0.
- `Y0={Y0_INTRINSIC}` por pulso representado mediante una ventana efectiva de
  200 ns y una tasa Poisson derivada de
  `{effective_dark_rate_hz(1 / CLOCK_RATE_HZ):.6f} Hz`.
- Error simétrico de lectura `{E_DETECTOR}` y `f={ERROR_CORRECTION_EFFICIENCY}`.
- Dead time, afterpulsing, jitter y demás efectos no reportados se fijan a cero,
  se etiquetan como supuestos y no se optimizan.

La transmisión total esperada es `{expected['eta_total']:.9g}`. La Ec. (7) del
artículo predice `Q_mu={expected['gain_signal']:.9g}` y
`Q_nu={expected['gain_decoy']:.9g}` antes de cualquier muestreo Monte Carlo.

## Artículo frente a simulador

{markdown_table(comparison)}

Las diferencias son `simulador - artículo`; la diferencia relativa sólo se
calcula con denominador distinto de cero. Los IC de ganancias/QBER son Wilson
agrupados al 95%. Los IC de `Y1`, `e1`, tasas y `q` son intervalos t al 95%
sobre las {len(rows)} semillas; `raw_runs.csv` conserva cada repetición.

En las comparaciones clasificadas como directas, {direct_covered} de
{len(direct)} valores publicados caen dentro del IC 95% Monte Carlo. La
estimación de tasa media es `{next(row for row in comparison if row['metric'] == 'estimated_rate_bps')['simulator_estimate']:.6g}`
bit/s, pero su intervalo es ancho y su compatibilidad numérica no elimina la
diferencia de fórmula. El `q` simulado se deriva como fracción de pulsos de
señal por 0.5: el resultado exportado no conserva coincidencias de base para
pulsos no detectados, así que su intervalo sólo refleja la selección de clase.

![Ganancias y QBER](article_vs_simulator.png)

## Fórmulas y magnitudes no equivalentes

La Ec. (4) del artículo aplica correcciones de diez desviaciones estándar en
las Ecs. (3), (5) y (6). Al sustituir literalmente Tabla III y `N=105,000,000`
se obtiene:

- `Q1^L={finite['q1_lower']:.9g}` y `Y1^L={finite['y1_lower']:.9g}`;
- `e1^U={finite['e1_upper']:.9g}`;
- `R={finite['rate_per_pulse']:.9g}` bit/pulso =
  `{finite['rate_bps']:.6g}` bit/s.

Esta sustitución no reproduce el `R^L=8.45e-5` bit/pulso publicado (422.5
bit/s). No se corrigió la discrepancia ajustando `N`, `f`, `Y0` o las ganancias.
El estimador `vacuum_weak_asymptotic` de `qiskit-qkd`, por su parte, no aplica
`u_alpha`, obtiene `e1` desde el QBER del señuelo y declara explícitamente
`finite_key=False`, `composable=False`. Por eso la tasa publicada y la tasa del
simulador son sólo una comparación aproximada.

![Comparación de fórmulas de tasa](rate_formula_comparison.png)

No son comparables como la misma magnitud:

- `metrics.secret_key_rate_bps`, que es la tasa BB84 global heredada basada en
  QBER agregado, frente a la cota decoy del artículo;
- `classical.final_key_length`, del postprocesado pedagógico del simulador,
  frente a los aproximadamente 9 kbit comunicados;
- conteos temporales/eventos APD individuales, porque el montaje Plug & Play,
  sus dos detectores, electrónica, dead time y afterpulsing no están
  reproducidos explícitamente;
- una cota de clave finita o componible: ninguna salida aquí tiene ese alcance.

## Sensibilidad a datos no reportados

`sensitivity.csv` contiene todos los puntos y su etiqueta de procedencia.

1. Repartir el mismo `eta_Bob` entre eficiencia y 0-3 dB de pérdida interna no
   cambia ganancias ni tasa: sólo el producto es identificable.
2. Añadir, como prueba de estrés no principal, 1.5 o 3 dB sin compensar sí reduce
   ganancias y tasa. Esto muestra el efecto de una pérdida adicional, pero no
   implica que el montaje la tuviera: sería doble contabilización si
   `eta_Bob` ya es global.
3. Una intensidad residual de vacío entre 0 y 0.002 fotones/pulso eleva su
   ganancia. `qiskit-qkd` exige intensidad exactamente cero para clasificar una
   clase como vacío; la tasa mostrada para esos puntos es sólo el resultado
   ingenuo de tratar esa ganancia como `Y0`, no una cota de seguridad.
4. Variar la ventana efectiva entre 1 y 200 ns, recalculando la tasa oscura para
   conservar el `Y0` publicado, deja los observables invariantes. El artículo
   identifica la probabilidad por pulso, no la pareja tasa-ancho.

![Sensibilidad](assumption_sensitivity.png)

## Conclusión

Los resultados permiten hablar de **validación externa parcial** de las
ganancias, QBER y tendencias de tasa del simulador para este régimen de BB84
con vacío más señuelo débil. La comparación está limitada por la eficiencia
compuesta de Bob, parámetros temporales no publicados, el menor tamaño Monte
Carlo y, sobre todo, la diferencia entre la receta estadística del artículo y
el estimador asintótico pedagógico del software.

No se ha validado toda la física del simulador, no se ha demostrado seguridad,
no se ha reproducido exactamente el montaje y la tasa obtenida no constituye
una cota de clave finita ni componible.
"""
    (output / "external_validation_report.md").write_text(
        report, encoding="utf-8", newline="\n"
    )


def publish(
    *, output: Path, rows: list[dict[str, Any]], mc_pulses: int, seeds: tuple[int, ...]
) -> None:
    """Publish a complete bundle atomically to a previously absent directory."""

    if output.exists():
        raise FileExistsError(
            f"output already exists: {output}. Remove it explicitly before regenerating."
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{output.name}-", dir=output.parent))
    try:
        summary, pooled = aggregate_rows(rows)
        comparison = comparison_rows(summary, pooled)
        sensitivity = sensitivity_rows()
        write_csv(stage / "raw_runs.csv", rows)
        write_csv(stage / "monte_carlo_summary.csv", summary)
        write_csv(stage / "article_vs_simulator.csv", comparison)
        write_csv(stage / "sensitivity.csv", sensitivity)
        write_csv(
            stage / "non_comparable.csv",
            [
                {"magnitude": "metrics.secret_key_rate_bps", "reason": "Tasa BB84 global heredada; no usa la cota decoy del artículo."},
                {"magnitude": "classical.final_key_length", "reason": "Postprocesado pedagógico distinto del bloque final publicado."},
                {"magnitude": "finite/composable key bound", "reason": "El estimador declara finite_key=False y composable=False."},
                {"magnitude": "detector-resolved temporal events", "reason": "El Scenario usa un detector umbral efectivo, no el montaje Plug & Play completo."},
            ],
        )
        expected = expected_article_model()
        finite = article_finite_estimate()
        write_csv(
            stage / "article_formula_checks.csv",
            [
                {
                    "calculation": "Eq. (7) mapped expected model",
                    **expected,
                    "value_status": "derivado",
                },
                {
                    "calculation": "Eqs. (3)-(6) literal Table III substitution",
                    **finite,
                    "published_rate_per_pulse": PUBLISHED["final_rate_per_pulse"],
                    "value_status": "derivado; discrepancia no ajustada",
                },
            ],
        )
        article_scenario = build_scenario(pulses=PAPER_N, seed=seeds[0])
        mc_scenario = build_scenario(pulses=mc_pulses, seed=seeds[0])
        (stage / "scenario_article_scale.json").write_text(
            article_scenario.to_json() + "\n", encoding="utf-8", newline="\n"
        )
        (stage / "scenario_monte_carlo.json").write_text(
            mc_scenario.to_json() + "\n", encoding="utf-8", newline="\n"
        )
        provenance = {
            "reference": PAPER_URL,
            "paper_version": "quant-ph/0601168v2 (2006-10-12)",
            "generator": str(Path(__file__).relative_to(Path.cwd())),
            "python": sys.version,
            "seeds": list(seeds),
            "pulses_per_seed": mc_pulses,
            "total_monte_carlo_pulses": mc_pulses * len(seeds),
            "scenario_article_digest": article_scenario.digest(),
            "scenario_monte_carlo_digest": mc_scenario.digest(),
            "adjusted_parameters": [],
            "uncertainty": {
                "binomial": "pooled Wilson 95%",
                "nonlinear": "mean across seeds, t 95%",
            },
        }
        (stage / "provenance.json").write_text(
            json.dumps(provenance, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        source_dir = Path(__file__).resolve().parent
        for name in (
            "source_notes.md",
            "parameter_mapping.csv",
            "references.bib",
            "hypotheses.md",
        ):
            shutil.copy2(source_dir / name, stage / name)
        save_plots(stage, comparison, sensitivity)
        write_report(
            stage,
            rows=rows,
            summary=summary,
            comparison=comparison,
            pooled=pooled,
        )
        stage.rename(output)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pulses-per-seed", type=int, default=DEFAULT_MC_PULSES)
    parser.add_argument("--seed-count", type=int, default=len(DEFAULT_SEEDS))
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--raw-input",
        type=Path,
        help="Regenerate derived artifacts from an existing raw_runs.csv.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.pulses_per_seed <= 0:
        raise ValueError("--pulses-per-seed must be positive")
    if not 1 <= args.seed_count <= len(DEFAULT_SEEDS):
        raise ValueError(f"--seed-count must be in [1, {len(DEFAULT_SEEDS)}]")
    if args.raw_input is not None:
        with args.raw_input.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        if not rows:
            raise ValueError("--raw-input must contain at least one run")
        seeds = tuple(int(row["seed"]) for row in rows)
        mc_pulses = int(rows[0]["pulses"])
        if any(int(row["pulses"]) != mc_pulses for row in rows):
            raise ValueError("--raw-input runs must use a common pulse count")
    else:
        seeds = tuple(DEFAULT_SEEDS[: args.seed_count])
        mc_pulses = args.pulses_per_seed
        rows = run_repetitions(pulses=mc_pulses, seeds=seeds)
    publish(
        output=args.output,
        rows=rows,
        mc_pulses=mc_pulses,
        seeds=seeds,
    )
    print(f"published {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
