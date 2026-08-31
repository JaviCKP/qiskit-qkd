from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from experiments.tfg.common import (
    CancellationToken,
    ExperimentCancelled,
    aggregate_run_rows,
    extract_run_row,
    modify_scenario_parameter,
    run_scenario,
)
from experiments.tfg.configuration import DEFAULT_SEEDS, TFGExperimentConfig
from experiments.tfg.internal_verification import (
    _normal_gate_probability,
    _pns_pre_gain,
    _proportion_check,
)
from experiments.tfg.runner import ExperimentCase, run_experiment, run_sweep
from qiskit_qkd import ChannelConfig, Metrics, Scenario, SimulationResult


def _scenario(*, seed: int = 7, pulses: int = 32) -> Scenario:
    return Scenario(
        pulses=pulses,
        clock_rate_hz=1_000_000.0,
        seed=seed,
        event_sample_size=4,
    )


def test_same_seed_is_deterministic() -> None:
    scenario = _scenario(seed=19)

    first = run_scenario(scenario)
    second = run_scenario(scenario)

    assert first.to_observed_dict() == second.to_observed_dict()


def test_changing_seed_changes_observed_result() -> None:
    first = run_scenario(_scenario(seed=19, pulses=64))
    second = run_scenario(_scenario(seed=20, pulses=64))

    assert first.metrics.to_dict() != second.metrics.to_dict()


def test_parameter_change_is_validated_and_changes_only_one_leaf() -> None:
    scenario = _scenario()

    changed = modify_scenario_parameter(
        scenario,
        "channel.depolarizing_probability",
        0.25,
    )

    before = scenario.to_dict()
    after = changed.to_dict()
    assert after["channel"]["depolarizing_probability"] == 0.25
    after["channel"]["depolarizing_probability"] = before["channel"][
        "depolarizing_probability"
    ]
    assert after == before
    with pytest.raises(ValueError, match="unknown scenario parameter"):
        modify_scenario_parameter(scenario, "channel.not_a_parameter", 1)


def test_observable_row_has_no_eve_fields_and_undefined_qber_has_no_ratio() -> None:
    result = SimulationResult(scenario=_scenario(pulses=1), metrics=Metrics(pulses=1))

    row = extract_run_row(
        experiment_id="exp-test",
        case_label="empty",
        repetition=0,
        requested_scenario=result.scenario,
        result=result,
    )

    assert row["qber_defined"] is False
    assert row["qber_value"] is None
    assert row["qber_error_count"] is None
    assert row["qber_bit_count"] == 0
    assert not any("eve" in key.lower() for key in row)
    assert not any("eve" in key.lower() for key in row["observable_metrics"])


def test_cancellation_is_propagated_before_execution() -> None:
    token = CancellationToken()
    token.cancel()

    with pytest.raises(ExperimentCancelled, match="cancelled"):
        run_scenario(_scenario(), cancellation_check=token.check)


def test_aggregate_keeps_undefined_qber_as_zero_denominator_evidence() -> None:
    rows = [
        {
            "case_label": "case",
            "protocol": "bb84",
            "qber_value": None,
            "qber_error_count": None,
            "qber_bit_count": 0,
            "detected": 0,
            "pulses": 4,
            "seed": 1,
        },
        {
            "case_label": "case",
            "protocol": "bb84",
            "qber_value": 0.25,
            "qber_error_count": 1,
            "qber_bit_count": 4,
            "detected": 4,
            "pulses": 4,
            "seed": 2,
        },
    ]

    summary = aggregate_run_rows(rows, confidence_level=0.95)[0]

    assert summary["qber_numerator"] == 1
    assert summary["qber_denominator"] == 4
    assert summary["qber_pooled"] == 0.25
    assert summary["qber_ci"]["n"] == 4


def test_ideal_and_aer_use_canonical_constructor() -> None:
    ideal = run_scenario(_scenario(seed=31, pulses=8))
    noisy = run_scenario(
        Scenario(
            pulses=8,
            clock_rate_hz=1_000_000.0,
            seed=31,
            channel=ChannelConfig(depolarizing_probability=0.2),
        )
    )

    assert ideal.qiskit["primitive"] == "StatevectorSampler"
    assert noisy.qiskit["primitive"] == "SamplerV2"
    assert noisy.qiskit["noise_model"]["enabled"] is True
    assert noisy.qiskit["qiskit_aer_version"] != "unavailable"


def test_experiment_artifact_structure_and_no_overwrite(tmp_path: Path) -> None:
    config = TFGExperimentConfig(
        seeds=(41,),
        repetitions=1,
        sample_sizes=(8,),
        output_root=tmp_path,
    )
    output_dir = tmp_path / "fixed-run"

    bundle = run_experiment(
        "exp-structure",
        [ExperimentCase("ideal", _scenario(seed=0, pulses=8))],
        config=config,
        output_dir=output_dir,
    )

    expected = {
        "exp-structure.json",
        "exp-structure.csv",
        "exp-structure_aggregate.json",
        "exp-structure_aggregate.csv",
        "configuration.json",
        "figure.svg",
        "figure.png",
        "summary.md",
    }
    assert expected <= {path.name for path in bundle.output_dir.iterdir()}

    manifest = json.loads(bundle.manifest.read_text(encoding="utf-8"))
    assert manifest["csv_row_count"] == 1
    assert manifest["observations"][0]["experiment_id"] == "exp-structure"
    assert manifest["observations"][0]["requested_scenario_digest"]
    assert manifest["observations"][0]["effective_scenario_digest"]
    assert manifest["observations"][0]["commit"]
    assert manifest["observations"][0]["versions"]

    with bundle.raw_csv.open(encoding="utf-8", newline="") as stream:
        row = next(csv.DictReader(stream))
    assert row["qber_bit_count"] != ""
    assert not any("eve" in key.lower() for key in row)

    with pytest.raises(FileExistsError, match="already exists"):
        run_experiment(
            "exp-structure",
            [ExperimentCase("ideal", _scenario(seed=0, pulses=8))],
            config=config,
            output_dir=output_dir,
        )


def test_diagnostic_view_is_explicit(tmp_path: Path) -> None:
    config = TFGExperimentConfig(
        seeds=(2,),
        repetitions=1,
        sample_sizes=(4,),
        output_root=tmp_path,
        diagnostic_view=True,
    )

    bundle = run_experiment(
        "exp-diagnostic",
        [ExperimentCase("ideal", _scenario(seed=0, pulses=4))],
        config=config,
        output_dir=tmp_path / "diagnostic",
    )

    manifest = json.loads(bundle.manifest.read_text(encoding="utf-8"))
    assert "internal_diagnostics" in manifest["observations"][0]


def test_sweep_points_use_the_same_ordered_seed_set(tmp_path: Path) -> None:
    config = TFGExperimentConfig(
        seeds=(101, 103),
        repetitions=2,
        sample_sizes=(4, 5),
        output_root=tmp_path,
    )

    bundle = run_sweep(
        "exp-paired",
        _scenario(seed=0, pulses=4),
        parameter="pulses",
        values=(4, 5),
        config=config,
        output_dir=tmp_path / "paired",
    )

    manifest = json.loads(bundle.manifest.read_text(encoding="utf-8"))
    seeds_by_case: dict[str, list[int]] = {}
    for row in manifest["observations"]:
        seeds_by_case.setdefault(row["case_label"], []).append(row["seed"])
    assert seeds_by_case == {
        "pulses=4": [101, 103],
        "pulses=5": [101, 103],
    }


def test_internal_campaign_has_twenty_unique_paired_seeds() -> None:
    assert len(DEFAULT_SEEDS) == len(set(DEFAULT_SEEDS)) == 20


def test_verification_proportion_uses_wilson_and_preserves_zero_trials() -> None:
    compatible = _proportion_check(
        experiment="exp",
        check="binomial",
        case="compatible",
        prediction=0.5,
        numerator=500,
        denominator=1_000,
        repetitions=20,
        family_tests=3,
    )
    undefined = _proportion_check(
        experiment="exp",
        check="binomial",
        case="undefined",
        prediction=0.0,
        numerator=0,
        denominator=0,
        repetitions=20,
        family_tests=3,
    )

    assert compatible.classification == "superada"
    assert compatible.estimate_kind == "proporción agrupada (Wilson)"
    assert compatible.ci_lower < 0.5 < compatible.ci_upper
    assert undefined.classification == "no concluyente"
    assert undefined.mean is None


def test_analytical_helpers_cover_timing_and_pns_boundaries() -> None:
    assert _normal_gate_probability(
        center_offset_s=0.0,
        half_width_s=0.5,
        sigma_s=0.0,
    ) == 1.0
    assert _normal_gate_probability(
        center_offset_s=1.0,
        half_width_s=0.5,
        sigma_s=0.0,
    ) == 0.0
    assert _pns_pre_gain(0.0, 0.5, 0.0) == 0.0
    assert _pns_pre_gain(0.6, 0.5, 0.5) < _pns_pre_gain(0.6, 0.5, 0.0)
