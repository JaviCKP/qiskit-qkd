"""Frozen-policy evaluation against deterministic, public baselines."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace

from qiskit_qkd._json import JSONObject, normalize_json_object
from qiskit_qkd._validation import (
    normalize_string_tuple,
    require_bool,
    require_non_negative_int,
    require_positive_int,
)
from qiskit_qkd.config import Scenario

from .artifacts import AdaptiveEvePolicyArtifact, FrozenEvePolicy
from .baselines import FixedEvePolicy, PublicHeuristicEvePolicy, RandomUniformEvePolicy
from .eve import (
    AdaptiveEveBlock,
    AdaptiveEveRunner,
    BackendFactory,
    CancellationCheck,
    EvePolicySelector,
)
from .seeds import _derive_unique_labeled_seeds, derive_labeled_seed
from .training import AdaptiveEveEpisodeMetrics, summarize_episode


@dataclass(frozen=True, slots=True)
class AdaptiveEveEvaluationConfig:
    episodes: int = 30
    blocks_per_episode: int = 24
    seed: int | None = None
    fixed_action_names: tuple[str, ...] | None = None
    include_random_uniform: bool = True
    include_public_heuristic: bool = True
    retain_block_traces: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "episodes",
            require_positive_int("episodes", self.episodes),
        )
        object.__setattr__(
            self,
            "blocks_per_episode",
            require_positive_int("blocks_per_episode", self.blocks_per_episode),
        )
        if self.seed is not None:
            object.__setattr__(
                self,
                "seed",
                require_non_negative_int("seed", self.seed),
            )
        if self.fixed_action_names is not None:
            names = (
                ()
                if self.fixed_action_names == ()
                else normalize_string_tuple(
                    "fixed_action_names",
                    self.fixed_action_names,
                )
            )
            if len(names) != len(set(names)):
                raise ValueError("fixed_action_names must be unique")
            object.__setattr__(self, "fixed_action_names", names)
        for name in (
            "include_random_uniform",
            "include_public_heuristic",
            "retain_block_traces",
        ):
            object.__setattr__(self, name, require_bool(name, getattr(self, name)))

    def to_dict(self) -> JSONObject:
        return {
            "episodes": self.episodes,
            "blocks_per_episode": self.blocks_per_episode,
            "seed": self.seed,
            "fixed_action_names": (
                None
                if self.fixed_action_names is None
                else list(self.fixed_action_names)
            ),
            "include_random_uniform": self.include_random_uniform,
            "include_public_heuristic": self.include_public_heuristic,
            "retain_block_traces": self.retain_block_traces,
        }


@dataclass(frozen=True, slots=True)
class AdaptiveEveEvaluationEpisode:
    agent_id: str
    episode_index: int
    block_seeds: tuple[int, ...]
    metrics: AdaptiveEveEpisodeMetrics
    action_counts: Mapping[str, int]

    def to_dict(self) -> JSONObject:
        return normalize_json_object(
            {
                "agent_id": self.agent_id,
                "episode_index": self.episode_index,
                "block_seeds": list(self.block_seeds),
                "metrics": self.metrics.to_dict(),
                "action_counts": dict(self.action_counts),
            },
            path="adaptive_eve_evaluation_episode",
        )


@dataclass(frozen=True, slots=True)
class AdaptiveEveEvaluationResult:
    config: AdaptiveEveEvaluationConfig
    policy_digest: str
    agent_ids: tuple[str, ...]
    episodes: tuple[AdaptiveEveEvaluationEpisode, ...]
    block_traces: Mapping[str, tuple[tuple[AdaptiveEveBlock, ...], ...]]

    def to_dict(self) -> JSONObject:
        return normalize_json_object(
            {
                "phase": "evaluation",
                "config": self.config.to_dict(),
                "policy_digest": self.policy_digest,
                "agent_ids": list(self.agent_ids),
                "episodes": [episode.to_dict() for episode in self.episodes],
            },
            path="adaptive_eve_evaluation_result",
        )


EvaluationBlockCallback = Callable[[str, AdaptiveEveBlock], None]


class AdaptiveEveEvaluator:
    """Evaluate a frozen policy and baselines on paired environment seeds."""

    def __init__(self, runner: AdaptiveEveRunner) -> None:
        if not isinstance(runner, AdaptiveEveRunner):
            raise TypeError("runner must be an AdaptiveEveRunner")
        self.runner = runner

    def evaluate(
        self,
        scenario: Scenario,
        *,
        policy: AdaptiveEvePolicyArtifact,
        config: AdaptiveEveEvaluationConfig,
        backend_factory: BackendFactory | None = None,
        cancellation_check: CancellationCheck | None = None,
        on_block_completed: EvaluationBlockCallback | None = None,
    ) -> AdaptiveEveEvaluationResult:
        if not isinstance(policy, AdaptiveEvePolicyArtifact):
            raise TypeError("policy must be an AdaptiveEvePolicyArtifact")
        if not isinstance(config, AdaptiveEveEvaluationConfig):
            raise TypeError("config must be an AdaptiveEveEvaluationConfig")
        policy.require_compatible_scenario(scenario)
        actions = self.runner.compatible_actions(scenario)
        if policy.actions != actions:
            raise ValueError("policy action catalog must match the runner catalog")
        base_seed = scenario.seed if config.seed is None else config.seed
        policies = self._policies(
            policy,
            config=config,
            base_seed=base_seed,
        )
        rows: list[AdaptiveEveEvaluationEpisode] = []
        traces: dict[str, list[tuple[AdaptiveEveBlock, ...]]] = {
            agent_id: [] for agent_id in policies
        }
        adaptive_config = replace(
            policy.learner_config,
            blocks=config.blocks_per_episode,
        )
        block_seed_values = iter(
            _derive_unique_labeled_seeds(
                base_seed,
                tuple(
                    (
                        "evaluation",
                        "environment",
                        f"episode:{episode_index}",
                        f"block:{block_index}",
                    )
                    for episode_index in range(config.episodes)
                    for block_index in range(config.blocks_per_episode)
                ),
            ),
        )
        for episode_index in range(config.episodes):
            block_seeds = tuple(
                next(block_seed_values)
                for _ in range(config.blocks_per_episode)
            )
            for agent_id, selector in policies.items():
                result = self.runner._run_episode(
                    scenario,
                    policy=selector,
                    adaptive_config=adaptive_config,
                    block_seeds=block_seeds,
                    episode_index=episode_index,
                    global_step_offset=episode_index * config.blocks_per_episode,
                    learning_applied=False,
                    phase="evaluation",
                    policy_digest=(
                        policy.policy_digest
                        if agent_id == "adaptive_frozen"
                        else None
                    ),
                    backend_factory=backend_factory,
                    cancellation_check=cancellation_check,
                    on_block_completed=(
                        None
                        if on_block_completed is None
                        else lambda block, agent_id=agent_id: on_block_completed(
                            agent_id,
                            block,
                        )
                    ),
                )
                summary = summarize_episode(
                    result,
                    episode_index=episode_index,
                    block_seeds=block_seeds,
                )
                rows.append(
                    AdaptiveEveEvaluationEpisode(
                        agent_id=agent_id,
                        episode_index=episode_index,
                        block_seeds=block_seeds,
                        metrics=summary.metrics,
                        action_counts=summary.action_counts,
                    ),
                )
                if config.retain_block_traces:
                    traces[agent_id].append(result.blocks)
        return AdaptiveEveEvaluationResult(
            config=config,
            policy_digest=policy.policy_digest,
            agent_ids=tuple(policies),
            episodes=tuple(rows),
            block_traces={
                agent_id: tuple(agent_traces)
                for agent_id, agent_traces in traces.items()
                if config.retain_block_traces
            },
        )

    def _policies(
        self,
        artifact: AdaptiveEvePolicyArtifact,
        *,
        config: AdaptiveEveEvaluationConfig,
        base_seed: int,
    ) -> dict[str, EvePolicySelector]:
        actions = artifact.actions
        policies: dict[str, EvePolicySelector] = {
            "adaptive_frozen": FrozenEvePolicy.from_artifact(artifact),
        }
        fixed_names = (
            tuple(action.name for action in actions)
            if config.fixed_action_names is None
            else config.fixed_action_names
        )
        for action_name in fixed_names:
            selector = FixedEvePolicy(
                actions=actions,
                action_name=action_name,
                seed=derive_labeled_seed(
                    base_seed,
                    "evaluation",
                    "policy",
                    f"fixed:{action_name}",
                ),
            )
            policies[selector.agent_id] = selector
        if config.include_random_uniform:
            policies["random_uniform"] = RandomUniformEvePolicy(
                actions=actions,
                seed=derive_labeled_seed(
                    base_seed,
                    "evaluation",
                    "policy",
                    "random_uniform",
                ),
            )
        if config.include_public_heuristic:
            policies["public_heuristic"] = PublicHeuristicEvePolicy(
                actions=actions,
                seed=derive_labeled_seed(
                    base_seed,
                    "evaluation",
                    "policy",
                    "public_heuristic",
                ),
            )
        return policies


__all__ = [
    "AdaptiveEveEvaluationConfig",
    "AdaptiveEveEvaluationEpisode",
    "AdaptiveEveEvaluationResult",
    "AdaptiveEveEvaluator",
    "EvaluationBlockCallback",
]
