from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path

import pytest

import qiskit_qkd.adaptive.seeds as adaptive_seeds
from qiskit_qkd import ChannelConfig, EveConfig, PostProcessingConfig, Scenario
from qiskit_qkd.adaptive import (
    AdaptiveEveConfig,
    AdaptiveEveEvaluationConfig,
    AdaptiveEveEvaluator,
    AdaptiveEvePolicyArtifact,
    AdaptiveEveRunner,
    AdaptiveEveStudyConfig,
    AdaptiveEveStudyRunner,
    AdaptiveEveTrainer,
    AdaptiveEveTrainingConfig,
    EveAction,
    EveObservation,
    FixedEvePolicy,
    FrozenEvePolicy,
    PublicHeuristicEvePolicy,
    QLearningEvePolicy,
    RandomUniformEvePolicy,
    derive_labeled_seed,
    load_policy_artifact,
    write_policy_artifact,
)
from qiskit_qkd.postprocessing import run_bb84_classical_postprocessing
from qiskit_qkd.results import Metrics, SimulationResult


class DeterministicEnvironment:
    def __init__(self, *, empty: bool = False) -> None:
        self.empty = empty

    def run(self, scenario: Scenario, backend=None) -> SimulationResult:
        del backend
        sifted = 0 if self.empty else 20
        action = scenario.eavesdropper
        if action.kind == "none":
            errors = 0
            information = 0.4
        elif action.kind == "intercept_resend":
            errors = min(sifted, round(sifted * action.intercept_probability * 0.25))
            information = action.intercept_probability * 0.5
        else:
            errors = 0
            information = action.pns_split_probability * 0.6
        alice = (0,) * sifted
        bob = (1,) * errors + (0,) * (sifted - errors)
        classical = run_bb84_classical_postprocessing(
            alice_bits=alice,
            bob_bits=bob,
            seed=scenario.seed,
            config=scenario.post_processing,
        ).to_dict()
        return SimulationResult(
            scenario=scenario,
            metrics=Metrics(
                pulses=scenario.pulses,
                emitted=scenario.pulses,
                transmitted=scenario.pulses,
                detected=sifted,
                sifted=sifted,
                errors=errors,
                qber=errors / sifted if sifted else 0.0,
                gain=sifted / scenario.pulses,
                eve_information_estimate=information,
                abort=False,
            ),
            classical=classical,
        )


class SequencedMetricEnvironment:
    def __init__(self) -> None:
        self.index = 0

    def run(self, scenario: Scenario, backend=None) -> SimulationResult:
        del backend
        sifted, information, errors = (
            (100, 0.1, 20),
            (1, 1.0, 0),
            (0, 0.7, 0),
        )[self.index]
        self.index += 1
        alice = (0,) * sifted
        bob = (1,) * errors + (0,) * (sifted - errors)
        classical = run_bb84_classical_postprocessing(
            alice_bits=alice,
            bob_bits=bob,
            seed=scenario.seed,
            config=scenario.post_processing,
        ).to_dict()
        return SimulationResult(
            scenario=scenario,
            metrics=Metrics(
                pulses=scenario.pulses,
                emitted=scenario.pulses,
                transmitted=scenario.pulses,
                detected=sifted,
                sifted=sifted,
                errors=errors,
                qber=errors / sifted if sifted else 0.0,
                gain=sifted / scenario.pulses,
                eve_information_estimate=information,
                abort=errors > 0,
            ),
            classical=classical,
        )


def _scenario(seed: int = 31) -> Scenario:
    return Scenario(
        pulses=100,
        clock_rate_hz=1_000_000.0,
        seed=seed,
        post_processing=PostProcessingConfig(
            qber_abort_threshold=0.11,
            qber_sample_fraction=1.0,
        ),
    )


def _actions() -> tuple[EveAction, ...]:
    return (
        EveAction(name="no_attack", kind="none"),
        EveAction(
            name="probe",
            kind="intercept_resend",
            intercept_probability=0.1,
        ),
    )


def test_labeled_seed_derivation_is_stable_and_domain_separated() -> None:
    first = derive_labeled_seed(41, "training", "episode:0", "block:0")

    assert first == derive_labeled_seed(41, "training", "episode:0", "block:0")
    assert first != derive_labeled_seed(41, "evaluation", "episode:0", "block:0")
    assert first != derive_labeled_seed(41, "training", "episode:0", "block:1")
    assert 0 <= first <= 0xFFFF_FFFF


def test_labeled_seed_uses_the_versioned_sha256_json_framing() -> None:
    assert derive_labeled_seed(
        123,
        "evaluation",
        "episode",
        "1",
        "block",
        "2",
        "role",
        "environment",
    ) == 0x1767_BF8C
    assert derive_labeled_seed(1, "ab", "c") != derive_labeled_seed(1, "a", "bc")
    with pytest.raises(TypeError, match="base_seed"):
        derive_labeled_seed(True, "training")
    with pytest.raises(ValueError, match="domain label"):
        derive_labeled_seed(1)
    with pytest.raises(ValueError, match="must not be empty"):
        derive_labeled_seed(1, " ")


def test_seed_batch_resolves_truncated_hash_collisions_deterministically(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    generated = iter((7, 7, 8))
    calls: list[tuple[str, ...]] = []

    def collide_then_recover(base_seed: int, *labels: str) -> int:
        assert base_seed == 41
        calls.append(labels)
        return next(generated)

    monkeypatch.setattr(adaptive_seeds, "derive_labeled_seed", collide_then_recover)

    assert adaptive_seeds._derive_unique_labeled_seeds(
        41,
        (("episode:0",), ("episode:1",)),
    ) == (7, 8)
    assert calls[-1] == ("episode:1", "collision_retry:1")


def test_training_reuses_one_q_table_and_resets_the_episode_observation() -> None:
    completed = []
    runner = AdaptiveEveRunner(
        config=AdaptiveEveConfig(
            blocks=1,
            learning_rate=1.0,
            discount_factor=1.0,
            initial_exploration_rate=1.0,
            minimum_exploration_rate=0.0,
            exploration_decay=0.5,
            policy_seed=9,
        ),
        protocol=DeterministicEnvironment(),
        actions=(EveAction(name="no_attack", kind="none"),),
    )

    result = AdaptiveEveTrainer(runner).train(
        _scenario(),
        config=AdaptiveEveTrainingConfig(episodes=2, blocks_per_episode=1),
        on_block_completed=completed.append,
    )

    assert [block.episode_index for block in completed] == [0, 1]
    assert [block.global_step for block in completed] == [0, 1]
    assert [block.state_before for block in completed] == [
        "qber:unknown|gain:unknown|source:single_photon",
        "qber:unknown|gain:unknown|source:single_photon",
    ]
    assert [block.decision.epsilon for block in completed] == pytest.approx([1.0, 0.5])
    assert completed[1].q_value_before == pytest.approx(completed[0].q_value_after)
    # Every episode is terminal: the second update must not bootstrap from itself.
    assert completed[1].q_value_after == pytest.approx(completed[0].q_value_after)
    assert result.total_steps == 2
    assert len(result.episodes) == 2


def test_policy_artifact_round_trips_and_rejects_tampering(tmp_path: Path) -> None:
    runner = AdaptiveEveRunner(
        config=AdaptiveEveConfig(blocks=1, policy_seed=17),
        protocol=DeterministicEnvironment(),
        actions=(EveAction(name="no_attack", kind="none"),),
    )
    trained = AdaptiveEveTrainer(runner).train(
        _scenario(),
        config=AdaptiveEveTrainingConfig(episodes=1, blocks_per_episode=1),
    )
    artifact = trained.policy
    path = tmp_path / "policy.json"

    write_policy_artifact(path, artifact)
    restored = load_policy_artifact(path)

    assert restored == artifact
    assert AdaptiveEvePolicyArtifact.from_json(artifact.to_json()) == artifact
    assert json.loads(artifact.to_json())["schema_version"] == 1
    tampered = artifact.to_dict()
    tampered["q_table"][next(iter(tampered["q_table"]))]["no_attack"] += 1.0
    with pytest.raises(ValueError, match="policy_digest"):
        AdaptiveEvePolicyArtifact.from_dict(tampered)


def test_policy_artifact_write_is_atomic_on_replace_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    trained = AdaptiveEveTrainer(
        AdaptiveEveRunner(
            config=AdaptiveEveConfig(blocks=1),
            protocol=DeterministicEnvironment(),
            actions=(EveAction(name="no_attack", kind="none"),),
        ),
    ).train(
        _scenario(),
        config=AdaptiveEveTrainingConfig(episodes=1, blocks_per_episode=1),
    )
    destination = tmp_path / "policy.json"
    destination.write_text("previous", encoding="utf-8")

    def fail_replace(source: str, target: str | os.PathLike[str]) -> None:
        del source, target
        raise OSError("disk refused replace")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(OSError, match="disk refused replace"):
        write_policy_artifact(destination, trained.policy)

    assert destination.read_text(encoding="utf-8") == "previous"
    assert list(tmp_path.iterdir()) == [destination]


def test_policy_artifact_validates_schema_q_values_and_catalog() -> None:
    scenario = _scenario()
    actions = _actions()
    state = "qber:unknown|gain:unknown|source:single_photon"
    artifact = AdaptiveEvePolicyArtifact.create(
        scenario=scenario,
        actions=actions,
        learner_config=AdaptiveEveConfig(blocks=1),
        q_table={state: {"no_attack": -2.0, "probe": 3.0}},
        policy_seed=1,
        completed_steps=1,
        training_episodes=1,
    )
    payload = artifact.to_dict()
    payload["schema_version"] = True
    with pytest.raises(TypeError, match="schema_version"):
        AdaptiveEvePolicyArtifact.from_dict(payload)
    with pytest.raises(TypeError, match="must be a number"):
        AdaptiveEvePolicyArtifact.create(
            scenario=scenario,
            actions=actions,
            learner_config=AdaptiveEveConfig(blocks=1),
            q_table={state: {"no_attack": True, "probe": 0.0}},
            policy_seed=1,
            completed_steps=1,
            training_episodes=1,
        )
    with pytest.raises(ValueError, match="exactly match"):
        AdaptiveEvePolicyArtifact.create(
            scenario=scenario,
            actions=actions,
            learner_config=AdaptiveEveConfig(blocks=1),
            q_table={state: {"no_attack": 0.0}},
            policy_seed=1,
            completed_steps=1,
            training_episodes=1,
        )
    with pytest.raises(ValueError, match="unique"):
        AdaptiveEvePolicyArtifact.create(
            scenario=scenario,
            actions=(actions[0], actions[0]),
            learner_config=AdaptiveEveConfig(blocks=1),
            q_table={},
            policy_seed=1,
            completed_steps=1,
            training_episodes=1,
        )


def test_policy_artifact_rejects_incompatible_environment_and_metadata() -> None:
    scenario = _scenario()
    no_attack = EveAction(name="no_attack", kind="none")
    pns = EveAction(name="pns", kind="photon_number_splitting")
    state = "qber:unknown|gain:unknown|source:single_photon"

    with pytest.raises(ValueError, match="incompatible with source_mode"):
        AdaptiveEvePolicyArtifact.create(
            scenario=scenario,
            actions=(no_attack, pns),
            learner_config=AdaptiveEveConfig(blocks=1),
            q_table={},
            policy_seed=1,
            completed_steps=0,
            training_episodes=0,
        )
    with pytest.raises(ValueError, match="qber_sample_fraction"):
        AdaptiveEvePolicyArtifact.create(
            scenario=replace(
                scenario,
                post_processing=replace(
                    scenario.post_processing,
                    qber_sample_fraction=0.0,
                ),
            ),
            actions=(no_attack,),
            learner_config=AdaptiveEveConfig(blocks=1),
            q_table={},
            policy_seed=1,
            completed_steps=0,
            training_episodes=0,
        )
    with pytest.raises(ValueError, match="completed_steps.*training_episodes"):
        AdaptiveEvePolicyArtifact.create(
            scenario=scenario,
            actions=(no_attack,),
            learner_config=AdaptiveEveConfig(blocks=1),
            q_table={state: {"no_attack": 0.0}},
            policy_seed=1,
            completed_steps=1,
            training_episodes=2,
        )
    with pytest.raises(ValueError, match="q_table.*trained episode"):
        AdaptiveEvePolicyArtifact.create(
            scenario=scenario,
            actions=(no_attack,),
            learner_config=AdaptiveEveConfig(blocks=1),
            q_table={},
            policy_seed=1,
            completed_steps=2,
            training_episodes=2,
        )


def test_policy_validates_block_index_even_with_explicit_exploration_step() -> None:
    action = EveAction(name="no_attack", kind="none")
    policy = QLearningEvePolicy(
        actions=(action,),
        config=AdaptiveEveConfig(blocks=1),
        seed=1,
    )

    with pytest.raises(ValueError, match="block_index"):
        policy.choose_action(
            EveObservation.initial(_scenario(), config=policy.config),
            block_index=-1,
            exploration_step=0,
            allowed_actions=(action,),
        )


def test_policy_environment_signature_ignores_seed_and_initial_attack_only() -> None:
    scenario = _scenario()
    artifact = AdaptiveEvePolicyArtifact.create(
        scenario=scenario,
        actions=_actions(),
        learner_config=AdaptiveEveConfig(blocks=1),
        q_table={},
        policy_seed=1,
        completed_steps=0,
        training_episodes=0,
    )

    artifact.require_compatible_scenario(
        replace(
            scenario,
            seed=999,
            eavesdropper=EveConfig(
                kind="intercept_resend",
                intercept_probability=0.2,
                attack_position=scenario.eavesdropper.attack_position,
            ),
        ),
    )
    with pytest.raises(ValueError, match="environment signature"):
        artifact.require_compatible_scenario(
            replace(scenario, channel=ChannelConfig(kind="fiber", distance_km=1.0)),
        )


def test_training_can_warm_start_without_resetting_q_values_or_epsilon() -> None:
    runner = AdaptiveEveRunner(
        config=AdaptiveEveConfig(
            blocks=1,
            initial_exploration_rate=1.0,
            minimum_exploration_rate=0.0,
            exploration_decay=0.5,
        ),
        protocol=DeterministicEnvironment(),
        actions=(EveAction(name="no_attack", kind="none"),),
    )
    first = AdaptiveEveTrainer(runner).train(
        _scenario(),
        config=AdaptiveEveTrainingConfig(episodes=1, blocks_per_episode=1),
    )
    completed = []

    second = AdaptiveEveTrainer(runner).train(
        _scenario(),
        config=AdaptiveEveTrainingConfig(episodes=1, blocks_per_episode=1),
        initial_policy=first.policy,
        on_block_completed=completed.append,
    )

    assert completed[0].q_value_before != 0.0
    assert completed[0].decision.epsilon == pytest.approx(0.5)
    assert second.total_steps == 2
    assert second.policy.training_episodes == 2
    assert second.policy.parent_policy_digest == first.policy.policy_digest


def test_frozen_evaluation_has_no_exploration_update_or_random_tie_break() -> None:
    scenario = _scenario()
    no_attack, probe = _actions()
    actions = (probe, no_attack)
    state = "qber:unknown|gain:unknown|source:single_photon"
    artifact = AdaptiveEvePolicyArtifact.create(
        scenario=scenario,
        actions=actions,
        learner_config=AdaptiveEveConfig(blocks=1, policy_seed=3),
        q_table={state: {"no_attack": 0.5, "probe": 0.5}},
        policy_seed=3,
        completed_steps=1,
        training_episodes=1,
    )
    completed: list[tuple[str, object]] = []
    evaluator = AdaptiveEveEvaluator(
        AdaptiveEveRunner(
            config=AdaptiveEveConfig(blocks=1),
            protocol=DeterministicEnvironment(),
            actions=actions,
        ),
    )

    result = evaluator.evaluate(
        scenario,
        policy=artifact,
        config=AdaptiveEveEvaluationConfig(
            episodes=2,
            blocks_per_episode=1,
            fixed_action_names=(),
            include_random_uniform=False,
            include_public_heuristic=False,
            retain_block_traces=True,
        ),
        on_block_completed=lambda agent_id, block: completed.append((agent_id, block)),
    )

    frozen_blocks = [
        block
        for agent_id, block in completed
        if agent_id == "adaptive_frozen"
    ]
    assert len(frozen_blocks) == 2
    assert all(block.decision.action.name == "probe" for block in frozen_blocks)
    assert all(block.decision.epsilon == 0.0 for block in frozen_blocks)
    assert all(block.decision.mode == "exploit" for block in frozen_blocks)
    assert all(block.q_value_after == block.q_value_before for block in frozen_blocks)
    assert result.agent_ids == ("adaptive_frozen",)
    assert artifact.q_table[state]["no_attack"] == pytest.approx(0.5)


def test_frozen_policy_uses_no_attack_for_an_unknown_state_without_mutating() -> None:
    scenario = _scenario()
    no_attack, probe = _actions()
    artifact = AdaptiveEvePolicyArtifact.create(
        scenario=scenario,
        actions=(probe, no_attack),
        learner_config=AdaptiveEveConfig(blocks=1),
        q_table={},
        policy_seed=1,
        completed_steps=0,
        training_episodes=0,
    )
    policy = FrozenEvePolicy.from_artifact(artifact)
    before = policy.snapshot()

    decision = policy.choose_action(
        EveObservation.initial(scenario, config=artifact.learner_config),
        block_index=0,
        allowed_actions=artifact.actions,
    )

    assert decision.action.name == "no_attack"
    assert decision.epsilon == 0.0
    assert policy.snapshot() == before == {}


def test_frozen_evaluation_does_not_learn_from_repeated_public_aborts() -> None:
    scenario = _scenario()
    no_attack = EveAction(name="no_attack", kind="none")
    loud = EveAction(
        name="loud",
        kind="intercept_resend",
        intercept_probability=1.0,
    )
    actions = (no_attack, loud)
    q_table = {
        f"qber:{qber}|gain:{gain}|source:single_photon": {
            "no_attack": 0.0,
            "loud": 0.1,
        }
        for qber, gain in (
            ("unknown", "unknown"),
            ("aborted", "unknown"),
            ("aborted", "stable"),
        )
    }
    artifact = AdaptiveEvePolicyArtifact.create(
        scenario=scenario,
        actions=actions,
        learner_config=AdaptiveEveConfig(
            blocks=4,
            learning_rate=1.0,
            discount_factor=0.0,
        ),
        q_table=q_table,
        policy_seed=2,
        completed_steps=4,
        training_episodes=1,
    )
    completed = []

    AdaptiveEveEvaluator(
        AdaptiveEveRunner(
            config=artifact.learner_config,
            protocol=DeterministicEnvironment(),
            actions=actions,
        ),
    ).evaluate(
        scenario,
        policy=artifact,
        config=AdaptiveEveEvaluationConfig(
            episodes=1,
            blocks_per_episode=4,
            fixed_action_names=(),
            include_random_uniform=False,
            include_public_heuristic=False,
        ),
        on_block_completed=lambda agent_id, block: completed.append(block),
    )

    assert [block.decision.action.name for block in completed] == ["loud"] * 4
    assert all(block.observation.aborted for block in completed)
    assert all(block.q_value_after == block.q_value_before for block in completed)
    assert artifact.q_table == q_table


def test_evaluation_agents_share_environment_seeds_and_use_canonical_ids() -> None:
    scenario = _scenario(seed=91)
    actions = _actions()
    state = "qber:unknown|gain:unknown|source:single_photon"
    artifact = AdaptiveEvePolicyArtifact.create(
        scenario=scenario,
        actions=actions,
        learner_config=AdaptiveEveConfig(blocks=2),
        q_table={state: {"no_attack": 1.0, "probe": 0.0}},
        policy_seed=5,
        completed_steps=2,
        training_episodes=1,
    )

    result = AdaptiveEveEvaluator(
        AdaptiveEveRunner(
            config=AdaptiveEveConfig(blocks=2),
            protocol=DeterministicEnvironment(),
            actions=actions,
        ),
    ).evaluate(
        scenario,
        policy=artifact,
        config=AdaptiveEveEvaluationConfig(
            episodes=2,
            blocks_per_episode=2,
        ),
    )

    assert result.agent_ids == (
        "adaptive_frozen",
        "fixed:no_attack",
        "fixed:probe",
        "random_uniform",
        "public_heuristic",
    )
    for episode_index in range(2):
        rows = [row for row in result.episodes if row.episode_index == episode_index]
        assert len({row.block_seeds for row in rows}) == 1


def test_episode_metrics_do_not_count_undecidable_as_a_non_abort() -> None:
    scenario = _scenario()
    actions = (EveAction(name="no_attack", kind="none"),)
    artifact = AdaptiveEvePolicyArtifact.create(
        scenario=scenario,
        actions=actions,
        learner_config=AdaptiveEveConfig(blocks=2),
        q_table={},
        policy_seed=5,
        completed_steps=0,
        training_episodes=0,
    )

    result = AdaptiveEveEvaluator(
        AdaptiveEveRunner(
            config=AdaptiveEveConfig(blocks=2),
            protocol=DeterministicEnvironment(empty=True),
            actions=actions,
        ),
    ).evaluate(
        scenario,
        policy=artifact,
        config=AdaptiveEveEvaluationConfig(
            episodes=1,
            blocks_per_episode=2,
            fixed_action_names=(),
            include_random_uniform=False,
            include_public_heuristic=False,
        ),
    )

    metrics = result.episodes[0].metrics
    assert metrics.eve_information_fraction is None
    assert metrics.public_abort_fraction is None
    assert metrics.undecidable_block_count == 2
    assert metrics.sifted_total == 0
    assert metrics.block_count == 2


def test_episode_metrics_use_sifted_weighting_and_public_decisions_only() -> None:
    scenario = _scenario()
    actions = (EveAction(name="no_attack", kind="none"),)
    artifact = AdaptiveEvePolicyArtifact.create(
        scenario=scenario,
        actions=actions,
        learner_config=AdaptiveEveConfig(blocks=3),
        q_table={},
        policy_seed=5,
        completed_steps=0,
        training_episodes=0,
    )

    result = AdaptiveEveEvaluator(
        AdaptiveEveRunner(
            config=AdaptiveEveConfig(blocks=3),
            protocol=SequencedMetricEnvironment(),
            actions=actions,
        ),
    ).evaluate(
        scenario,
        policy=artifact,
        config=AdaptiveEveEvaluationConfig(
            episodes=1,
            blocks_per_episode=3,
            fixed_action_names=(),
            include_random_uniform=False,
            include_public_heuristic=False,
        ),
    )

    metrics = result.episodes[0].metrics
    assert metrics.eve_information_fraction == pytest.approx(11 / 101)
    assert metrics.public_abort_fraction == pytest.approx(0.5)
    assert metrics.undecidable_block_count == 1
    assert metrics.sifted_total == 101


def test_baselines_are_reproducible_and_public_heuristic_is_public() -> None:
    scenario = _scenario()
    no_attack = EveAction(name="no_attack", kind="none")
    probe = EveAction(
        name="probe",
        kind="intercept_resend",
        intercept_probability=0.1,
    )
    strong = EveAction(
        name="strong",
        kind="intercept_resend",
        intercept_probability=0.8,
    )
    actions = (no_attack, probe, strong)
    initial = EveObservation.initial(scenario, config=AdaptiveEveConfig(blocks=1))
    safe = replace(initial, qber_band="safe", gain_trend="stable")
    watch = replace(initial, qber_band="watch", gain_trend="stable")
    down = replace(initial, qber_band="safe", gain_trend="down")

    fixed = FixedEvePolicy(actions=actions, action_name="probe", seed=1)
    assert fixed.choose_action(
        safe,
        block_index=0,
        allowed_actions=actions,
    ).action.name == "probe"
    first_random = RandomUniformEvePolicy(actions=actions, seed=91)
    second_random = RandomUniformEvePolicy(actions=actions, seed=91)
    first_sequence = [
        first_random.choose_action(
            safe,
            block_index=index,
            allowed_actions=actions,
        ).action.name
        for index in range(8)
    ]
    second_sequence = [
        second_random.choose_action(
            safe,
            block_index=index,
            allowed_actions=actions,
        ).action.name
        for index in range(8)
    ]
    assert first_sequence == second_sequence
    heuristic = PublicHeuristicEvePolicy(actions=actions, seed=4)
    assert heuristic.choose_action(
        initial,
        block_index=0,
        allowed_actions=actions,
    ).action.name == "no_attack"
    assert heuristic.choose_action(
        safe,
        block_index=1,
        allowed_actions=actions,
    ).action.name == "strong"
    assert heuristic.choose_action(
        watch,
        block_index=2,
        allowed_actions=actions,
    ).action.name == "probe"
    assert heuristic.choose_action(
        down,
        block_index=3,
        allowed_actions=actions,
    ).action.name == "no_attack"


def test_study_result_is_api_ready_and_keeps_policy_at_the_top_level() -> None:
    runner = AdaptiveEveRunner(
        config=AdaptiveEveConfig(blocks=1, policy_seed=11),
        protocol=DeterministicEnvironment(),
        actions=_actions(),
    )
    study = AdaptiveEveStudyRunner(runner).run(
        _scenario(),
        config=AdaptiveEveStudyConfig(
            training=AdaptiveEveTrainingConfig(episodes=1, blocks_per_episode=1),
            evaluation=AdaptiveEveEvaluationConfig(
                episodes=1,
                blocks_per_episode=1,
                fixed_action_names=("no_attack",),
                include_random_uniform=False,
                include_public_heuristic=True,
            ),
        ),
    )

    payload = study.to_dict()
    assert payload["schema_version"] == 1
    assert set(payload) >= {"training", "evaluation", "policy"}
    assert payload["policy"]["policy_digest"] == study.policy.policy_digest
    assert payload["training"]["episodes"][0]["metrics"]["block_count"] == 1
    assert payload["evaluation"]["agent_ids"] == [
        "adaptive_frozen",
        "fixed:no_attack",
        "public_heuristic",
    ]
    training_seeds = set(study.training.episodes[0].block_seeds)
    evaluation_seeds = {
        seed
        for episode in study.evaluation.episodes
        for seed in episode.block_seeds
    }
    assert training_seeds.isdisjoint(evaluation_seeds)


def test_training_cancellation_preserves_completed_block_callbacks() -> None:
    completed = []
    checks = 0

    def cancellation_check() -> None:
        nonlocal checks
        checks += 1
        if checks == 3:
            raise RuntimeError("cancel training")

    with pytest.raises(RuntimeError, match="cancel training"):
        AdaptiveEveTrainer(
            AdaptiveEveRunner(
                config=AdaptiveEveConfig(blocks=2, policy_seed=7),
                protocol=DeterministicEnvironment(),
                actions=(EveAction(name="no_attack", kind="none"),),
            ),
        ).train(
            _scenario(),
            config=AdaptiveEveTrainingConfig(episodes=2, blocks_per_episode=2),
            cancellation_check=cancellation_check,
            on_block_completed=completed.append,
        )

    assert [(block.episode_index, block.block_index) for block in completed] == [
        (0, 0),
        (0, 1),
    ]


def test_evaluation_cancellation_preserves_completed_block_callbacks() -> None:
    scenario = _scenario()
    actions = (EveAction(name="no_attack", kind="none"),)
    artifact = AdaptiveEvePolicyArtifact.create(
        scenario=scenario,
        actions=actions,
        learner_config=AdaptiveEveConfig(blocks=2),
        q_table={},
        policy_seed=1,
        completed_steps=0,
        training_episodes=0,
    )
    completed = []
    checks = 0

    def cancellation_check() -> None:
        nonlocal checks
        checks += 1
        if checks == 3:
            raise RuntimeError("cancel evaluation")

    with pytest.raises(RuntimeError, match="cancel evaluation"):
        AdaptiveEveEvaluator(
            AdaptiveEveRunner(
                config=AdaptiveEveConfig(blocks=2),
                protocol=DeterministicEnvironment(),
                actions=actions,
            ),
        ).evaluate(
            scenario,
            policy=artifact,
            config=AdaptiveEveEvaluationConfig(
                episodes=2,
                blocks_per_episode=2,
                fixed_action_names=(),
                include_random_uniform=False,
                include_public_heuristic=False,
            ),
            cancellation_check=cancellation_check,
            on_block_completed=lambda agent_id, block: completed.append(block),
        )

    assert [(block.episode_index, block.block_index) for block in completed] == [
        (0, 0),
        (0, 1),
    ]
