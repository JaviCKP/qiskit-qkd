"""Publication figures for the exploratory TFG campaign."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

FIGURE_NAMES = {
    "exp11_distancia_ruido": "11_distance_dark_counts",
    "exp12_ventana_jitter": "12_timing_window_jitter",
    "exp13_memoria_detector": "13_detector_memory",
    "exp14_qber_misma_causas": "14_same_qber_different_causes",
    "exp15_mu_distancia_pns": "15_decoy_mu_distance",
    "exp16_e91_transicion_ruido": "16_e91_noise_transition",
}


def _matplotlib() -> tuple[Any, Any]:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as exc:
        raise RuntimeError(
            "the exploratory campaign requires the locked plot extra"
        ) from exc
    return matplotlib, plt


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    numeric = float(value)
    return numeric if math.isfinite(numeric) else None


def _error_extent(center: float, bound: float, *, lower: bool) -> float:
    """Return a non-negative CI extent, tolerating only float round-off."""

    extent = center - bound if lower else bound - center
    tolerance = 1e-12 * max(1.0, abs(center), abs(bound))
    if extent < -tolerance:
        direction = "lower" if lower else "upper"
        raise ValueError(
            f"{direction} confidence bound {bound!r} is inconsistent with "
            f"estimate {center!r}"
        )
    return max(0.0, extent)


def _grid(
    rows: Sequence[Mapping[str, Any]],
    *,
    x_key: str,
    y_key: str,
    z_key: str,
) -> tuple[list[float], list[float], list[list[float]]]:
    xs = sorted({float(row[x_key]) for row in rows})
    ys = sorted({float(row[y_key]) for row in rows})
    lookup = {
        (float(row[x_key]), float(row[y_key])): _finite(row.get(z_key))
        for row in rows
    }
    matrix = [
        [
            math.nan if lookup.get((x_value, y_value)) is None else lookup[x_value, y_value]
            for x_value in xs
        ]
        for y_value in ys
    ]
    return xs, ys, matrix


def _heatmap(
    figure: Any,
    axis: Any,
    rows: Sequence[Mapping[str, Any]],
    *,
    x_key: str,
    y_key: str,
    z_key: str,
    title: str,
    x_label: str,
    y_label: str,
    color_label: str,
    scale: float = 1.0,
    cmap: str = "viridis",
) -> None:
    xs, ys, matrix = _grid(rows, x_key=x_key, y_key=y_key, z_key=z_key)
    scaled = [
        [value * scale if math.isfinite(value) else value for value in line]
        for line in matrix
    ]
    image = axis.imshow(scaled, origin="lower", aspect="auto", cmap=cmap)
    axis.set_xticks(range(len(xs)), [f"{value:g}" for value in xs])
    axis.set_yticks(range(len(ys)), [f"{value:g}" for value in ys])
    axis.set_xlabel(x_label)
    axis.set_ylabel(y_label)
    axis.set_title(title)
    colorbar = figure.colorbar(image, ax=axis, shrink=0.86)
    colorbar.set_label(color_label)
    for y_index, line in enumerate(scaled):
        for x_index, value in enumerate(line):
            if math.isfinite(value):
                text = f"{value:.2f}" if abs(value) < 100 else f"{value:.0f}"
                red, green, blue, _ = image.cmap(image.norm(value))
                luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
                text_color = "black" if luminance > 0.55 else "white"
            else:
                text = "s/d"
                text_color = "black"
            axis.text(
                x_index,
                y_index,
                text,
                ha="center",
                va="center",
                fontsize=7,
                color=text_color,
            )


def _plot_distance_dark(rows: Sequence[Mapping[str, Any]], plt: Any) -> Any:
    figure, axes = plt.subplots(1, 2, figsize=(11.4, 4.8), constrained_layout=True)
    _heatmap(
        figure,
        axes[0],
        rows,
        x_key="distance_km",
        y_key="dark_count_rate_hz",
        z_key="qber_estimate",
        title="QBER agrupada",
        x_label="Distancia (km)",
        y_label="Tasa de cuentas oscuras (Hz)",
        color_label="QBER (%)",
        scale=100.0,
        cmap="magma",
    )
    _heatmap(
        figure,
        axes[1],
        rows,
        x_key="distance_km",
        y_key="dark_count_rate_hz",
        z_key="gain_estimate",
        title="Ganancia de detección",
        x_label="Distancia (km)",
        y_label="Tasa de cuentas oscuras (Hz)",
        color_label="Ganancia (%)",
        scale=100.0,
    )
    figure.suptitle("Región operativa de BB84 frente a distancia y ruido oscuro")
    return figure


def _plot_timing(rows: Sequence[Mapping[str, Any]], plt: Any) -> Any:
    figure, axes = plt.subplots(1, 3, figsize=(14.2, 4.7), constrained_layout=True)
    specs = (
        (
            "timing_acceptance_estimate",
            "Aceptación temporal",
            "Aceptación (%)",
            100.0,
            "viridis",
        ),
        ("qber_estimate", "QBER agrupada", "QBER (%)", 100.0, "magma"),
        (
            "rate_estimate_bps_estimate",
            "Tasa diagnóstica",
            "Tasa (kbit/s)",
            1e-3,
            "cividis",
        ),
    )
    for axis, (key, title, label, scale, cmap) in zip(axes, specs, strict=True):
        _heatmap(
            figure,
            axis,
            rows,
            x_key="gate_width_ns",
            y_key="jitter_ns",
            z_key=key,
            title=title,
            x_label="Ventana (ns)",
            y_label="Jitter σ (ns)",
            color_label=label,
            scale=scale,
            cmap=cmap,
        )
    figure.suptitle("Compromiso entre sincronización, ruido y tasa")
    return figure


def _line_with_ci(
    axis: Any,
    rows: Sequence[Mapping[str, Any]],
    *,
    x_key: str,
    mean_key: str,
    lower_key: str,
    upper_key: str,
    label: str,
    scale: float = 1.0,
) -> None:
    ordered = sorted(rows, key=lambda row: float(row[x_key]))
    finite = [row for row in ordered if _finite(row.get(mean_key)) is not None]
    if not finite:
        return
    x_values = [float(row[x_key]) for row in finite]
    raw_means = [float(row[mean_key]) for row in finite]
    means = [value * scale for value in raw_means]
    lowers = [
        _error_extent(
            raw_means[index],
            float(row.get(lower_key, row[mean_key])),
            lower=True,
        )
        * scale
        if _finite(row.get(lower_key)) is not None
        else 0.0
        for index, row in enumerate(finite)
    ]
    uppers = [
        _error_extent(
            raw_means[index],
            float(row.get(upper_key, row[mean_key])),
            lower=False,
        )
        * scale
        if _finite(row.get(upper_key)) is not None
        else 0.0
        for index, row in enumerate(finite)
    ]
    axis.errorbar(
        x_values,
        means,
        yerr=[lowers, uppers],
        marker="o",
        capsize=2.5,
        linewidth=1.4,
        label=label,
    )


def _plot_detector_memory(rows: Sequence[Mapping[str, Any]], plt: Any) -> Any:
    figure, axes = plt.subplots(2, 2, figsize=(11.4, 8.0), constrained_layout=True)
    discovered_conditions = []
    for row in rows:
        condition = str(row["condition"])
        if condition not in discovered_conditions:
            discovered_conditions.append(condition)
    preferred_order = ("sin_memoria", "postpulso", "tiempo_muerto", "combinado")
    conditions = [condition for condition in preferred_order if condition in discovered_conditions]
    conditions.extend(
        sorted(condition for condition in discovered_conditions if condition not in conditions)
    )
    labels = {
        "sin_memoria": "sin memoria",
        "postpulso": "postpulso",
        "tiempo_muerto": "tiempo muerto",
        "combinado": "combinado",
    }
    specs = (
        (axes[0, 0], "detected_rate_hz_estimate", "Clics detectados (kHz)", 1e-3),
        (axes[0, 1], "qber_estimate", "QBER (%)", 100.0),
        (axes[1, 0], "dead_time_fraction_estimate", "Descartes por tiempo muerto (%)", 100.0),
        (axes[1, 1], "afterpulse_fraction_estimate", "Postpulsos por pulso (%)", 100.0),
    )
    for condition in conditions:
        selected = [row for row in rows if row["condition"] == condition]
        for axis, metric, y_label, scale in specs:
            _line_with_ci(
                axis,
                selected,
                x_key="clock_rate_mhz",
                mean_key=metric,
                lower_key=metric.replace("_estimate", "_ci_lower"),
                upper_key=metric.replace("_estimate", "_ci_upper"),
                label=labels.get(condition, condition),
                scale=scale,
            )
            axis.set_xlabel("Frecuencia de reloj (MHz)")
            axis.set_ylabel(y_label)
            axis.grid(alpha=0.25)
    axes[0, 0].legend(loc="best", fontsize=8)
    figure.suptitle("Interacción entre frecuencia y memoria del detector")
    return figure


def _plot_same_qber(rows: Sequence[Mapping[str, Any]], plt: Any) -> Any:
    preferred_order = (
        "ideal",
        "preparacion",
        "eve",
        "lectura",
        "despolarizacion",
        "rotacion_rz",
    )
    by_cause = {str(row["cause"]): row for row in rows}
    ordered = [by_cause[cause] for cause in preferred_order if cause in by_cause]
    ordered.extend(
        row for row in rows if str(row["cause"]) not in preferred_order
    )
    labels = [str(row["cause_label"]) for row in ordered]
    positions = list(range(len(ordered)))
    figure, axes = plt.subplots(1, 2, figsize=(12.2, 4.9), constrained_layout=True)
    width = 0.24
    for offset, key, label, color in (
        (-width, "qber_estimate", "agregada", "#335c81"),
        (0.0, "qber_z_estimate", "base Z", "#2a9d8f"),
        (width, "qber_x_estimate", "base X", "#e76f51"),
    ):
        values = [
            math.nan if _finite(row.get(key)) is None else 100.0 * float(row[key])
            for row in ordered
        ]
        lower_key = key.replace("_estimate", "_ci_lower")
        upper_key = key.replace("_estimate", "_ci_upper")
        lower_errors = [
            0.0
            if not math.isfinite(value) or _finite(row.get(lower_key)) is None
            else max(0.0, value - 100.0 * float(row[lower_key]))
            for row, value in zip(ordered, values, strict=True)
        ]
        upper_errors = [
            0.0
            if not math.isfinite(value) or _finite(row.get(upper_key)) is None
            else max(0.0, 100.0 * float(row[upper_key]) - value)
            for row, value in zip(ordered, values, strict=True)
        ]
        axes[0].bar(
            [position + offset for position in positions],
            values,
            width=width,
            label=label,
            color=color,
            yerr=[lower_errors, upper_errors],
            error_kw={"capsize": 2, "elinewidth": 0.9},
        )
    axes[0].axhline(10.0, color="black", linestyle="--", linewidth=1, label="objetivo 10 %")
    axes[0].set_ylabel("QBER (%)")
    axes[0].set_xticks(positions, labels, rotation=25, ha="right")
    axes[0].set_title("Una misma QBER agregada oculta estructuras distintas")
    axes[0].legend(fontsize=8)
    axes[0].grid(axis="y", alpha=0.25)

    eve_values = [
        100.0 * float(row.get("eve_information_estimate_estimate", 0.0) or 0.0)
        for row in ordered
    ]
    eve_lower = [
        max(
            0.0,
            value
            - 100.0
            * float(row.get("eve_information_estimate_ci_lower", value / 100.0)),
        )
        for row, value in zip(ordered, eve_values, strict=True)
    ]
    eve_upper = [
        max(
            0.0,
            100.0
            * float(row.get("eve_information_estimate_ci_upper", value / 100.0))
            - value,
        )
        for row, value in zip(ordered, eve_values, strict=True)
    ]
    axes[1].bar(
        positions,
        eve_values,
        color="#7b2cbf",
        yerr=[eve_lower, eve_upper],
        error_kw={"capsize": 2, "elinewidth": 0.9},
    )
    axes[1].set_ylabel("Información diagnóstica de Eve (%)")
    axes[1].set_xticks(positions, labels, rotation=25, ha="right")
    axes[1].set_title("Información interna, no observable directamente")
    axes[1].grid(axis="y", alpha=0.25)
    figure.suptitle("Mismo QBER, mecanismos físicos diferentes")
    return figure


def _plot_decoy(rows: Sequence[Mapping[str, Any]], plt: Any) -> Any:
    figure, axes = plt.subplots(1, 3, figsize=(14.6, 4.8), constrained_layout=True)
    attacks = ("sin_eve", "pns_bloqueo_05")
    titles = ("Sin Eve", "PNS con bloqueo monofotónico 0,5")
    for axis, attack, title in zip(axes[:2], attacks, titles, strict=True):
        selected = [row for row in rows if row["attack"] == attack]
        _heatmap(
            figure,
            axis,
            selected,
            x_key="signal_mu",
            y_key="distance_km",
            z_key="decoy_rate_bps_estimate",
            title=title,
            x_label="Intensidad de señal μ",
            y_label="Distancia (km)",
            color_label="Tasa diagnóstica (kbit/s)",
            scale=1e-3,
            cmap="cividis",
        )
    baseline = [
        row
        for row in rows
        if row["attack"] == "sin_eve" and float(row["distance_km"]) == 0.0
    ]
    baseline.sort(key=lambda row: float(row["signal_mu"]))
    axes[2].plot(
        [float(row["signal_mu"]) for row in baseline],
        [100.0 * float(row["multi_photon_fraction_estimate"]) for row in baseline],
        marker="o",
        label="simulación",
    )
    mus = [float(row["signal_mu"]) for row in baseline]
    axes[2].plot(
        mus,
        [100.0 * (1.0 - math.exp(-mu) * (1.0 + mu)) for mu in mus],
        linestyle="--",
        color="black",
        label="Poisson",
    )
    axes[2].set_xlabel("Intensidad de señal μ")
    axes[2].set_ylabel("Pulsos multifotónicos (%)")
    axes[2].set_title("Coste multifotónico de aumentar μ")
    axes[2].grid(alpha=0.25)
    axes[2].legend()
    figure.suptitle("Estados señuelo: intensidad, distancia y ataque PNS")
    return figure


def _plot_e91(rows: Sequence[Mapping[str, Any]], plt: Any) -> Any:
    ordered = sorted(rows, key=lambda row: float(row["depolarizing_probability"]))
    probabilities = [float(row["depolarizing_probability"]) for row in ordered]
    figure, axes = plt.subplots(1, 2, figsize=(11.6, 4.8), constrained_layout=True)
    _line_with_ci(
        axes[0],
        ordered,
        x_key="depolarizing_probability",
        mean_key="chsh_s_estimate",
        lower_key="chsh_s_ci_lower",
        upper_key="chsh_s_ci_upper",
        label="simulación",
    )
    axes[0].plot(
        probabilities,
        [2.0 * math.sqrt(2.0) * (1.0 - value) for value in probabilities],
        linestyle="--",
        color="black",
        label="modelo analítico",
    )
    axes[0].axhline(2.0, color="#d62828", linestyle=":", label="límite S=2")
    axes[0].set_xlabel("Probabilidad de despolarización")
    axes[0].set_ylabel("Parámetro CHSH S")
    axes[0].set_title("Degradación de CHSH")
    axes[0].grid(alpha=0.25)
    axes[0].legend()

    qber = [100.0 * float(row["qber_estimate"]) for row in ordered]
    low = [100.0 * float(row["qber_ci_lower"]) for row in ordered]
    high = [100.0 * float(row["qber_ci_upper"]) for row in ordered]
    axes[1].errorbar(
        probabilities,
        qber,
        yerr=[
            [mean - lower for mean, lower in zip(qber, low, strict=True)],
            [upper - mean for mean, upper in zip(qber, high, strict=True)],
        ],
        marker="o",
        capsize=3,
        label="simulación",
    )
    axes[1].plot(
        probabilities,
        [50.0 * value for value in probabilities],
        linestyle="--",
        color="black",
        label="QBER=p/2",
    )
    axes[1].set_xlabel("Probabilidad de despolarización")
    axes[1].set_ylabel("QBER de clave (%)")
    axes[1].set_title("Error de las rondas de clave")
    axes[1].grid(alpha=0.25)
    axes[1].legend()
    figure.suptitle("Transición de E91 bajo ruido despolarizante")
    return figure


def save_exploratory_figure(
    experiment_id: str,
    rows: Sequence[Mapping[str, Any]],
    directory: Path,
) -> tuple[Path, Path]:
    """Save the figure for one exploratory family in SVG and PNG."""

    _, plt = _matplotlib()
    dispatch = {
        "exp11_distancia_ruido": _plot_distance_dark,
        "exp12_ventana_jitter": _plot_timing,
        "exp13_memoria_detector": _plot_detector_memory,
        "exp14_qber_misma_causas": _plot_same_qber,
        "exp15_mu_distancia_pns": _plot_decoy,
        "exp16_e91_transicion_ruido": _plot_e91,
    }
    if experiment_id not in dispatch:
        raise ValueError(f"no exploratory plot registered for {experiment_id!r}")
    directory.mkdir(parents=True, exist_ok=True)
    figure = dispatch[experiment_id](rows, plt)
    stem = FIGURE_NAMES[experiment_id]
    svg_path = directory / f"{stem}.svg"
    png_path = directory / f"{stem}.png"
    figure.savefig(svg_path, format="svg", metadata={"Date": None})
    figure.savefig(png_path, format="png", dpi=220)
    plt.close(figure)
    return svg_path, png_path


__all__ = ["FIGURE_NAMES", "save_exploratory_figure"]
