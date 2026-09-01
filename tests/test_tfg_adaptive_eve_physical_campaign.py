from __future__ import annotations

import csv
import json

import pytest

import experiments.tfg.adaptive_eve_physical_campaign as physical_campaign
from experiments.tfg.adaptive_eve_campaign import AdaptiveCampaignProfile
from experiments.tfg.adaptive_eve_physical_campaign import run_physical_campaign


def test_physical_campaign_publishes_two_paired_studies_and_dark_sweep(
    tmp_path,
) -> None:
    profile = AdaptiveCampaignProfile(
        name="unit-physical-comparison",
        pulses=64,
        training_episodes=2,
        evaluation_episodes=2,
        blocks_per_episode=2,
    )
    output = tmp_path / "physical-comparison"

    result = run_physical_campaign(
        output,
        profile=profile,
        dark_count_rates_hz=(0.0, 500_000.0),
        dark_sweep_episodes=2,
        allow_simulator_source_dirty=True,
    )

    assert result["profile"]["pulses"] == 64
    assert result["fiber_dark_scenario"]["channel"]["distance_km"] == 20.0
    assert result["fiber_dark_scenario"]["detector"]["efficiency"] == 0.25
    assert (output / "ideal" / "policy.json").is_file()
    assert (output / "fiber_dark" / "policy.json").is_file()
    assert (output / "adaptive_eve_physical_comparison.png").is_file()
    assert (output / "manifest.json").is_file()

    stored = json.loads(
        (output / "comparison.json").read_text(encoding="utf-8"),
    )
    manifest = json.loads(
        (output / "manifest.json").read_text(encoding="utf-8"),
    )
    assert stored["ideal_policy_digest"] == result["ideal_policy_digest"]
    assert stored["fiber_dark_policy_digest"] == result["fiber_dark_policy_digest"]
    assert manifest["provenance"] == stored["provenance"]
    assert isinstance(manifest["provenance"]["dirty"], bool)
    assert isinstance(manifest["provenance"]["dirty_paths"], list)
    with (output / "dark_count_summary.csv").open(
        encoding="utf-8",
        newline="",
    ) as stream:
        rows = list(csv.DictReader(stream))
    assert [float(row["dark_count_rate_hz"]) for row in rows] == [
        0.0,
        500_000.0,
    ]
    assert float(rows[1]["dark_probability_per_gate"]) > 0.0


def test_physical_campaign_refuses_a_dirty_worktree_without_override(
    tmp_path,
    monkeypatch,
) -> None:
    dirty_path = " M experiments/tfg/adaptive_eve_physical_campaign.py"
    monkeypatch.setattr(
        physical_campaign,
        "_git_state",
        lambda: {
            "commit": "a" * 40,
            "dirty": True,
            "dirty_paths": [dirty_path],
            "simulator_source_dirty": False,
            "simulator_source_dirty_paths": [],
        },
    )
    profile = AdaptiveCampaignProfile(
        name="unit-dirty-worktree",
        pulses=32,
        training_episodes=1,
        evaluation_episodes=1,
        blocks_per_episode=1,
    )
    output = tmp_path / "dirty-worktree"

    with pytest.raises(
        RuntimeError,
        match="physical campaign requires a clean Git worktree",
    ):
        run_physical_campaign(
            output,
            profile=profile,
            dark_count_rates_hz=(0.0,),
            dark_sweep_episodes=1,
        )

    assert not output.exists()
