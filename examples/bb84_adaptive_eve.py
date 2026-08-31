"""Train an explainable EVE policy across complete BB84 blocks."""

from __future__ import annotations

from qiskit_qkd import PostProcessingConfig, Scenario, SourceConfig
from qiskit_qkd.adaptive import AdaptiveEveConfig, AdaptiveEveRunner
from qiskit_qkd.backends import backend_from_scenario


def main() -> None:
    scenario = Scenario(
        pulses=256,
        clock_rate_hz=1_000_000.0,
        seed=20260829,
        source=SourceConfig(
            kind="weak_coherent",
            mean_photon_number=0.8,
        ),
        post_processing=PostProcessingConfig(
            qber_abort_threshold=0.11,
            qber_sample_fraction=0.25,
        ),
    )
    adaptive = AdaptiveEveRunner(
        config=AdaptiveEveConfig(
            blocks=8,
            policy_seed=91,
            initial_exploration_rate=0.80,
            exploration_decay=0.82,
            minimum_exploration_rate=0.10,
        ),
    ).run(scenario, backend_factory=_backend_for_scenario)

    print("Adaptive EVE - tabular Q-learning over complete BB84 blocks")
    print(
        f"{'block':>5} {'mode':>8} {'action':>22} {'public_qber':>12} "
        f"{'abort':>7} {'reward':>9} {'Q_after':>9}",
    )
    for block in adaptive.blocks:
        qber = (
            "n/a"
            if block.observation.public_qber is None
            else f"{block.observation.public_qber:.4f}"
        )
        print(
            f"{block.block_index:5d} "
            f"{block.decision.mode:>8} "
            f"{block.decision.action.name:>22} "
            f"{qber:>12} "
            f"{str(block.observation.aborted):>7} "
            f"{block.reward.total:9.4f} "
            f"{block.q_value_after:9.4f}",
        )
        print(f"      decision: {block.decision.reason}")
        print(f"      learning: {block.reward.reason}")

    print("\nLearned policy by observed state")
    for state, action in adaptive.learned_policy.items():
        print(f"  {state} -> {action}")
    print(
        f"\nTotal reward: {adaptive.total_reward:.4f}; "
        f"public aborts: {adaptive.abort_count}",
    )


def _backend_for_scenario(scenario: Scenario):
    backend = backend_from_scenario(scenario)
    backend.max_circuits_per_job = 256
    backend.max_recorded_results = 0
    return backend


if __name__ == "__main__":
    main()
