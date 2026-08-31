from __future__ import annotations

from pathlib import Path

import pytest

from experiments.tfg.external_validation_2.runner import (
    CLOCK_RATE_HZ,
    PUBLISHED_POINTS,
    build_scenario,
    expected_nominal_gain,
    published_metrics,
    run_simulations,
    summarize,
)


def test_guan_table_counts_reconstruct_all_three_published_points() -> None:
    expected = (
        (0.002042263538467394, 0.0005427569873655367, 0.009175075122184738),
        (0.00012978567998263288, 3.4493911910653946e-05, 0.011392077292875072),
        (1.5201371426459146e-05, 4.171596932302561e-06, 0.016798855944955508),
    )

    for point, values in zip(PUBLISHED_POINTS, expected, strict=True):
        derived = published_metrics(point)
        assert derived["signal_gain"] == pytest.approx(values[0])
        assert derived["decoy_gain"] == pytest.approx(values[1])
        assert derived["signal_qber"] == pytest.approx(values[2])
        assert derived["qber_z"] == point["published_qber_z"]


def test_guan_scenario_uses_published_nominal_values_without_fit() -> None:
    scenario = build_scenario(PUBLISHED_POINTS[0], pulses=10_000, seed=104729)

    assert scenario.clock_rate_hz == CLOCK_RATE_HZ
    assert scenario.channel.fixed_loss_db == 18.0
    assert scenario.channel.wavelength_nm == 1550.0
    assert scenario.detector.efficiency == 0.60
    assert scenario.detector.dark_count_rate_hz == 40.0
    assert scenario.detector.dead_time_s == 40e-9
    assert scenario.detector.readout_error_probability == 0.0
    assert scenario.metadata["value_status"]["adjusted"] == []
    assert [
        intensity.mean_photon_number
        for intensity in scenario.source.decoy_intensities
    ] == [0.466, 0.127]


def test_nominal_model_exposes_receiver_loss_discrepancy_instead_of_fitting() -> None:
    ratios = []
    for point in PUBLISHED_POINTS:
        published = published_metrics(point)
        expected = expected_nominal_gain(point["mu"], point["loss_db"])
        ratios.append(expected / published["signal_gain"])

    assert min(ratios) > 1.7
    assert max(ratios) < 2.3


def test_small_campaign_uses_public_extractors_and_classifies_rate(
    tmp_path: Path,
) -> None:
    del tmp_path
    rows, scenarios = run_simulations(pulses_per_seed=128, seeds=(104729, 130363))
    summary = summarize(rows)

    assert len(scenarios) == 6
    assert len(rows) == 12
    assert all("authoritative_qber_defined" in row for row in rows)
    assert all("observed_detected" in row for row in rows)
    assert all(row["decoy_rate_present"] is False for row in rows)
    assert {row["comparison"] for row in summary} == {
        "directa",
        "aproximada",
        "no_comparable",
    }


def test_external_validation_2_source_bundle_is_complete() -> None:
    root = Path("experiments/tfg/external_validation_2")

    assert {
        "source_notes.md",
        "parameter_mapping.csv",
        "assumptions.md",
        "runner.py",
        "bibliography.bib",
    } <= {path.name for path in root.iterdir()}
