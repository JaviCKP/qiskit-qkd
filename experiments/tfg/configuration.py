"""Single source of truth for TFG experiment defaults."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from qiskit_qkd import (
    ChannelConfig,
    DetectorConfig,
    E91Config,
    PostProcessingConfig,
    ProtocolConfig,
    Scenario,
    SourceConfig,
)

TFG_ROOT = Path(__file__).resolve().parent
DEFAULT_OUTPUT_ROOT = TFG_ROOT / "outputs"

# Repetition i always uses seed DEFAULT_SEEDS[i] at every paired sweep point.
DEFAULT_SEEDS = (
    104729,
    130363,
    155921,
    181081,
    206369,
    231479,
    256739,
    281921,
    307163,
    332417,
    357671,
    382913,
    408149,
    433399,
    458647,
    483883,
    509123,
    534367,
    559607,
    584861,
)
DEFAULT_REPETITIONS = len(DEFAULT_SEEDS)
DEFAULT_SAMPLE_SIZES = (256, 1_024, 4_096)
DEFAULT_CONFIDENCE_LEVEL = 0.95
DEFAULT_RUN_NAME_FORMAT = "{experiment_id}_{timestamp_utc}"
DEFAULT_ARTIFACT_NAME_FORMAT = "{experiment_id}{suffix}"


def base_bb84_scenario() -> Scenario:
    """Return the canonical baseline for BB84 experiments."""

    return Scenario(
        pulses=DEFAULT_SAMPLE_SIZES[1],
        clock_rate_hz=1_000_000.0,
        seed=DEFAULT_SEEDS[0],
        protocol=ProtocolConfig(name="bb84"),
        source=SourceConfig(kind="ideal_single_photon"),
        channel=ChannelConfig(kind="ideal"),
        detector=DetectorConfig(kind="ideal", efficiency=1.0),
        post_processing=PostProcessingConfig(
            qber_abort_threshold=0.11,
            qber_sample_fraction=0.0,
            error_correction_efficiency=1.16,
        ),
        event_sample_size=0,
    )


def base_e91_scenario() -> Scenario:
    """Return the canonical baseline for E91 experiments."""

    return Scenario(
        pulses=DEFAULT_SAMPLE_SIZES[1],
        clock_rate_hz=1_000_000.0,
        seed=DEFAULT_SEEDS[0],
        protocol=ProtocolConfig(name="e91"),
        source=SourceConfig(kind="entangled_pair", emission_probability=1.0),
        channel=ChannelConfig(kind="ideal"),
        detector=DetectorConfig(kind="threshold", efficiency=1.0),
        post_processing=PostProcessingConfig(qber_abort_threshold=None),
        e91=E91Config(),
        event_sample_size=0,
    )


@dataclass(frozen=True, slots=True)
class TFGExperimentConfig:
    """Validated execution, naming, statistics, and baseline configuration."""

    seeds: tuple[int, ...] = DEFAULT_SEEDS
    repetitions: int = DEFAULT_REPETITIONS
    sample_sizes: tuple[int, ...] = DEFAULT_SAMPLE_SIZES
    output_root: Path = DEFAULT_OUTPUT_ROOT
    run_name_format: str = DEFAULT_RUN_NAME_FORMAT
    artifact_name_format: str = DEFAULT_ARTIFACT_NAME_FORMAT
    confidence_level: float = DEFAULT_CONFIDENCE_LEVEL
    bb84: Scenario = field(default_factory=base_bb84_scenario)
    e91: Scenario = field(default_factory=base_e91_scenario)
    diagnostic_view: bool = False

    def __post_init__(self) -> None:
        seeds = tuple(self.seeds)
        sizes = tuple(self.sample_sizes)
        if not seeds or any(
            isinstance(seed, bool) or not isinstance(seed, int) or seed < 0
            for seed in seeds
        ):
            raise ValueError("seeds must contain non-negative integers")
        if len(set(seeds)) != len(seeds):
            raise ValueError("seeds must be unique")
        if (
            isinstance(self.repetitions, bool)
            or not isinstance(self.repetitions, int)
            or not 0 < self.repetitions <= len(seeds)
        ):
            raise ValueError(
                "repetitions must be a positive integer no greater than the "
                f"number of seeds ({len(seeds)})"
            )
        if not sizes or any(
            isinstance(size, bool) or not isinstance(size, int) or size <= 0
            for size in sizes
        ):
            raise ValueError("sample_sizes must contain positive integers")
        level = self.confidence_level
        if (
            isinstance(level, bool)
            or not isinstance(level, int | float)
            or not math.isfinite(float(level))
            or not 0.0 < float(level) < 1.0
        ):
            raise ValueError("confidence_level must be finite and between 0 and 1")
        if not isinstance(self.run_name_format, str) or not self.run_name_format:
            raise ValueError("run_name_format must be a non-empty string")
        if (
            not isinstance(self.artifact_name_format, str)
            or not self.artifact_name_format
        ):
            raise ValueError("artifact_name_format must be a non-empty string")
        if not isinstance(self.bb84, Scenario) or self.bb84.protocol.name != "bb84":
            raise ValueError("bb84 must be a BB84 Scenario")
        if not isinstance(self.e91, Scenario) or self.e91.protocol.name != "e91":
            raise ValueError("e91 must be an E91 Scenario")
        if not isinstance(self.diagnostic_view, bool):
            raise TypeError("diagnostic_view must be a bool")
        object.__setattr__(self, "seeds", seeds)
        object.__setattr__(self, "sample_sizes", sizes)
        object.__setattr__(self, "output_root", Path(self.output_root))
        object.__setattr__(self, "confidence_level", float(level))

    @property
    def repetition_seeds(self) -> tuple[int, ...]:
        """Seeds used at every case or sweep point, in pairing order."""

        return self.seeds[: self.repetitions]

    def to_dict(self) -> dict[str, Any]:
        """Return the complete configuration saved beside each experiment."""

        return {
            "seeds": list(self.seeds),
            "repetitions": self.repetitions,
            "repetition_seeds": list(self.repetition_seeds),
            "sample_sizes": list(self.sample_sizes),
            "output_root": str(self.output_root.resolve()),
            "run_name_format": self.run_name_format,
            "artifact_name_format": self.artifact_name_format,
            "confidence_level": self.confidence_level,
            "diagnostic_view": self.diagnostic_view,
            "base_bb84": self.bb84.to_dict(),
            "base_e91": self.e91.to_dict(),
        }


DEFAULT_CONFIG = TFGExperimentConfig()


__all__ = [
    "DEFAULT_ARTIFACT_NAME_FORMAT",
    "DEFAULT_CONFIDENCE_LEVEL",
    "DEFAULT_CONFIG",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_REPETITIONS",
    "DEFAULT_RUN_NAME_FORMAT",
    "DEFAULT_SAMPLE_SIZES",
    "DEFAULT_SEEDS",
    "TFGExperimentConfig",
    "base_bb84_scenario",
    "base_e91_scenario",
]
