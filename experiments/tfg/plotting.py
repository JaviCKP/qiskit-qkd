"""Small publication-format plots shared by TFG experiments."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any


def save_experiment_figure(
    rows: Sequence[Mapping[str, Any]],
    *,
    svg_path: Path,
    png_path: Path,
) -> None:
    """Save an observable overview in SVG and PNG without interpretation."""

    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as exc:
        raise RuntimeError(
            "plotting requires the locked plot extra; run `uv sync --locked "
            "--extra plot` in the frozen environment"
        ) from exc

    labels = [
        f"{row['case_label']}\nr{row['repetition']} s{row['seed']}" for row in rows
    ]
    qber = [row.get("qber_value") for row in rows]
    detection = [
        row["detected"] / row["pulses"] if row.get("pulses") else None
        for row in rows
    ]
    positions = list(range(len(rows)))
    with plt.rc_context(
        {
            "figure.figsize": (max(6.4, len(rows) * 1.25), 6.0),
            "font.size": 9,
            "svg.hashsalt": "qiskit-qkd-tfg",
        }
    ):
        figure, axes = plt.subplots(2, 1, sharex=True, constrained_layout=True)
        for axis, values, title in (
            (axes[0], qber, "QBER autoritativa observable"),
            (axes[1], detection, "Fracción de detección (detectados/pulsos)"),
        ):
            finite = [
                (position, float(value))
                for position, value in zip(positions, values, strict=True)
                if isinstance(value, int | float) and not isinstance(value, bool)
            ]
            if finite:
                axis.plot(
                    [item[0] for item in finite],
                    [item[1] for item in finite],
                    marker="o",
                    linestyle="none",
                )
            else:
                axis.text(0.5, 0.5, "Sin valores definidos", ha="center", va="center")
            axis.set_ylabel(title)
            axis.set_ylim(-0.05, 1.05)
            axis.grid(alpha=0.25)
        axes[1].set_xticks(positions, labels, rotation=30, ha="right")
        figure.suptitle("Ejecuciones del experimento (sin interpretación científica)")
        figure.savefig(
            svg_path,
            format="svg",
            metadata={"Date": None, "Creator": "qiskit-qkd TFG runner"},
        )
        figure.savefig(
            png_path,
            format="png",
            dpi=180,
            metadata={"Software": "qiskit-qkd TFG runner"},
        )
        plt.close(figure)


__all__ = ["save_experiment_figure"]
