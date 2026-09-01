from __future__ import annotations

import csv
import json
from dataclasses import replace

import pytest

from experiments.tfg.adaptive_eve_campaign import (
    QUICK_PROFILE,
    AdaptiveCampaignProfile,
    run_campaign,
)
from qiskit_qkd import (
    ChannelConfig,
    DetectorConfig,
    PostProcessingConfig,
    Scenario,
    SourceConfig,
)
from qiskit_qkd.adaptive import load_policy_artifact


def test_profile_rejects_non_positive_execution_scales() -> None:
    with pytest.raises(ValueError, match="pulses must be a positive integer"):
        replace(QUICK_PROFILE, pulses=0)
    with pytest.raises(
        ValueError,
        match="training_episodes must be a positive integer",
    ):
        replace(QUICK_PROFILE, training_episodes=0)


def test_minimal_campaign_persists_a_frozen_paired_study(tmp_path) -> None:
    profile = AdaptiveCampaignProfile(
        name="unit",
        pulses=32,
        training_episodes=2,
        evaluation_episodes=2,
        blocks_per_episode=2,
    )
    output = tmp_path / "adaptive-study"

    result = run_campaign(
        output,
        profile=profile,
        allow_simulator_source_dirty=True,
    )

    policy = load_policy_artifact(output / "policy.json")
    stored = json.loads((output / "results.json").read_text(encoding="utf-8"))
    with (output / "evaluation_blocks.csv").open(
        encoding="utf-8",
        newline="",
    ) as stream:
        block_rows = list(csv.DictReader(stream))

    assert policy.policy_digest == result["policy_digest"]
    assert stored["policy_digest"] == policy.policy_digest
    assert stored["training_seed"] != stored["evaluation_seed"]
    assert stored["completed_steps"] == 4
    assert stored["evaluation_agent_ids"] == [
        "adaptive_frozen",
        "fixed:no_attack",
        "fixed:intercept_balanced",
        "fixed:pns_full",
        "random_uniform",
        "public_heuristic",
    ]
    assert len(block_rows) == 2 * 2 * 6
    for episode in ("0", "1"):
        by_agent = {
            row["agent_id"]: tuple(
                item["seed"]
                for item in block_rows
                if item["agent_id"] == row["agent_id"]
                and item["episode"] == episode
            )
            for row in block_rows
            if row["episode"] == episode
        }
        assert len(set(by_agent.values())) == 1
    assert (output / "adaptive_eve_learning.png").is_file()
    assert (output / "manifest.json").is_file()


def test_campaign_refuses_to_overwrite_an_existing_output(tmp_path) -> None:
    existing = tmp_path / "already-there"
    existing.mkdir()

    with pytest.raises(FileExistsError, match="already exists"):
        run_campaign(
            existing,
            profile=QUICK_PROFILE,
            allow_simulator_source_dirty=True,
        )


def test_campaign_uses_a_declared_scenario_and_summarizes_block_observables(
    tmp_path,
) -> None:
    profile = AdaptiveCampaignProfile(
        name="unit-physical",
        pulses=48,
        training_episodes=2,
        evaluation_episodes=2,
        blocks_per_episode=2,
    )
    scenario = Scenario(
        pulses=profile.pulses,
        clock_rate_hz=1_000_000.0,
        seed=20_260_901,
        source=SourceConfig(kind="weak_coherent", mean_photon_number=0.8),
        channel=ChannelConfig(
            kind="fiber",
            distance_km=20.0,
            attenuation_db_km=0.2,
        ),
        detector=DetectorConfig(
            kind="threshold",
            efficiency=0.25,
            dark_count_rate_hz=500_000.0,
            gate_width_s=10e-9,
        ),
        post_processing=PostProcessingConfig(
            qber_abort_threshold=0.11,
            qber_sample_fraction=0.50,
        ),
    )
    output = tmp_path / "declared-scenario"

    result = run_campaign(
        output,
        profile=profile,
        scenario=scenario,
        allow_simulator_source_dirty=True,
    )

    assert result["scenario_digest"] == scenario.digest()
    assert result["scenario"]["channel"]["distance_km"] == 20.0
    with (output / "evaluation_summary.csv").open(
        encoding="utf-8",
        newline="",
    ) as stream:
        rows = list(csv.DictReader(stream))
    assert rows
    assert "mean_gain_estimate" in rows[0]
    assert "mean_public_qber_estimate" in rows[0]


def test_campaign_rejects_a_scenario_with_a_different_block_size(tmp_path) -> None:
    with pytest.raises(ValueError, match="scenario.pulses must equal profile.pulses"):
        run_campaign(
            tmp_path / "mismatched-pulses",
            profile=QUICK_PROFILE,
            scenario=Scenario(
                pulses=QUICK_PROFILE.pulses + 1,
                clock_rate_hz=1_000_000.0,
                seed=1,
                post_processing=PostProcessingConfig(
                    qber_abort_threshold=0.11,
                    qber_sample_fraction=0.50,
                ),
            ),
            allow_simulator_source_dirty=True,
        )
