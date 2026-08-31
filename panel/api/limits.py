"""Configurable operational ceilings for the local panel API."""

from __future__ import annotations

import math
from dataclasses import dataclass, fields

_OPTIONAL_RESOURCE_LIMITS = frozenset(
    {
        "max_run_pulses",
        "max_total_pulse_events",
        "max_estimated_quantum_shots",
        "max_full_event_log_events",
    },
)


@dataclass(frozen=True, slots=True)
class OperationalLimits:
    """Resource ceilings applied synchronously before a job is submitted."""

    max_run_pulses: int | None = None
    max_axis_points: int = 4_096
    max_sweep_evaluations: int = 4_096
    max_total_pulse_events: int | None = None
    max_estimated_quantum_shots: int | None = None
    max_repeats: int = 128
    max_event_sample_size: int = 200
    max_full_event_log_events: int | None = None
    max_decoy_intensities: int = 32
    max_dynamic_schedules: int = 64
    max_e91_settings: int = 32
    max_protocol_basis_choices: int = 8
    max_time_points: int = 4_096
    max_mean_photon_number: float = 100.0
    max_sweep_payload_bytes: int = 50 * 1024 * 1024
    max_sweep_artifact_bytes: int = 64 * 1024 * 1024
    max_adaptive_eve_blocks: int = 128
    max_adaptive_eve_study_episodes: int = 512
    max_adaptive_eve_study_evaluations: int = 10_000
    max_adaptive_eve_study_policies: int = 16
    max_adaptive_eve_policy_states: int = 64
    max_adaptive_eve_policy_actions: int = 16
    max_adaptive_eve_policy_bytes: int = 8 * 1024 * 1024
    max_adaptive_eve_study_artifact_bytes: int = 64 * 1024 * 1024

    def __post_init__(self) -> None:
        for definition in fields(self):
            value = getattr(self, definition.name)
            if value is None and definition.name in _OPTIONAL_RESOURCE_LIMITS:
                continue
            if definition.name == "max_mean_photon_number":
                if (
                    isinstance(value, bool)
                    or not isinstance(value, int | float)
                    or not math.isfinite(float(value))
                    or value <= 0.0
                ):
                    raise ValueError(
                        "max_mean_photon_number must be a finite positive number, "
                        f"got {value!r}",
                    )
                continue
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ValueError(
                    f"{definition.name} must be a positive integer, got {value!r}",
                )


DEFAULT_OPERATIONAL_LIMITS = OperationalLimits()
