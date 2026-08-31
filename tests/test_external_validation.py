from __future__ import annotations

import math

import pytest

from experiments.tfg.external_validation.run_validation import (
    CLOCK_RATE_HZ,
    PUBLISHED,
    Y0_INTRINSIC,
    article_finite_estimate,
    build_scenario,
    effective_dark_rate_hz,
    expected_article_model,
    mean_t_interval,
)


def test_external_validation_scenario_preserves_reported_contract() -> None:
    scenario = build_scenario(pulses=105_000_000, seed=104729)

    assert scenario.clock_rate_hz == CLOCK_RATE_HZ
    assert scenario.channel.distance_km == 60.0
    assert scenario.channel.attenuation_db_km == 0.21
    assert scenario.detector.efficiency == 0.0582
    assert scenario.detector.dark_count_rate_hz == pytest.approx(
        effective_dark_rate_hz(scenario.detector.gate_width_s)
    )
    recovered_y0 = 1.0 - math.exp(
        -scenario.detector.dark_count_rate_hz * scenario.detector.gate_width_s
    )
    assert recovered_y0 == pytest.approx(Y0_INTRINSIC)
    assert [
        item.selection_probability for item in scenario.source.decoy_intensities
    ] == [0.635, 0.203, 0.162]
    assert scenario.metadata["value_status"]["adjusted"] == []


def test_article_equation_7_matches_reported_gains_without_fit() -> None:
    expected = expected_article_model()

    assert expected["gain_signal"] == pytest.approx(
        PUBLISHED["gain_signal"], rel=0.01
    )
    assert expected["gain_decoy"] == pytest.approx(
        PUBLISHED["gain_decoy"], rel=0.01
    )
    assert expected["qber_signal"] == pytest.approx(
        PUBLISHED["qber_signal"], rel=0.02
    )


def test_literal_finite_substitution_does_not_hide_paper_rate_discrepancy() -> None:
    finite = article_finite_estimate()

    assert finite["rate_per_pulse"] == pytest.approx(2.8860363540938247e-5)
    assert finite["rate_per_pulse"] != pytest.approx(
        PUBLISHED["final_rate_per_pulse"], rel=0.01
    )


def test_t_interval_reports_mean_and_positive_uncertainty() -> None:
    mean, std, standard_error, half_width = mean_t_interval([1.0, 2.0, 3.0])

    assert mean == 2.0
    assert std > 0.0
    assert standard_error > 0.0
    assert half_width > 0.0
