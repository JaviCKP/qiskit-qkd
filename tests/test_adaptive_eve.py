from __future__ import annotations

import json
import random

import pytest

from qiskit_qkd.adaptive import (
    AdaptiveEveConfig,
    AdaptiveEveRunner,
    EveAction,
    EveObservation,
    QLearningEvePolicy,
    default_eve_actions,
)
from qiskit_qkd.config import (
    EveConfig,
    PostProcessingConfig,
    Scenario,
    SourceConfig,
)
from qiskit_qkd.postprocessing import run_bb84_classical_postprocessing
from qiskit_qkd.protocols import BB84Protocol
from qiskit_qkd.results import Metrics, SimulationResult


class IdealRandomBasisBackend:
    max_circuits_per_job = 256

    def __init__(self, seed: int) -> None:
        self.rng = random.Random(seed)

    def measure_bb84_batch(
        self,
        rounds: list[tuple[int, str, str]],
    ) -> tuple[int, ...]:
        return tuple(
            bit if prepared_basis == bob_basis else self.rng.randrange(2)
            for bit, prepared_basis, bob_basis in rounds
        )

    def provenance(self) -> dict[str, object]:
        return {"backend": "IdealRandomBasisBackend"}

    def qiskit_summary(self) -> dict[str, object]:
        return {"circuit_count": 0, "counts_sample": []}


class ScriptedEnvironmentProtocol:
    """Fast deterministic environment with a real SimulationResult boundary."""

    def __init__(self) -> None:
        self.scenarios: list[Scenario] = []

    def run(self, scenario: Scenario, backend=None) -> SimulationResult:
        del backend
        self.scenarios.append(scenario)
        eve = scenario.eavesdropper
        sifted = 20
        if eve.kind == "none":
            errors = 0
            information = 0.0
            intercepted = 0.0
        elif eve.kind == "intercept_resend":
            errors = min(sifted, round(sifted * eve.intercept_probability * 0.25))
            information = min(1.0, eve.intercept_probability * 0.5)
            intercepted = eve.intercept_probability
        else:
            errors = 0
            information = min(1.0, eve.pns_split_probability * 0.6)
            intercepted = eve.pns_split_probability

        alice = (0,) * sifted
        bob = (1,) * errors + (0,) * (sifted - errors)
        classical = run_bb84_classical_postprocessing(
            alice_bits=alice,
            bob_bits=bob,
            seed=scenario.seed,
            config=scenario.post_processing,
        ).to_dict()
        qber = errors / sifted
        threshold = scenario.post_processing.qber_abort_threshold
        return SimulationResult(
            scenario=scenario,
            metrics=Metrics(
                pulses=scenario.pulses,
                emitted=scenario.pulses,
                transmitted=scenario.pulses,
                detected=sifted,
                sifted=sifted,
                errors=errors,
                qber=qber,
                gain=sifted / scenario.pulses,
                eve_intercepted_fraction=intercepted,
                eve_information_estimate=information,
                abort=threshold is not None and qber > threshold,
            ),
            classical=classical,
        )


def _scenario(*, public_sample: float = 1.0, source_kind: str = "ideal") -> Scenario:
    return Scenario(
        pulses=100,
        clock_rate_hz=1_000_000.0,
        seed=31,
        source=SourceConfig(kind=source_kind, mean_photon_number=0.7)
        if source_kind == "weak_coherent"
        else SourceConfig(kind=source_kind),
        post_processing=PostProcessingConfig(
            qber_abort_threshold=0.11,
            qber_sample_fraction=public_sample,
        ),
    )


def test_observation_never_exposes_full_key_diagnostic_qber() -> None:
    scenario = _scenario(public_sample=0.0)
    result = ScriptedEnvironmentProtocol().run(
        Scenario.from_dict(
            {
                **scenario.to_dict(),
                "eavesdropper": EveConfig(
                    kind="intercept_resend",
                    intercept_probability=1.0,
                ).to_dict(),
            },
        ),
    )

    observation = EveObservation.from_result(
        result,
        previous=None,
        config=AdaptiveEveConfig(blocks=1),
    )

    assert result.assessment.qber_method == "full_sifted_key_diagnostic"
    assert result.metrics.qber > 0.0
    assert observation.public_qber is None
    assert observation.threshold_exceeded is None
    assert observation.qber_band == "unknown"
    assert observation.key_status == "not_observed"


def test_observation_uses_revealed_sample_and_abort_decision() -> None:
    scenario = _scenario(public_sample=1.0)
    attacked = Scenario.from_dict(
        {
            **scenario.to_dict(),
            "eavesdropper": EveConfig(
                kind="intercept_resend",
                intercept_probability=1.0,
            ).to_dict(),
        },
    )
    result = ScriptedEnvironmentProtocol().run(attacked)

    observation = EveObservation.from_result(
        result,
        previous=None,
        config=AdaptiveEveConfig(blocks=1),
    )

    assert result.assessment.qber_method == "revealed_sample"
    assert observation.public_qber == pytest.approx(0.25)
    assert observation.threshold_exceeded is True
    assert observation.aborted is True
    assert observation.qber_band == "aborted"


def test_q_learning_update_makes_rewarded_action_the_exploitation_choice() -> None:
    actions = (
        EveAction(name="quiet", kind="none"),
        EveAction(
            name="probe",
            kind="intercept_resend",
            intercept_probability=0.1,
        ),
    )
    config = AdaptiveEveConfig(
        blocks=2,
        learning_rate=0.5,
        discount_factor=0.0,
        initial_exploration_rate=0.0,
        minimum_exploration_rate=0.0,
        exploration_decay=1.0,
    )
    observation = EveObservation.initial(_scenario(), config=config)
    policy = QLearningEvePolicy(actions=actions, config=config, seed=9)

    q_before, q_after = policy.update(
        observation=observation,
        action=actions[1],
        reward=0.8,
        next_observation=observation,
        allowed_next_actions=actions,
        terminal=True,
    )
    decision = policy.choose_action(
        observation,
        block_index=1,
        allowed_actions=actions,
    )

    assert q_before == pytest.approx(0.0)
    assert q_after == pytest.approx(0.4)
    assert decision.action.name == "probe"
    assert decision.mode == "exploit"
    assert "highest learned Q-value" in decision.reason


def test_default_actions_mask_pns_for_non_weak_coherent_sources() -> None:
    ideal_names = {action.name for action in default_eve_actions(_scenario())}
    weak_names = {
        action.name
        for action in default_eve_actions(_scenario(source_kind="weak_coherent"))
    }

    assert not any(name.startswith("pns_") for name in ideal_names)
    assert any(name.startswith("pns_") for name in weak_names)


def test_action_preserves_the_scenarios_physical_eve_position() -> None:
    action = EveAction(
        name="probe",
        kind="intercept_resend",
        intercept_probability=0.15,
    )

    eve = action.to_eve_config(attack_position="pre_loss")

    assert eve.attack_position == "pre_loss"
    assert eve.kind == "intercept_resend"
    assert eve.intercept_probability == pytest.approx(0.15)


def test_runner_records_panel_ready_learning_trace_and_is_reproducible() -> None:
    config = AdaptiveEveConfig(
        blocks=8,
        policy_seed=404,
        initial_exploration_rate=0.8,
        minimum_exploration_rate=0.1,
        exploration_decay=0.8,
    )
    scenario = _scenario(public_sample=1.0)

    runner = AdaptiveEveRunner(
        config=config,
        protocol=ScriptedEnvironmentProtocol(),
    )

    first = runner.run(scenario)
    second = runner.run(scenario)

    assert len(first.blocks) == config.blocks
    assert first.to_dict() == second.to_dict()
    assert [block.seed for block in first.blocks] == list(
        range(scenario.seed, scenario.seed + config.blocks),
    )
    assert all(block.decision.reason for block in first.blocks)
    assert all(block.state_before for block in first.blocks)
    assert all(block.state_after for block in first.blocks)
    assert all(block.q_value_after is not None for block in first.blocks)
    assert first.algorithm == "tabular_q_learning"
    assert json.loads(json.dumps(first.to_dict()))["blocks"]


def test_runner_rejects_non_public_feedback_instead_of_using_oracle_qber() -> None:
    scenario = _scenario(public_sample=0.0)

    with pytest.raises(ValueError, match="qber_sample_fraction"):
        AdaptiveEveRunner(config=AdaptiveEveConfig(blocks=2)).run(scenario)


def test_runner_penalizes_an_attack_that_causes_a_public_abort() -> None:
    loud_action = EveAction(
        name="loud",
        kind="intercept_resend",
        intercept_probability=1.0,
    )
    result = AdaptiveEveRunner(
        config=AdaptiveEveConfig(
            blocks=1,
            initial_exploration_rate=0.0,
            minimum_exploration_rate=0.0,
        ),
        protocol=ScriptedEnvironmentProtocol(),
        actions=(loud_action,),
    ).run(_scenario(public_sample=1.0))

    block = result.blocks[0]
    assert block.observation.aborted is True
    assert block.reward.abort_penalty == pytest.approx(1.0)
    assert block.reward.total < 0.0
    assert block.q_value_after < block.q_value_before


def test_runner_rejects_a_catalog_with_no_compatible_actions() -> None:
    pns_only = EveAction(
        name="pns_only",
        kind="photon_number_splitting",
    )

    with pytest.raises(ValueError, match="no configured EVE action"):
        AdaptiveEveRunner(
            config=AdaptiveEveConfig(blocks=1),
            protocol=ScriptedEnvironmentProtocol(),
            actions=(pns_only,),
        ).run(_scenario(source_kind="ideal"))


def test_policy_rejects_empty_or_duplicate_action_catalogs() -> None:
    action = EveAction(name="same", kind="none")
    config = AdaptiveEveConfig(blocks=1)

    with pytest.raises(ValueError, match="at least one"):
        QLearningEvePolicy(actions=(), config=config, seed=1)
    with pytest.raises(ValueError, match="unique"):
        QLearningEvePolicy(actions=(action, action), config=config, seed=1)


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        (
            {"initial_exploration_rate": 0.1, "minimum_exploration_rate": 0.2},
            "minimum_exploration_rate",
        ),
        (
            {"safe_qber_ratio": 0.9, "critical_qber_ratio": 0.8},
            "safe_qber_ratio",
        ),
        (
            {
                "information_reward_weight": 0.0,
                "qber_risk_penalty_weight": 0.0,
                "abort_penalty_weight": 0.0,
                "gain_drop_penalty_weight": 0.0,
            },
            "at least one reward",
        ),
    ],
)
def test_adaptive_config_rejects_learning_settings_without_meaning(
    overrides: dict[str, float],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        AdaptiveEveConfig(blocks=1, **overrides)


def test_runner_integrates_with_real_bb84_protocol() -> None:
    scenario = Scenario(
        pulses=128,
        clock_rate_hz=1_000_000.0,
        seed=71,
        post_processing=PostProcessingConfig(
            qber_abort_threshold=0.11,
            qber_sample_fraction=0.25,
        ),
    )
    result = AdaptiveEveRunner(
        config=AdaptiveEveConfig(
            blocks=3,
            policy_seed=72,
            initial_exploration_rate=1.0,
            minimum_exploration_rate=1.0,
            exploration_decay=1.0,
        ),
        protocol=BB84Protocol(),
    ).run(
        scenario,
        backend_factory=lambda block_scenario: IdealRandomBasisBackend(
            block_scenario.seed,
        ),
    )

    assert len(result.blocks) == 3
    assert all(
        block.observation.qber_method == "revealed_sample"
        for block in result.blocks
    )
    assert all(block.result.scenario.seed == block.seed for block in result.blocks)


def test_runner_reports_completed_blocks_and_cancels_between_them() -> None:
    completed: list[int] = []
    checks = 0

    def cancellation_check() -> None:
        nonlocal checks
        checks += 1
        if checks == 3:
            raise RuntimeError("cancel adaptive run")

    with pytest.raises(RuntimeError, match="cancel adaptive run"):
        AdaptiveEveRunner(
            config=AdaptiveEveConfig(blocks=5, policy_seed=22),
            protocol=ScriptedEnvironmentProtocol(),
        ).run(
            _scenario(public_sample=1.0),
            cancellation_check=cancellation_check,
            on_block_completed=lambda block: completed.append(block.block_index),
        )

    assert completed == [0, 1]
