"""Explainable tabular Q-learning for EVE across completed BB84 blocks.

One learning step is one complete BB84 block.  EVE may therefore adapt only
after Alice and Bob's public post-processing transcript exists; this module
never exposes the simulator-only full-key QBER as an online observation.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, Literal, Protocol

from qiskit_qkd._json import JSONObject, normalize_json_object
from qiskit_qkd._validation import (
    reject_unknown_fields,
    require_finite_number,
    require_non_empty_str,
    require_non_negative_int,
    require_non_negative_number,
    require_positive_int,
    require_probability,
)
from qiskit_qkd.config import EveConfig, Scenario
from qiskit_qkd.results import SimulationResult

EveKind = Literal["none", "intercept_resend", "photon_number_splitting"]
DecisionMode = Literal["explore", "exploit"]
QberBand = Literal["unknown", "safe", "watch", "critical", "aborted"]
GainTrend = Literal["unknown", "down", "stable", "up"]
WEAK_COHERENT_SOURCE_KINDS = frozenset(
    {"weak_coherent", "decoy_weak_coherent"},
)


class BB84Runner(Protocol):
    def run(self, scenario: Scenario, backend: Any | None = None) -> SimulationResult:
        """Run one complete BB84 block."""
        ...


class EvePolicySelector(Protocol):
    """Internal selection surface shared by learned and frozen policies."""

    actions: tuple[EveAction, ...]
    seed: int

    def choose_action(
        self,
        observation: EveObservation,
        *,
        block_index: int,
        allowed_actions: Sequence[EveAction],
        exploration_step: int | None = None,
    ) -> EveDecision: ...

    def snapshot(self) -> dict[str, dict[str, float]]: ...

    def learned_policy(self) -> dict[str, str]: ...


BackendFactory = Callable[[Scenario], Any]
CancellationCheck = Callable[[], None]
BlockCompletedCallback = Callable[["AdaptiveEveBlock"], None]


@dataclass(frozen=True, slots=True)
class EveAction:
    """One bounded EVE strategy available to the learning policy."""

    name: str
    kind: EveKind
    intercept_probability: float = 0.0
    pns_split_probability: float = 1.0
    pns_block_single_photon_probability: float = 0.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", require_non_empty_str("name", self.name))
        kind = require_non_empty_str("kind", self.kind).lower()
        if kind not in {"none", "intercept_resend", "photon_number_splitting"}:
            raise ValueError(
                "kind must be none, intercept_resend, or photon_number_splitting",
            )
        object.__setattr__(self, "kind", kind)
        object.__setattr__(
            self,
            "intercept_probability",
            require_probability(
                "intercept_probability",
                self.intercept_probability,
            ),
        )
        object.__setattr__(
            self,
            "pns_split_probability",
            require_probability(
                "pns_split_probability",
                self.pns_split_probability,
            ),
        )
        object.__setattr__(
            self,
            "pns_block_single_photon_probability",
            require_probability(
                "pns_block_single_photon_probability",
                self.pns_block_single_photon_probability,
            ),
        )

    def compatible_with(self, scenario: Scenario) -> bool:
        """Return whether the scenario can execute this action meaningfully."""

        if self.kind != "photon_number_splitting":
            return True
        return scenario.source.kind in WEAK_COHERENT_SOURCE_KINDS

    def to_eve_config(self, *, attack_position: str) -> EveConfig:
        """Build the existing validated EveConfig without moving EVE."""

        return EveConfig(
            kind=self.kind,
            intercept_probability=self.intercept_probability,
            pns_split_probability=self.pns_split_probability,
            pns_block_single_photon_probability=(
                self.pns_block_single_photon_probability
            ),
            attack_position=attack_position,
        )

    def to_dict(self) -> JSONObject:
        return {
            "name": self.name,
            "kind": self.kind,
            "intercept_probability": self.intercept_probability,
            "pns_split_probability": self.pns_split_probability,
            "pns_block_single_photon_probability": (
                self.pns_block_single_photon_probability
            ),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> EveAction:
        if not isinstance(value, Mapping):
            raise TypeError("EveAction payload must be a mapping")
        reject_unknown_fields(
            "EveAction",
            value,
            {
                "name",
                "kind",
                "intercept_probability",
                "pns_split_probability",
                "pns_block_single_photon_probability",
            },
        )
        return cls(
            name=value["name"],
            kind=value["kind"],
            intercept_probability=value.get("intercept_probability", 0.0),
            pns_split_probability=value.get("pns_split_probability", 1.0),
            pns_block_single_photon_probability=value.get(
                "pns_block_single_photon_probability",
                0.0,
            ),
        )


@dataclass(frozen=True, slots=True)
class AdaptiveEveConfig:
    """Learning, exploration, state-binning, and reward configuration."""

    blocks: int = 24
    learning_rate: float = 0.35
    discount_factor: float = 0.80
    initial_exploration_rate: float = 0.65
    minimum_exploration_rate: float = 0.05
    exploration_decay: float = 0.92
    safe_qber_ratio: float = 0.60
    critical_qber_ratio: float = 0.90
    gain_drop_tolerance: float = 0.10
    information_reward_weight: float = 1.0
    qber_risk_penalty_weight: float = 0.35
    abort_penalty_weight: float = 1.0
    gain_drop_penalty_weight: float = 0.20
    policy_seed: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "blocks", require_positive_int("blocks", self.blocks))
        for name in (
            "learning_rate",
            "discount_factor",
            "initial_exploration_rate",
            "minimum_exploration_rate",
            "exploration_decay",
            "safe_qber_ratio",
            "critical_qber_ratio",
            "gain_drop_tolerance",
        ):
            object.__setattr__(
                self,
                name,
                require_probability(name, getattr(self, name)),
            )
        if self.minimum_exploration_rate > self.initial_exploration_rate:
            raise ValueError(
                "minimum_exploration_rate must not exceed "
                "initial_exploration_rate",
            )
        if self.safe_qber_ratio >= self.critical_qber_ratio:
            raise ValueError(
                "safe_qber_ratio must be lower than critical_qber_ratio",
            )
        for name in (
            "information_reward_weight",
            "qber_risk_penalty_weight",
            "abort_penalty_weight",
            "gain_drop_penalty_weight",
        ):
            object.__setattr__(
                self,
                name,
                require_non_negative_number(name, getattr(self, name)),
            )
        if not any(
            getattr(self, name) > 0.0
            for name in (
                "information_reward_weight",
                "qber_risk_penalty_weight",
                "abort_penalty_weight",
                "gain_drop_penalty_weight",
            )
        ):
            raise ValueError("at least one reward or penalty weight must be positive")
        if self.policy_seed is not None:
            object.__setattr__(
                self,
                "policy_seed",
                require_non_negative_int("policy_seed", self.policy_seed),
            )

    def exploration_rate(self, block_index: int) -> float:
        index = require_non_negative_int("block_index", block_index)
        decayed = self.initial_exploration_rate * self.exploration_decay**index
        return max(self.minimum_exploration_rate, decayed)

    def to_dict(self) -> JSONObject:
        return {
            "blocks": self.blocks,
            "learning_rate": self.learning_rate,
            "discount_factor": self.discount_factor,
            "initial_exploration_rate": self.initial_exploration_rate,
            "minimum_exploration_rate": self.minimum_exploration_rate,
            "exploration_decay": self.exploration_decay,
            "safe_qber_ratio": self.safe_qber_ratio,
            "critical_qber_ratio": self.critical_qber_ratio,
            "gain_drop_tolerance": self.gain_drop_tolerance,
            "information_reward_weight": self.information_reward_weight,
            "qber_risk_penalty_weight": self.qber_risk_penalty_weight,
            "abort_penalty_weight": self.abort_penalty_weight,
            "gain_drop_penalty_weight": self.gain_drop_penalty_weight,
            "policy_seed": self.policy_seed,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> AdaptiveEveConfig:
        if not isinstance(value, Mapping):
            raise TypeError("AdaptiveEveConfig payload must be a mapping")
        reject_unknown_fields(
            "AdaptiveEveConfig",
            value,
            {
                "blocks",
                "learning_rate",
                "discount_factor",
                "initial_exploration_rate",
                "minimum_exploration_rate",
                "exploration_decay",
                "safe_qber_ratio",
                "critical_qber_ratio",
                "gain_drop_tolerance",
                "information_reward_weight",
                "qber_risk_penalty_weight",
                "abort_penalty_weight",
                "gain_drop_penalty_weight",
                "policy_seed",
            },
        )
        return cls(**dict(value))


@dataclass(frozen=True, slots=True)
class EveObservation:
    """Public evidence available after one complete BB84 block."""

    public_qber: float | None
    qber_method: str
    qber_sample_size: int
    threshold: float | None
    threshold_exceeded: bool | None
    aborted: bool
    qber_band: QberBand
    gain: float | None
    gain_trend: GainTrend
    sifted_fraction: float | None
    key_status: str
    source_kind: str
    supports_pns: bool

    @property
    def state_key(self) -> str:
        source_mode = "weak_coherent" if self.supports_pns else "single_photon"
        return (
            f"qber:{self.qber_band}|gain:{self.gain_trend}|source:{source_mode}"
        )

    @classmethod
    def initial(
        cls,
        scenario: Scenario,
        *,
        config: AdaptiveEveConfig,
    ) -> EveObservation:
        if not isinstance(scenario, Scenario):
            raise TypeError("scenario must be a Scenario")
        if not isinstance(config, AdaptiveEveConfig):
            raise TypeError("config must be an AdaptiveEveConfig")
        return cls(
            public_qber=None,
            qber_method="unavailable",
            qber_sample_size=0,
            threshold=scenario.post_processing.qber_abort_threshold,
            threshold_exceeded=None,
            aborted=False,
            qber_band="unknown",
            gain=None,
            gain_trend="unknown",
            sifted_fraction=None,
            key_status="not_observed",
            source_kind=scenario.source.kind,
            supports_pns=scenario.source.kind in WEAK_COHERENT_SOURCE_KINDS,
        )

    @classmethod
    def from_result(
        cls,
        result: SimulationResult,
        *,
        previous: EveObservation | None,
        config: AdaptiveEveConfig,
    ) -> EveObservation:
        if not isinstance(result, SimulationResult):
            raise TypeError("result must be a SimulationResult")
        if previous is not None and not isinstance(previous, EveObservation):
            raise TypeError("previous must be an EveObservation or None")
        if not isinstance(config, AdaptiveEveConfig):
            raise TypeError("config must be an AdaptiveEveConfig")

        assessment = result.assessment
        revealed = assessment.qber_method == "revealed_sample"
        public_qber = assessment.qber_value if revealed else None
        decision_is_public = (
            revealed and assessment.threshold_decision_source == "classical_estimate"
        )
        threshold_exceeded = (
            assessment.threshold_exceeded if decision_is_public else None
        )
        gain = _optional_probability("gain", result.metrics.gain)
        previous_gain = None if previous is None else previous.gain
        detected = result.metrics.detected
        sifted_fraction = (
            result.metrics.sifted / detected if detected > 0 else None
        )
        return cls(
            public_qber=public_qber,
            qber_method=assessment.qber_method if revealed else "unavailable",
            qber_sample_size=assessment.sample_size if revealed else 0,
            threshold=assessment.threshold,
            threshold_exceeded=threshold_exceeded,
            aborted=threshold_exceeded is True,
            qber_band=_qber_band(
                public_qber,
                threshold=assessment.threshold,
                threshold_exceeded=threshold_exceeded,
                config=config,
            ),
            gain=gain,
            gain_trend=_gain_trend(
                previous_gain,
                gain,
                tolerance=config.gain_drop_tolerance,
            ),
            sifted_fraction=sifted_fraction,
            key_status=(
                "not_observed"
                if assessment.qber_method == "full_sifted_key_diagnostic"
                else assessment.key_status
            ),
            source_kind=result.scenario.source.kind,
            supports_pns=(
                result.scenario.source.kind in WEAK_COHERENT_SOURCE_KINDS
            ),
        )

    def to_dict(self) -> JSONObject:
        return {
            "state": self.state_key,
            "public_qber": self.public_qber,
            "qber_method": self.qber_method,
            "qber_sample_size": self.qber_sample_size,
            "threshold": self.threshold,
            "threshold_exceeded": self.threshold_exceeded,
            "aborted": self.aborted,
            "qber_band": self.qber_band,
            "gain": self.gain,
            "gain_trend": self.gain_trend,
            "sifted_fraction": self.sifted_fraction,
            "key_status": self.key_status,
            "source_kind": self.source_kind,
            "supports_pns": self.supports_pns,
        }


@dataclass(frozen=True, slots=True)
class EveDecision:
    """Action selection plus an explanation suitable for a future panel."""

    action: EveAction
    mode: DecisionMode
    epsilon: float
    q_value: float
    reason: str

    def to_dict(self) -> JSONObject:
        return {
            "action": self.action.to_dict(),
            "mode": self.mode,
            "epsilon": self.epsilon,
            "q_value": self.q_value,
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class EveReward:
    """Auditable reward decomposition; penalties are stored as magnitudes."""

    information_reward: float
    qber_risk_penalty: float
    abort_penalty: float
    gain_drop_penalty: float
    total: float
    reason: str

    def to_dict(self) -> JSONObject:
        return {
            "information_reward": self.information_reward,
            "qber_risk_penalty": self.qber_risk_penalty,
            "abort_penalty": self.abort_penalty,
            "gain_drop_penalty": self.gain_drop_penalty,
            "total": self.total,
            "reason": self.reason,
        }


class QLearningEvePolicy:
    """Seeded epsilon-greedy tabular Q-learning policy."""

    def __init__(
        self,
        *,
        actions: Sequence[EveAction],
        config: AdaptiveEveConfig,
        seed: int,
    ) -> None:
        self.actions = _normalize_actions(actions)
        if not isinstance(config, AdaptiveEveConfig):
            raise TypeError("config must be an AdaptiveEveConfig")
        self.config = config
        self.seed = require_non_negative_int("seed", seed)
        self._rng = random.Random(self.seed)
        self._q_table: dict[str, dict[str, float]] = {}
        self._actions_by_name = {action.name: action for action in self.actions}

    def choose_action(
        self,
        observation: EveObservation,
        *,
        block_index: int,
        allowed_actions: Sequence[EveAction],
        exploration_step: int | None = None,
    ) -> EveDecision:
        if not isinstance(observation, EveObservation):
            raise TypeError("observation must be an EveObservation")
        validated_block_index = require_non_negative_int(
            "block_index",
            block_index,
        )
        allowed = self._require_known_actions(allowed_actions)
        epsilon_index = (
            validated_block_index
            if exploration_step is None
            else require_non_negative_int("exploration_step", exploration_step)
        )
        epsilon = self.config.exploration_rate(epsilon_index)
        state_values = self._ensure_state(observation.state_key)
        explore = epsilon > 0.0 and self._rng.random() < epsilon
        if explore:
            action = self._rng.choice(allowed)
            mode: DecisionMode = "explore"
            reason = (
                f"Exploration sampled {action.name!r} at epsilon={epsilon:.4f} "
                f"for state {observation.state_key!r}."
            )
        else:
            best_value = max(state_values[action.name] for action in allowed)
            candidates = tuple(
                action
                for action in allowed
                if math.isclose(
                    state_values[action.name],
                    best_value,
                    rel_tol=1e-12,
                    abs_tol=1e-12,
                )
            )
            action = self._rng.choice(candidates)
            mode = "exploit"
            reason = (
                f"Exploitation selected {action.name!r}, tied for the highest "
                f"learned Q-value {best_value:.6f} in state "
                f"{observation.state_key!r}."
            )
        return EveDecision(
            action=action,
            mode=mode,
            epsilon=epsilon,
            q_value=state_values[action.name],
            reason=reason,
        )

    @classmethod
    def from_snapshot(
        cls,
        *,
        actions: Sequence[EveAction],
        config: AdaptiveEveConfig,
        seed: int,
        q_table: Mapping[str, Mapping[str, int | float]],
    ) -> QLearningEvePolicy:
        """Create a warm-start policy from a strictly validated Q-table."""

        policy = cls(actions=actions, config=config, seed=seed)
        if not isinstance(q_table, Mapping):
            raise TypeError("q_table must be a mapping")
        action_names = {action.name for action in policy.actions}
        restored: dict[str, dict[str, float]] = {}
        for state, values in q_table.items():
            if not isinstance(state, str) or not state:
                raise TypeError("q_table state keys must be non-empty strings")
            if not isinstance(values, Mapping):
                raise TypeError(f"q_table[{state!r}] must be a mapping")
            if set(values) != action_names:
                raise ValueError(
                    f"q_table[{state!r}] actions must exactly match the catalog",
                )
            restored[state] = {
                name: require_finite_number(
                    f"q_table[{state!r}][{name!r}]",
                    values[name],
                )
                for name in sorted(action_names)
            }
        policy._q_table = restored
        return policy

    def update(
        self,
        *,
        observation: EveObservation,
        action: EveAction,
        reward: float,
        next_observation: EveObservation,
        allowed_next_actions: Sequence[EveAction],
        terminal: bool,
    ) -> tuple[float, float]:
        if not isinstance(observation, EveObservation):
            raise TypeError("observation must be an EveObservation")
        if not isinstance(next_observation, EveObservation):
            raise TypeError("next_observation must be an EveObservation")
        known_action = self._actions_by_name.get(action.name)
        if known_action != action:
            raise ValueError(f"unknown or inconsistent action {action.name!r}")
        reward_value = require_finite_number("reward", reward)
        state_values = self._ensure_state(observation.state_key)
        q_before = state_values[action.name]
        if terminal:
            future_value = 0.0
        else:
            allowed = self._require_known_actions(allowed_next_actions)
            next_values = self._ensure_state(next_observation.state_key)
            future_value = max(next_values[item.name] for item in allowed)
        target = reward_value + self.config.discount_factor * future_value
        q_after = q_before + self.config.learning_rate * (target - q_before)
        if not math.isfinite(q_after):
            raise ValueError("Q-learning update produced a non-finite value")
        state_values[action.name] = q_after
        return q_before, q_after

    def snapshot(self) -> dict[str, dict[str, float]]:
        return {
            state: {
                action: values[action]
                for action in sorted(values)
            }
            for state, values in sorted(self._q_table.items())
        }

    def learned_policy(self) -> dict[str, str]:
        learned: dict[str, str] = {}
        for state, values in sorted(self._q_table.items()):
            best_value = max(values.values())
            learned[state] = next(
                action.name
                for action in self.actions
                if math.isclose(
                    values[action.name],
                    best_value,
                    rel_tol=1e-12,
                    abs_tol=1e-12,
                )
            )
        return learned

    def _ensure_state(self, state: str) -> dict[str, float]:
        return self._q_table.setdefault(
            state,
            {action.name: 0.0 for action in self.actions},
        )

    def _require_known_actions(
        self,
        actions: Sequence[EveAction],
    ) -> tuple[EveAction, ...]:
        normalized = _normalize_actions(actions)
        for action in normalized:
            if self._actions_by_name.get(action.name) != action:
                raise ValueError(f"action {action.name!r} is not in the policy catalog")
        return normalized


@dataclass(frozen=True, slots=True)
class AdaptiveEveBlock:
    """One completed learning transition and its underlying simulation."""

    block_index: int
    seed: int
    state_before: str
    state_after: str
    decision: EveDecision
    observation: EveObservation
    reward: EveReward
    q_value_before: float
    q_value_after: float
    result: SimulationResult
    episode_index: int = 0
    global_step: int | None = None
    learning_applied: bool = True

    def to_dict(self) -> JSONObject:
        return {
            "block_index": self.block_index,
            "seed": self.seed,
            "state_before": self.state_before,
            "state_after": self.state_after,
            "decision": self.decision.to_dict(),
            "observation": self.observation.to_dict(),
            "reward": self.reward.to_dict(),
            "q_value_before": self.q_value_before,
            "q_value_after": self.q_value_after,
            "episode_index": self.episode_index,
            "global_step": self.global_step,
            "learning_applied": self.learning_applied,
            "result_summary": {
                "scenario_digest": self.result.scenario.digest(),
                "sifted": self.result.metrics.sifted,
                "gain": self.result.metrics.gain,
                "public_qber": self.observation.public_qber,
                "qber_sample_size": self.observation.qber_sample_size,
                "threshold_exceeded": self.observation.threshold_exceeded,
                "key_status": self.observation.key_status,
                "eve_information_estimate": (
                    self.result.metrics.eve_information_estimate
                ),
            },
        }


@dataclass(frozen=True, slots=True)
class AdaptiveEveResult:
    """Complete learning trace with a compact serializable policy snapshot."""

    base_scenario: Scenario
    config: AdaptiveEveConfig
    actions: tuple[EveAction, ...]
    blocks: tuple[AdaptiveEveBlock, ...]
    q_table: Mapping[str, Mapping[str, float]]
    learned_policy: Mapping[str, str]
    policy_seed: int
    algorithm: str = "tabular_q_learning"
    phase: Literal["training", "evaluation"] = "training"
    learning_applied: bool = True
    policy_digest: str | None = None

    @property
    def total_reward(self) -> float:
        return math.fsum(block.reward.total for block in self.blocks)

    @property
    def abort_count(self) -> int:
        return sum(block.observation.aborted for block in self.blocks)

    def to_dict(self) -> JSONObject:
        payload = {
            "algorithm": self.algorithm,
            "phase": self.phase,
            "learning_applied": self.learning_applied,
            "policy_digest": self.policy_digest,
            "policy_seed": self.policy_seed,
            "base_scenario": self.base_scenario.to_dict(),
            "base_scenario_digest": self.base_scenario.digest(),
            "config": self.config.to_dict(),
            "actions": [action.to_dict() for action in self.actions],
            "blocks": [block.to_dict() for block in self.blocks],
            "q_table": {
                str(state): {
                    str(action): float(value)
                    for action, value in values.items()
                }
                for state, values in self.q_table.items()
            },
            "learned_policy": dict(self.learned_policy),
            "summary": {
                "block_count": len(self.blocks),
                "abort_count": self.abort_count,
                "total_reward": self.total_reward,
            },
        }
        return normalize_json_object(payload, path="adaptive_eve_result")


class AdaptiveEveRunner:
    """Run and learn from a sequence of independent, complete BB84 blocks."""

    def __init__(
        self,
        *,
        config: AdaptiveEveConfig | None = None,
        protocol: BB84Runner | None = None,
        actions: Sequence[EveAction] | None = None,
    ) -> None:
        self.config = config or AdaptiveEveConfig()
        if not isinstance(self.config, AdaptiveEveConfig):
            raise TypeError("config must be an AdaptiveEveConfig")
        if protocol is None:
            from qiskit_qkd.protocols import BB84Protocol

            protocol = BB84Protocol()
        self.protocol = protocol
        self._configured_actions = (
            None if actions is None else _normalize_actions(actions)
        )

    def run(
        self,
        scenario: Scenario,
        *,
        backend_factory: BackendFactory | None = None,
        cancellation_check: CancellationCheck | None = None,
        on_block_completed: BlockCompletedCallback | None = None,
    ) -> AdaptiveEveResult:
        _require_adaptive_scenario(scenario)
        allowed_actions = self.compatible_actions(scenario)
        policy_seed = (
            scenario.seed + 0xAD0E
            if self.config.policy_seed is None
            else self.config.policy_seed
        )
        policy = QLearningEvePolicy(
            actions=allowed_actions,
            config=self.config,
            seed=policy_seed,
        )
        return self._run_episode(
            scenario,
            policy=policy,
            adaptive_config=self.config,
            block_seeds=tuple(
                scenario.seed + block_index
                for block_index in range(self.config.blocks)
            ),
            episode_index=0,
            global_step_offset=0,
            learning_applied=True,
            phase="training",
            backend_factory=backend_factory,
            cancellation_check=cancellation_check,
            on_block_completed=on_block_completed,
        )

    def compatible_actions(self, scenario: Scenario) -> tuple[EveAction, ...]:
        """Return the configured actions that the scenario can execute."""

        _require_adaptive_scenario(scenario)
        actions = self._configured_actions or default_eve_actions(scenario)
        allowed_actions = tuple(
            action for action in actions if action.compatible_with(scenario)
        )
        if not allowed_actions:
            raise ValueError("no configured EVE action is compatible with the scenario")
        return allowed_actions

    def _run_episode(
        self,
        scenario: Scenario,
        *,
        policy: EvePolicySelector,
        adaptive_config: AdaptiveEveConfig,
        block_seeds: Sequence[int],
        episode_index: int,
        global_step_offset: int,
        learning_applied: bool,
        phase: Literal["training", "evaluation"],
        policy_digest: str | None = None,
        backend_factory: BackendFactory | None = None,
        cancellation_check: CancellationCheck | None = None,
        on_block_completed: BlockCompletedCallback | None = None,
    ) -> AdaptiveEveResult:
        """Execute one complete episode without hiding policy lifecycle state."""

        _require_adaptive_scenario(scenario)
        if not isinstance(adaptive_config, AdaptiveEveConfig):
            raise TypeError("adaptive_config must be an AdaptiveEveConfig")
        episode = require_non_negative_int("episode_index", episode_index)
        step_offset = require_non_negative_int(
            "global_step_offset",
            global_step_offset,
        )
        seeds = tuple(
            require_non_negative_int(f"block_seeds[{index}]", seed)
            for index, seed in enumerate(block_seeds)
        )
        if not seeds:
            raise ValueError("block_seeds must contain at least one seed")
        allowed_actions = self.compatible_actions(scenario)
        if tuple(policy.actions) != allowed_actions:
            raise ValueError(
                "policy action catalog must exactly match the runner's "
                "compatible actions",
            )
        if learning_applied and not isinstance(policy, QLearningEvePolicy):
            raise TypeError("learning requires a QLearningEvePolicy")
        observation = EveObservation.initial(scenario, config=adaptive_config)
        blocks: list[AdaptiveEveBlock] = []
        for block_index, block_seed in enumerate(seeds):
            if cancellation_check is not None:
                cancellation_check()
            global_step = step_offset + block_index
            decision = policy.choose_action(
                observation,
                block_index=block_index,
                allowed_actions=allowed_actions,
                exploration_step=global_step if learning_applied else None,
            )
            block_scenario = replace(
                scenario,
                seed=block_seed,
                eavesdropper=decision.action.to_eve_config(
                    attack_position=scenario.eavesdropper.attack_position,
                ),
            )
            backend = (
                None
                if backend_factory is None
                else backend_factory(block_scenario)
            )
            result = self.protocol.run(block_scenario, backend=backend)
            if not isinstance(result, SimulationResult):
                raise TypeError("protocol.run must return a SimulationResult")
            next_observation = EveObservation.from_result(
                result,
                previous=observation,
                config=adaptive_config,
            )
            reward = _reward_from_result(
                result,
                observation=next_observation,
                previous=observation,
                config=adaptive_config,
            )
            if learning_applied:
                q_before, q_after = policy.update(
                    observation=observation,
                    action=decision.action,
                    reward=reward.total,
                    next_observation=next_observation,
                    allowed_next_actions=allowed_actions,
                    terminal=block_index == len(seeds) - 1,
                )
            else:
                q_before = decision.q_value
                q_after = decision.q_value
            completed_block = AdaptiveEveBlock(
                block_index=block_index,
                seed=block_seed,
                state_before=observation.state_key,
                state_after=next_observation.state_key,
                decision=decision,
                observation=next_observation,
                reward=reward,
                q_value_before=q_before,
                q_value_after=q_after,
                result=result,
                episode_index=episode,
                global_step=global_step,
                learning_applied=learning_applied,
            )
            blocks.append(completed_block)
            if on_block_completed is not None:
                on_block_completed(completed_block)
            observation = next_observation
        return AdaptiveEveResult(
            base_scenario=scenario,
            config=replace(adaptive_config, blocks=len(seeds)),
            actions=allowed_actions,
            blocks=tuple(blocks),
            q_table=policy.snapshot(),
            learned_policy=policy.learned_policy(),
            policy_seed=policy.seed,
            phase=phase,
            learning_applied=learning_applied,
            policy_digest=policy_digest,
        )


def default_eve_actions(scenario: Scenario) -> tuple[EveAction, ...]:
    """Return a compact action catalog appropriate for the source model."""

    if not isinstance(scenario, Scenario):
        raise TypeError("scenario must be a Scenario")
    actions = [
        EveAction(name="no_attack", kind="none"),
        EveAction(
            name="intercept_probe",
            kind="intercept_resend",
            intercept_probability=0.05,
        ),
        EveAction(
            name="intercept_balanced",
            kind="intercept_resend",
            intercept_probability=0.15,
        ),
        EveAction(
            name="intercept_aggressive",
            kind="intercept_resend",
            intercept_probability=0.35,
        ),
    ]
    if scenario.source.kind in WEAK_COHERENT_SOURCE_KINDS:
        actions.extend(
            (
                EveAction(
                    name="pns_probe",
                    kind="photon_number_splitting",
                    pns_split_probability=0.50,
                ),
                EveAction(
                    name="pns_full",
                    kind="photon_number_splitting",
                    pns_split_probability=1.0,
                ),
                EveAction(
                    name="pns_camouflage",
                    kind="photon_number_splitting",
                    pns_split_probability=1.0,
                    pns_block_single_photon_probability=0.05,
                ),
            ),
        )
    return tuple(actions)


def _require_adaptive_scenario(scenario: Scenario) -> None:
    if not isinstance(scenario, Scenario):
        raise TypeError("scenario must be a Scenario")
    if scenario.protocol.name.lower() != "bb84":
        raise ValueError("AdaptiveEveRunner requires scenario.protocol.name='bb84'")
    if scenario.dynamic.parameter_schedules:
        raise ValueError(
            "AdaptiveEveRunner requires a static base scenario without "
            "unresolved dynamic schedules",
        )
    if scenario.post_processing.qber_sample_fraction <= 0.0:
        raise ValueError(
            "AdaptiveEveRunner requires qber_sample_fraction > 0 so EVE "
            "receives public feedback instead of oracle QBER",
        )
    if scenario.post_processing.qber_abort_threshold is None:
        raise ValueError(
            "AdaptiveEveRunner requires qber_abort_threshold so abort feedback "
            "has a defined public meaning",
        )


def _normalize_actions(actions: Sequence[EveAction]) -> tuple[EveAction, ...]:
    if not isinstance(actions, Sequence) or isinstance(actions, str | bytes):
        raise TypeError("actions must be a sequence of EveAction values")
    normalized = tuple(actions)
    if not normalized:
        raise ValueError("actions must contain at least one EveAction")
    for index, action in enumerate(normalized):
        if not isinstance(action, EveAction):
            raise TypeError(f"actions[{index}] must be an EveAction")
    names = [action.name for action in normalized]
    if len(names) != len(set(names)):
        raise ValueError("action names must be unique")
    return normalized


def _qber_band(
    public_qber: float | None,
    *,
    threshold: float | None,
    threshold_exceeded: bool | None,
    config: AdaptiveEveConfig,
) -> QberBand:
    if threshold_exceeded is True:
        return "aborted"
    if public_qber is None or threshold is None or threshold <= 0.0:
        return "unknown"
    ratio = public_qber / threshold
    if ratio <= config.safe_qber_ratio:
        return "safe"
    if ratio < config.critical_qber_ratio:
        return "watch"
    return "critical"


def _gain_trend(
    previous: float | None,
    current: float | None,
    *,
    tolerance: float,
) -> GainTrend:
    if previous is None or current is None:
        return "unknown"
    if previous <= 0.0:
        return "stable" if current <= tolerance else "up"
    relative_change = (current - previous) / previous
    if relative_change < -tolerance:
        return "down"
    if relative_change > tolerance:
        return "up"
    return "stable"


def _reward_from_result(
    result: SimulationResult,
    *,
    observation: EveObservation,
    previous: EveObservation,
    config: AdaptiveEveConfig,
) -> EveReward:
    information_reward = (
        result.metrics.eve_information_estimate
        * config.information_reward_weight
    )
    risk_fraction = 0.0
    if (
        observation.public_qber is not None
        and observation.threshold is not None
        and observation.threshold > 0.0
    ):
        ratio = observation.public_qber / observation.threshold
        denominator = 1.0 - config.safe_qber_ratio
        risk_fraction = min(
            1.0,
            max(0.0, (ratio - config.safe_qber_ratio) / denominator),
        )
    qber_penalty = risk_fraction * config.qber_risk_penalty_weight
    abort_penalty = (
        config.abort_penalty_weight if observation.aborted else 0.0
    )
    gain_drop_fraction = 0.0
    if (
        previous.gain is not None
        and previous.gain > 0.0
        and observation.gain is not None
    ):
        observed_drop = max(0.0, (previous.gain - observation.gain) / previous.gain)
        if config.gain_drop_tolerance < 1.0:
            gain_drop_fraction = min(
                1.0,
                max(
                    0.0,
                    (observed_drop - config.gain_drop_tolerance)
                    / (1.0 - config.gain_drop_tolerance),
                ),
            )
    gain_penalty = gain_drop_fraction * config.gain_drop_penalty_weight
    total = math.fsum(
        (information_reward, -qber_penalty, -abort_penalty, -gain_penalty),
    )
    reason = (
        f"information={information_reward:.6f}; "
        f"qber_risk=-{qber_penalty:.6f}; abort=-{abort_penalty:.6f}; "
        f"gain_drop=-{gain_penalty:.6f}; total={total:.6f}."
    )
    return EveReward(
        information_reward=information_reward,
        qber_risk_penalty=qber_penalty,
        abort_penalty=abort_penalty,
        gain_drop_penalty=gain_penalty,
        total=total,
        reason=reason,
    )


def _optional_probability(name: str, value: int | float) -> float:
    return require_probability(name, value)
