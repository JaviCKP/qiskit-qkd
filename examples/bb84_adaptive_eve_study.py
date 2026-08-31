"""Train, persist, reload, and evaluate an adaptive EVE policy."""

from __future__ import annotations

import math
import tempfile
from pathlib import Path

from qiskit_qkd import PostProcessingConfig, Scenario
from qiskit_qkd.adaptive import (
    AdaptiveEveConfig,
    AdaptiveEveEvaluationConfig,
    AdaptiveEveEvaluationResult,
    AdaptiveEveEvaluator,
    AdaptiveEveRunner,
    AdaptiveEveTrainer,
    AdaptiveEveTrainingConfig,
    load_policy_artifact,
    write_policy_artifact,
)
from qiskit_qkd.backends import backend_from_scenario


def main() -> None:
    scenario = Scenario(
        pulses=64,
        clock_rate_hz=1_000_000.0,
        seed=20260829,
        post_processing=PostProcessingConfig(
            qber_abort_threshold=0.11,
            qber_sample_fraction=0.50,
        ),
    )
    runner = AdaptiveEveRunner(
        config=AdaptiveEveConfig(
            blocks=4,
            policy_seed=91,
            initial_exploration_rate=0.80,
            exploration_decay=0.90,
            minimum_exploration_rate=0.10,
        ),
    )
    training = AdaptiveEveTrainer(runner).train(
        scenario,
        config=AdaptiveEveTrainingConfig(
            episodes=4,
            blocks_per_episode=4,
            seed=3101,
        ),
        backend_factory=_backend_for_scenario,
    )

    with tempfile.TemporaryDirectory(prefix="qkd-adaptive-eve-") as directory:
        policy_path = Path(directory) / "policy.json"
        write_policy_artifact(policy_path, training.policy)
        policy = load_policy_artifact(policy_path)

    evaluation = AdaptiveEveEvaluator(runner).evaluate(
        scenario,
        policy=policy,
        config=AdaptiveEveEvaluationConfig(
            episodes=4,
            blocks_per_episode=4,
            seed=9107,
        ),
        backend_factory=_backend_for_scenario,
    )

    print("Adaptive EVE study - frozen paired evaluation")
    print(f"trained episodes: {policy.training_episodes}")
    print(f"completed learning steps: {policy.completed_steps}")
    print(f"validated policy digest: {policy.policy_digest}")
    print()
    paired = {
        metric: _paired_means(evaluation, metric)
        for metric in (
            "mean_reward_per_block",
            "eve_information_fraction",
            "public_abort_fraction",
        )
    }
    print(
        f"{'policy':>30} {'reward/block':>18} "
        f"{'EVE information':>20} {'public aborts*':>20} {'decisions':>12}",
    )
    for agent_id in evaluation.agent_ids:
        rows = [row.metrics for row in evaluation.episodes if row.agent_id == agent_id]
        defined_decisions = sum(
            row.block_count - row.undecidable_block_count
            for row in rows
        )
        total_blocks = sum(row.block_count for row in rows)
        print(
            f"{agent_id:>30} "
            f"{_format_paired(paired['mean_reward_per_block'][agent_id]):>18} "
            f"{_format_paired(paired['eve_information_fraction'][agent_id]):>20} "
            f"{_format_paired(paired['public_abort_fraction'][agent_id]):>20} "
            f"{f'{defined_decisions}/{total_blocks}':>12}",
        )
    print("* fraction among defined public decisions; n is common valid episodes")


def _paired_means(
    evaluation: AdaptiveEveEvaluationResult,
    metric: str,
) -> dict[str, tuple[float | None, int]]:
    rows = {
        (row.agent_id, row.episode_index): getattr(row.metrics, metric)
        for row in evaluation.episodes
    }
    common_episodes = [
        episode_index
        for episode_index in range(evaluation.config.episodes)
        if all(
            rows[(agent_id, episode_index)] is not None
            for agent_id in evaluation.agent_ids
        )
    ]
    result: dict[str, tuple[float | None, int]] = {}
    for agent_id in evaluation.agent_ids:
        values = [float(rows[(agent_id, episode)]) for episode in common_episodes]
        result[agent_id] = (
            None if not values else math.fsum(values) / len(values),
            len(values),
        )
    return result


def _format_paired(value: tuple[float | None, int]) -> str:
    mean, count = value
    return f"n/a (n={count})" if mean is None else f"{mean:.4f} (n={count})"


def _backend_for_scenario(scenario: Scenario):
    backend = backend_from_scenario(scenario)
    backend.max_circuits_per_job = 256
    backend.max_recorded_results = 0
    return backend


if __name__ == "__main__":
    main()
