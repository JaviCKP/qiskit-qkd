from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest

from experiments.tfg.exploratory_campaign import (
    QUICK_PROFILE,
    CampaignProfile,
    _basis_qber,
    _pooled_summary,
    experiment_distance_dark_counts,
)
from experiments.tfg.exploratory_plotting import _error_extent


def test_profile_rejects_duplicate_seeds_and_non_positive_scales() -> None:
    with pytest.raises(ValueError, match="seeds must be unique"):
        replace(QUICK_PROFILE, seeds=(11, 11))
    with pytest.raises(ValueError, match="pulses must be positive"):
        replace(QUICK_PROFILE, pulses=0)
    with pytest.raises(ValueError, match="gate_widths_s must contain positive"):
        replace(QUICK_PROFILE, gate_widths_s=(0.0,))


def test_pooled_summary_uses_counts_and_preserves_zero_denominator() -> None:
    pooled = _pooled_summary(
        [
            {"errors": 1, "bits": 2},
            {"errors": 1, "bits": 8},
        ],
        numerator_key="errors",
        denominator_key="bits",
    )
    undefined = _pooled_summary(
        [{"errors": None, "bits": 0}],
        numerator_key="errors",
        denominator_key="bits",
    )

    assert pooled["numerator"] == 2
    assert pooled["denominator"] == 10
    assert pooled["estimate"] == pytest.approx(0.2)
    assert pooled["ci_lower"] < pooled["estimate"] < pooled["ci_upper"]
    assert undefined == {
        "numerator": 0,
        "denominator": 0,
        "estimate": None,
        "ci_lower": None,
        "ci_upper": None,
    }


def test_basis_qber_keeps_each_basis_separate_and_ignores_unsifted_events() -> None:
    events = [
        SimpleNamespace(sifted=True, error=False, alice_basis="Z"),
        SimpleNamespace(sifted=True, error=True, alice_basis="Z"),
        SimpleNamespace(sifted=True, error=True, alice_basis="X"),
        SimpleNamespace(sifted=False, error=True, alice_basis="X"),
    ]

    by_basis = _basis_qber(events)

    assert by_basis["Z"] == {"errors": 1, "bits": 2, "qber": 0.5}
    assert by_basis["X"] == {"errors": 1, "bits": 1, "qber": 1.0}


def test_error_extent_clamps_round_off_but_rejects_invalid_intervals() -> None:
    assert _error_extent(1.0, 1.0 + 1e-15, lower=True) == 0.0
    assert _error_extent(1.0, 1.0 - 1e-15, lower=False) == 0.0

    with pytest.raises(ValueError, match="lower confidence bound"):
        _error_extent(1.0, 1.1, lower=True)
    with pytest.raises(ValueError, match="upper confidence bound"):
        _error_extent(1.0, 0.9, lower=False)


def test_distance_dark_count_family_runs_one_real_minimal_scenario() -> None:
    profile = CampaignProfile(
        name="unit",
        seeds=(17,),
        pulses=32,
        detailed_pulses=32,
        decoy_pulses=64,
        distance_km=(0.0,),
        dark_count_rates_hz=(0.0,),
        gate_widths_s=(1e-9,),
        jitters_s=(0.0,),
        clock_rates_hz=(1_000_000.0,),
        signal_intensities=(0.5,),
        decoy_distances_km=(0.0,),
        e91_noise_probabilities=(0.0,),
    )

    result = experiment_distance_dark_counts(profile)

    assert result.experiment_id == "exp11_distancia_ruido"
    assert len(result.raw_rows) == 1
    row = result.raw_rows[0]
    assert row["distance_km"] == 0.0
    assert row["dark_count_rate_hz"] == 0.0
    assert row["pulses"] == 32
    assert row["transmitted"] == 32
    assert 0 < row["detected"] <= row["transmitted"]
    assert row["dead_time_discards"] == 0
    assert row["afterpulse_clicks"] == 0
