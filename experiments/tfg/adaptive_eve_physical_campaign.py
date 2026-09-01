"""Compare adaptive EVE in ideal and lossy, dark-count-limited BB84 links.

The study trains a separate tabular policy in each declared environment,
freezes both artifacts, and evaluates each policy against paired baselines.
A no-attack dark-count sweep is included to distinguish receiver noise from
the behavior selected by EVE.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import shutil
import sys
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from experiments.tfg.adaptive_eve_campaign import (
    CONFIDENCE_LEVEL,
    SCENARIO_SEED,
    AdaptiveCampaignProfile,
    _git_state,
    run_campaign,
)
from qiskit_qkd import (
    ChannelConfig,
    DetectorConfig,
    PostProcessingConfig,
    Scenario,
    SourceConfig,
    t_interval,
)
from qiskit_qkd.adaptive import derive_labeled_seed
from qiskit_qkd.backends import backend_from_scenario
from qiskit_qkd.protocols import BB84Protocol

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT_DIR = REPO_ROOT / "artifacts" / "tfg_adaptive_eve_physical"
FIBER_DISTANCE_KM = 20.0
FIBER_ATTENUATION_DB_KM = 0.2
DETECTOR_EFFICIENCY = 0.25
DARK_COUNT_RATE_HZ = 500_000.0
GATE_WIDTH_S = 10e-9
DARK_SWEEP_RATES_HZ = (0.0, 100_000.0, 500_000.0, 1_000_000.0)
DARK_SWEEP_EPISODES = 50
DARK_SWEEP_SEED = 17_011

QUICK_PHYSICAL_PROFILE = AdaptiveCampaignProfile(
    name="quick-physical",
    pulses=64,
    training_episodes=3,
    evaluation_episodes=2,
    blocks_per_episode=2,
)
THESIS_PHYSICAL_PROFILE = AdaptiveCampaignProfile(
    name="thesis-physical",
    pulses=4_096,
    training_episodes=100,
    evaluation_episodes=50,
    blocks_per_episode=8,
)
PROFILES = {
    "quick": QUICK_PHYSICAL_PROFILE,
    "thesis": THESIS_PHYSICAL_PROFILE,
}


@dataclass(frozen=True, slots=True)
class DarkSweepPoint:
    dark_count_rate_hz: float
    dark_probability_per_gate: float
    episode_count: int
    gain_n: int
    gain_estimate: float | None
    gain_ci_lower: float | None
    gain_ci_upper: float | None
    public_qber_n: int
    public_qber_estimate: float | None
    public_qber_ci_lower: float | None
    public_qber_ci_upper: float | None
    abort_fraction_n: int
    abort_fraction_estimate: float | None
    abort_fraction_ci_lower: float | None
    abort_fraction_ci_upper: float | None


def ideal_scenario(profile: AdaptiveCampaignProfile) -> Scenario:
    """Return the high-sample ideal reference used in the comparison."""

    return Scenario(
        pulses=profile.pulses,
        clock_rate_hz=1_000_000.0,
        seed=SCENARIO_SEED,
        source=SourceConfig(kind="weak_coherent", mean_photon_number=0.8),
        post_processing=PostProcessingConfig(
            qber_abort_threshold=0.11,
            qber_sample_fraction=0.50,
        ),
    )


def fiber_dark_scenario(
    profile: AdaptiveCampaignProfile,
    *,
    dark_count_rate_hz: float = DARK_COUNT_RATE_HZ,
) -> Scenario:
    """Return the 20 km fiber scenario with one effective threshold detector."""

    rate = _finite_non_negative("dark_count_rate_hz", dark_count_rate_hz)
    return Scenario(
        pulses=profile.pulses,
        clock_rate_hz=1_000_000.0,
        seed=SCENARIO_SEED,
        source=SourceConfig(kind="weak_coherent", mean_photon_number=0.8),
        channel=ChannelConfig(
            kind="fiber",
            distance_km=FIBER_DISTANCE_KM,
            attenuation_db_km=FIBER_ATTENUATION_DB_KM,
        ),
        detector=DetectorConfig(
            kind="threshold",
            efficiency=DETECTOR_EFFICIENCY,
            dark_count_rate_hz=rate,
            gate_width_s=GATE_WIDTH_S,
        ),
        post_processing=PostProcessingConfig(
            qber_abort_threshold=0.11,
            qber_sample_fraction=0.50,
        ),
    )


def _finite_non_negative(name: str, value: int | float) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"{name} must be a number")
    number = float(value)
    if not math.isfinite(number) or number < 0.0:
        raise ValueError(f"{name} must be finite and non-negative")
    return number


def _positive_int(name: str, value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


def _dark_rates(values: Sequence[int | float]) -> tuple[float, ...]:
    if isinstance(values, str | bytes) or not isinstance(values, Sequence):
        raise TypeError("dark_count_rates_hz must be a sequence")
    rates = tuple(
        _finite_non_negative(f"dark_count_rates_hz[{index}]", value)
        for index, value in enumerate(values)
    )
    if not rates:
        raise ValueError("dark_count_rates_hz must not be empty")
    if len(set(rates)) != len(rates):
        raise ValueError("dark_count_rates_hz must contain unique values")
    if rates != tuple(sorted(rates)):
        raise ValueError("dark_count_rates_hz must be sorted in ascending order")
    return rates


def _summary(values: Sequence[float]) -> dict[str, int | float | None]:
    if not values:
        return {"n": 0, "estimate": None, "ci_lower": None, "ci_upper": None}
    interval = t_interval(values, level=CONFIDENCE_LEVEL)
    return {
        "n": len(values),
        "estimate": math.fsum(values) / len(values),
        "ci_lower": interval.lower,
        "ci_upper": interval.upper,
    }


def _backend_for_scenario(scenario: Scenario):
    backend = backend_from_scenario(scenario)
    backend.max_circuits_per_job = 256
    backend.max_recorded_results = 0
    return backend


def _dark_count_sweep(
    profile: AdaptiveCampaignProfile,
    *,
    dark_count_rates_hz: Sequence[int | float],
    episodes: int,
) -> tuple[list[dict[str, Any]], list[DarkSweepPoint]]:
    rates = _dark_rates(dark_count_rates_hz)
    episode_count = _positive_int("dark_sweep_episodes", episodes)
    protocol = BB84Protocol()
    rows: list[dict[str, Any]] = []
    for rate in rates:
        scenario = fiber_dark_scenario(profile, dark_count_rate_hz=rate)
        probability = -math.expm1(-rate * scenario.detector.gate_width_s)
        for episode_index in range(episode_count):
            seed = derive_labeled_seed(
                DARK_SWEEP_SEED,
                "physical-study",
                "dark-count-sweep",
                f"episode:{episode_index}",
            )
            block_scenario = Scenario.from_dict(
                {**scenario.to_dict(), "seed": seed},
            )
            result = protocol.run(
                block_scenario,
                backend=_backend_for_scenario(block_scenario),
            )
            assessment = result.assessment
            public_qber = (
                assessment.qber_value
                if assessment.qber_method == "revealed_sample"
                else None
            )
            rows.append(
                {
                    "dark_count_rate_hz": rate,
                    "dark_probability_per_gate": probability,
                    "episode": episode_index,
                    "seed": seed,
                    "gain": result.metrics.gain,
                    "public_qber": public_qber,
                    "qber_sample_size": assessment.sample_size,
                    "public_abort": assessment.threshold_exceeded,
                    "detected": result.metrics.detected,
                    "sifted": result.metrics.sifted,
                }
            )
    summaries: list[DarkSweepPoint] = []
    for rate in rates:
        selected = [row for row in rows if row["dark_count_rate_hz"] == rate]
        gain = _summary([float(row["gain"]) for row in selected])
        qber = _summary(
            [
                float(row["public_qber"])
                for row in selected
                if row["public_qber"] is not None
            ]
        )
        abort = _summary(
            [1.0 if row["public_abort"] is True else 0.0 for row in selected]
        )
        summaries.append(
            DarkSweepPoint(
                dark_count_rate_hz=rate,
                dark_probability_per_gate=float(
                    selected[0]["dark_probability_per_gate"],
                ),
                episode_count=len(selected),
                gain_n=int(gain["n"]),
                gain_estimate=_optional_float(gain["estimate"]),
                gain_ci_lower=_optional_float(gain["ci_lower"]),
                gain_ci_upper=_optional_float(gain["ci_upper"]),
                public_qber_n=int(qber["n"]),
                public_qber_estimate=_optional_float(qber["estimate"]),
                public_qber_ci_lower=_optional_float(qber["ci_lower"]),
                public_qber_ci_upper=_optional_float(qber["ci_upper"]),
                abort_fraction_n=int(abort["n"]),
                abort_fraction_estimate=_optional_float(abort["estimate"]),
                abort_fraction_ci_lower=_optional_float(abort["ci_lower"]),
                abort_fraction_ci_upper=_optional_float(abort["ci_upper"]),
            )
        )
    return rows, summaries


def _optional_float(value: int | float | None) -> float | None:
    return None if value is None else float(value)


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    fieldnames = sorted({str(key) for row in rows for key in row})
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _write_json(path: Path, value: Mapping[str, Any]) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _rolling(values: Sequence[float], window: int) -> list[float]:
    return [
        math.fsum(values[max(0, index - window + 1) : index + 1])
        / min(window, index + 1)
        for index in range(len(values))
    ]


def _save_comparison_figure(
    *,
    ideal_trajectory: Sequence[Mapping[str, str]],
    physical_trajectory: Sequence[Mapping[str, str]],
    ideal_evaluation: Sequence[Mapping[str, Any]],
    physical_evaluation: Sequence[Mapping[str, Any]],
    dark_summary: Sequence[DarkSweepPoint],
    output_dir: Path,
) -> None:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as exc:
        raise RuntimeError("the physical campaign requires the locked plot extra") from exc

    plt.rcParams.update(
        {
            "font.size": 8.4,
            "axes.titlesize": 9.3,
            "axes.labelsize": 8.4,
            "legend.fontsize": 7.0,
            "figure.dpi": 140,
        }
    )
    figure, axes = plt.subplots(
        1,
        3,
        figsize=(12.5, 4.35),
        constrained_layout=True,
        gridspec_kw={"width_ratios": (1.02, 1.0, 1.18)},
    )

    for rows, label, color in (
        (ideal_trajectory, "ideal", "#174a7e"),
        (physical_trajectory, "fibra + detector", "#b24a3b"),
    ):
        episodes = [int(row["episode"]) for row in rows]
        rewards = [float(row["mean_reward_per_block"]) for row in rows]
        window = min(10, max(2, len(rewards) // 8))
        axes[0].plot(
            episodes,
            rewards,
            color=color,
            alpha=0.16,
            linewidth=0.7,
        )
        axes[0].plot(
            episodes,
            _rolling(rewards, window),
            color=color,
            linewidth=1.8,
            label=f"{label} ({window} ep.)",
        )
    axes[0].axhline(0.0, color="#555555", linewidth=0.7)
    axes[0].set(
        xlabel="Episodio de entrenamiento",
        ylabel="Recompensa media por bloque",
        title="Aprendizaje en ambos entornos",
    )
    axes[0].legend(loc="best")

    dark_x = [point.dark_probability_per_gate * 100.0 for point in dark_summary]
    qber = [100.0 * float(point.public_qber_estimate or 0.0) for point in dark_summary]
    qber_low = [
        100.0 * (float(point.public_qber_estimate or 0.0) - float(point.public_qber_ci_lower or 0.0))
        for point in dark_summary
    ]
    qber_high = [
        100.0 * (float(point.public_qber_ci_upper or 0.0) - float(point.public_qber_estimate or 0.0))
        for point in dark_summary
    ]
    gain = [100.0 * float(point.gain_estimate or 0.0) for point in dark_summary]
    gain_low = [
        100.0 * (float(point.gain_estimate or 0.0) - float(point.gain_ci_lower or 0.0))
        for point in dark_summary
    ]
    gain_high = [
        100.0 * (float(point.gain_ci_upper or 0.0) - float(point.gain_estimate or 0.0))
        for point in dark_summary
    ]
    qber_line = axes[1].errorbar(
        dark_x,
        qber,
        yerr=(qber_low, qber_high),
        marker="o",
        color="#b24a3b",
        capsize=2.5,
        linewidth=1.5,
        label="QBER pública",
    )
    gain_axis = axes[1].twinx()
    gain_line = gain_axis.errorbar(
        dark_x,
        gain,
        yerr=(gain_low, gain_high),
        marker="s",
        color="#2d7f5e",
        capsize=2.5,
        linewidth=1.5,
        label="ganancia",
    )
    axes[1].axvline(
        -math.expm1(-DARK_COUNT_RATE_HZ * GATE_WIDTH_S) * 100.0,
        color="#666666",
        linestyle="--",
        linewidth=0.9,
    )
    axes[1].set(
        xlabel="Probabilidad oscura por puerta (%)",
        ylabel="QBER pública (%)",
        title="Ruido del receptor sin Eve",
    )
    gain_axis.set_ylabel("Ganancia (%)", color="#2d7f5e")
    axes[1].legend(
        (qber_line, gain_line),
        ("QBER pública", "ganancia"),
        loc="upper left",
    )

    agent_order = [str(row["agent_id"]) for row in physical_evaluation]
    ideal_by_agent = {str(row["agent_id"]): row for row in ideal_evaluation}
    physical_by_agent = {
        str(row["agent_id"]): row for row in physical_evaluation
    }
    labels = {
        "adaptive_frozen": "Aprendida",
        "fixed:no_attack": "Sin ataque",
        "fixed:intercept_balanced": "Interceptar 15 %",
        "fixed:pns_full": "PNS completa",
        "random_uniform": "Aleatoria",
        "public_heuristic": "Heurística",
    }
    y = list(range(len(agent_order)))
    for offset, lookup, label, color, marker in (
        (-0.13, ideal_by_agent, "ideal", "#174a7e", "o"),
        (0.13, physical_by_agent, "fibra + detector", "#b24a3b", "s"),
    ):
        estimates = [
            float(lookup[agent]["mean_reward_per_block_estimate"])
            for agent in agent_order
        ]
        lower = [
            estimate
            - float(lookup[agent]["mean_reward_per_block_ci_lower"])
            for agent, estimate in zip(agent_order, estimates, strict=True)
        ]
        upper = [
            float(lookup[agent]["mean_reward_per_block_ci_upper"])
            - estimate
            for agent, estimate in zip(agent_order, estimates, strict=True)
        ]
        axes[2].errorbar(
            estimates,
            [value + offset for value in y],
            xerr=(lower, upper),
            marker=marker,
            linestyle="none",
            color=color,
            capsize=2.2,
            label=label,
        )
    axes[2].axvline(0.0, color="#555555", linewidth=0.7)
    axes[2].set_yticks(y, [labels.get(agent, agent) for agent in agent_order])
    axes[2].invert_yaxis()
    axes[2].set(
        xlabel="Recompensa media por bloque (IC 95 %)",
        title="Política congelada y líneas base",
    )
    axes[2].legend(loc="best")

    for axis in axes:
        axis.grid(True, alpha=0.20, linewidth=0.6)
    for extension in ("png", "svg"):
        figure.savefig(
            output_dir / f"adaptive_eve_physical_comparison.{extension}",
            dpi=220,
            bbox_inches="tight",
        )
    plt.close(figure)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run_physical_campaign(
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    *,
    profile: AdaptiveCampaignProfile = THESIS_PHYSICAL_PROFILE,
    dark_count_rates_hz: Sequence[int | float] = DARK_SWEEP_RATES_HZ,
    dark_sweep_episodes: int = DARK_SWEEP_EPISODES,
    allow_simulator_source_dirty: bool = False,
) -> dict[str, Any]:
    """Train, freeze, and compare policies in ideal and physical links."""

    if not isinstance(profile, AdaptiveCampaignProfile):
        raise TypeError("profile must be an AdaptiveCampaignProfile")
    rates = _dark_rates(dark_count_rates_hz)
    sweep_episodes = _positive_int("dark_sweep_episodes", dark_sweep_episodes)
    provenance = _git_state()
    if provenance["dirty"] and not allow_simulator_source_dirty:
        dirty_paths = provenance["dirty_paths"]
        preview = ", ".join(dirty_paths[:5])
        if len(dirty_paths) > 5:
            preview += f", and {len(dirty_paths) - 5} more"
        raise RuntimeError(
            "physical campaign requires a clean Git worktree; "
            f"found {len(dirty_paths)} changed path(s): {preview}. "
            "Commit or stash the changes, or pass --allow-source-dirty only "
            "for a non-final exploratory run."
        )
    destination = Path(output_dir)
    if destination.exists():
        raise FileExistsError(f"physical campaign output already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(
        tempfile.mkdtemp(prefix=f".{destination.name}-", dir=destination.parent),
    )
    ideal = ideal_scenario(profile)
    physical = fiber_dark_scenario(profile)
    try:
        ideal_result = run_campaign(
            stage / "ideal",
            profile=profile,
            scenario=ideal,
            allow_simulator_source_dirty=allow_simulator_source_dirty,
        )
        physical_result = run_campaign(
            stage / "fiber_dark",
            profile=profile,
            scenario=physical,
            allow_simulator_source_dirty=allow_simulator_source_dirty,
        )
        dark_rows, dark_summary = _dark_count_sweep(
            profile,
            dark_count_rates_hz=rates,
            episodes=sweep_episodes,
        )
        _write_csv(stage / "dark_count_sweep.csv", dark_rows)
        _write_csv(
            stage / "dark_count_summary.csv",
            [asdict(point) for point in dark_summary],
        )
        _save_comparison_figure(
            ideal_trajectory=_read_csv(stage / "ideal" / "training_trajectory.csv"),
            physical_trajectory=_read_csv(
                stage / "fiber_dark" / "training_trajectory.csv",
            ),
            ideal_evaluation=ideal_result["evaluation_summary"],
            physical_evaluation=physical_result["evaluation_summary"],
            dark_summary=dark_summary,
            output_dir=stage,
        )
        loss_db = FIBER_DISTANCE_KM * FIBER_ATTENUATION_DB_KM
        fiber_transmittance = 10.0 ** (-loss_db / 10.0)
        dark_probability = -math.expm1(-DARK_COUNT_RATE_HZ * GATE_WIDTH_S)
        signal_detection_probability = -math.expm1(
            -0.8 * fiber_transmittance * DETECTOR_EFFICIENCY,
        )
        result: dict[str, Any] = {
            "schema_version": 1,
            "profile": asdict(profile),
            "ideal_scenario": ideal.to_dict(),
            "fiber_dark_scenario": physical.to_dict(),
            "fiber_loss_db": loss_db,
            "fiber_transmittance": fiber_transmittance,
            "dark_probability_per_gate": dark_probability,
            "signal_detection_probability_without_dark_counts": (
                signal_detection_probability
            ),
            "ideal_policy_digest": ideal_result["policy_digest"],
            "fiber_dark_policy_digest": physical_result["policy_digest"],
            "ideal_evaluation_summary": ideal_result["evaluation_summary"],
            "fiber_dark_evaluation_summary": physical_result[
                "evaluation_summary"
            ],
            "ideal_paired_differences": ideal_result["paired_differences"],
            "fiber_dark_paired_differences": physical_result[
                "paired_differences"
            ],
            "ideal_policy_states": ideal_result["policy_states"],
            "fiber_dark_policy_states": physical_result["policy_states"],
            "dark_count_summary": [asdict(point) for point in dark_summary],
            "provenance": {
                **provenance,
                "command": [sys.executable, *sys.argv],
                "generator": str(Path(__file__).resolve()),
                "generator_sha256": _sha256(Path(__file__).resolve()),
            },
            "limitations": [
                "Each environment uses one predeclared training seed.",
                "The policies are environment-specific and are not transferred across signatures.",
                "The detector is one effective threshold device rather than a receiver-resolved model.",
                "The selected dark-count regime is a declared stress condition, not a claim about every commercial detector.",
                "Reward and EVE information remain simulator-only diagnostics.",
            ],
        }
        _write_json(stage / "comparison.json", result)
        files = sorted(
            path for path in stage.rglob("*") if path.is_file()
        )
        _write_json(
            stage / "manifest.json",
            {
                "schema_version": 1,
                "ideal_policy_digest": ideal_result["policy_digest"],
                "fiber_dark_policy_digest": physical_result["policy_digest"],
                "files": {
                    path.relative_to(stage).as_posix(): _sha256(path)
                    for path in files
                },
                "provenance": result["provenance"],
            },
        )
        os.replace(stage, destination)
        return result
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=sorted(PROFILES), default="thesis")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument(
        "--allow-source-dirty",
        action="store_true",
        help=(
            "allow a dirty worktree for an exploratory run and retain its "
            "changed paths in the manifests"
        ),
    )
    args = parser.parse_args(argv)
    result = run_physical_campaign(
        args.output_dir,
        profile=PROFILES[args.profile],
        allow_simulator_source_dirty=args.allow_source_dirty,
    )
    print(
        "Physical adaptive-EVE study published with policies "
        f"{result['ideal_policy_digest']} and "
        f"{result['fiber_dark_policy_digest']} in {args.output_dir}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "DARK_COUNT_RATE_HZ",
    "DARK_SWEEP_RATES_HZ",
    "DEFAULT_OUTPUT_DIR",
    "FIBER_ATTENUATION_DB_KM",
    "FIBER_DISTANCE_KM",
    "QUICK_PHYSICAL_PROFILE",
    "THESIS_PHYSICAL_PROFILE",
    "fiber_dark_scenario",
    "ideal_scenario",
    "run_physical_campaign",
]
