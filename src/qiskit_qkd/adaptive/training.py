"""Multi-episode training and compact scientific summaries for adaptive EVE."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from qiskit_qkd._json import JSONObject, normalize_json_object
from qiskit_qkd._validation import (
    require_bool,
    require_non_negative_int,
    require_positive_int,
)
from qiskit_qkd.config import Scenario

from .artifacts import AdaptiveEvePolicyArtifact
from .eve import (
    AdaptiveEveBlock,
    AdaptiveEveResult,
    AdaptiveEveRunner,
    BackendFactory,
    CancellationCheck,
    QLearningEvePolicy,
)
from .seeds import _derive_unique_labeled_seeds, derive_labeled_seed


@dataclass(frozen=True, slots=True)
class AdaptiveEveTrainingConfig:
    episodes: int = 100
    blocks_per_episode: int = 24
    seed: int | None = None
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
        object.__setattr__(
            self,
            "retain_block_traces",
            require_bool("retain_block_traces", self.retain_block_traces),
        )

    def to_dict(self) -> JSONObject:
        return {
            "episodes": self.episodes,
            "blocks_per_episode": self.blocks_per_episode,
            "seed": self.seed,
            "retain_block_traces": self.retain_block_traces,
        }


@dataclass(frozen=True, slots=True)
class AdaptiveEveEpisodeMetrics:
    mean_reward_per_block: float
    eve_information_fraction: float | None
    public_abort_fraction: float | None
    undecidable_block_count: int
    block_count: int
    sifted_total: int

    def to_dict(self) -> JSONObject:
        return {
            "mean_reward_per_block": self.mean_reward_per_block,
            "eve_information_fraction": self.eve_information_fraction,
            "public_abort_fraction": self.public_abort_fraction,
            "undecidable_block_count": self.undecidable_block_count,
            "block_count": self.block_count,
            "sifted_total": self.sifted_total,
        }


@dataclass(frozen=True, slots=True)
class AdaptiveEveEpisodeSummary:
    episode_index: int
    block_seeds: tuple[int, ...]
    first_global_step: int
    last_global_step: int
    metrics: AdaptiveEveEpisodeMetrics
    exploration_count: int
    exploitation_count: int
    action_counts: Mapping[str, int]

    def to_dict(self) -> JSONObject:
        return normalize_json_object(
            {
                "episode_index": self.episode_index,
                "block_seeds": list(self.block_seeds),
                "first_global_step": self.first_global_step,
                "last_global_step": self.last_global_step,
                "metrics": self.metrics.to_dict(),
                "exploration_count": self.exploration_count,
                "exploitation_count": self.exploitation_count,
                "action_counts": dict(self.action_counts),
            },
            path="adaptive_eve_episode_summary",
        )


@dataclass(frozen=True, slots=True)
class AdaptiveEveTrainingResult:
    base_scenario: Scenario
    config: AdaptiveEveTrainingConfig
    episodes: tuple[AdaptiveEveEpisodeSummary, ...]
    policy: AdaptiveEvePolicyArtifact
    total_steps: int
    block_traces: tuple[tuple[AdaptiveEveBlock, ...], ...] = ()

    def to_dict(self, *, include_policy: bool = True) -> JSONObject:
        payload: dict[str, Any] = {
            "phase": "training",
            "base_scenario_digest": self.base_scenario.digest(),
            "config": self.config.to_dict(),
            "episodes": [episode.to_dict() for episode in self.episodes],
            "total_steps": self.total_steps,
            "policy_digest": self.policy.policy_digest,
        }
        if include_policy:
            payload["policy"] = self.policy.to_dict()
        return normalize_json_object(payload, path="adaptive_eve_training_result")


TrainingBlockCallback = Callable[[AdaptiveEveBlock], None]
EpisodeCompletedCallback = Callable[[AdaptiveEveEpisodeSummary], None]


class AdaptiveEveTrainer:
    """Train one Q-table across independent, completed BB84 episodes."""

    def __init__(self, runner: AdaptiveEveRunner) -> None:
        if not isinstance(runner, AdaptiveEveRunner):
            raise TypeError("runner must be an AdaptiveEveRunner")
        self.runner = runner

    def train(
        self,
        scenario: Scenario,
        *,
        config: AdaptiveEveTrainingConfig,
        initial_policy: AdaptiveEvePolicyArtifact | None = None,
        backend_factory: BackendFactory | None = None,
        cancellation_check: CancellationCheck | None = None,
        on_block_completed: TrainingBlockCallback | None = None,
        on_episode_completed: EpisodeCompletedCallback | None = None,
    ) -> AdaptiveEveTrainingResult:
        if not isinstance(config, AdaptiveEveTrainingConfig):
            raise TypeError("config must be an AdaptiveEveTrainingConfig")
        actions = self.runner.compatible_actions(scenario)
        if not any(
            action.name == "no_attack" and action.kind == "none"
            for action in actions
        ):
            raise ValueError(
                "multi-episode training requires a no_attack fallback action",
            )
        effective_config = replace(
            self.runner.config,
            blocks=config.blocks_per_episode,
        )
        base_seed = scenario.seed if config.seed is None else config.seed
        seed_base = (
            base_seed
            if effective_config.policy_seed is None
            else effective_config.policy_seed
        )
        initial_steps = 0
        initial_episodes = 0
        parent_digest: str | None = None
        if initial_policy is None:
            q_table: Mapping[str, Mapping[str, float]] = {}
            policy_seed = derive_labeled_seed(
                seed_base,
                "training",
                "policy",
                "q_learning",
            )
        else:
            initial_policy.require_compatible_scenario(scenario)
            if initial_policy.actions != actions:
                raise ValueError(
                    "warm-start action catalog must match the runner catalog",
                )
            if replace(
                initial_policy.learner_config,
                blocks=effective_config.blocks,
            ) != effective_config:
                raise ValueError(
                    "warm-start learner configuration is incompatible",
                )
            q_table = initial_policy.q_table
            initial_steps = initial_policy.completed_steps
            initial_episodes = initial_policy.training_episodes
            parent_digest = initial_policy.policy_digest
            policy_seed = derive_labeled_seed(
                seed_base,
                "training",
                "policy",
                "warm_start",
                initial_policy.policy_digest,
            )
        policy = QLearningEvePolicy.from_snapshot(
            actions=actions,
            config=effective_config,
            seed=policy_seed,
            q_table=q_table,
        )
        summaries: list[AdaptiveEveEpisodeSummary] = []
        traces: list[tuple[AdaptiveEveBlock, ...]] = []
        block_seed_values = iter(
            _derive_unique_labeled_seeds(
                base_seed,
                tuple(
                    (
                        "training",
                        "environment",
                        f"episode:{initial_episodes + local_episode_index}",
                        f"block:{block_index}",
                    )
                    for local_episode_index in range(config.episodes)
                    for block_index in range(config.blocks_per_episode)
                ),
            ),
        )
        for local_episode_index in range(config.episodes):
            episode_index = initial_episodes + local_episode_index
            block_seeds = tuple(
                next(block_seed_values)
                for _ in range(config.blocks_per_episode)
            )
            global_step_offset = initial_steps + (
                local_episode_index * config.blocks_per_episode
            )
            episode_result = self.runner._run_episode(
                scenario,
                policy=policy,
                adaptive_config=effective_config,
                block_seeds=block_seeds,
                episode_index=episode_index,
                global_step_offset=global_step_offset,
                learning_applied=True,
                phase="training",
                backend_factory=backend_factory,
                cancellation_check=cancellation_check,
                on_block_completed=on_block_completed,
            )
            summary = summarize_episode(
                episode_result,
                episode_index=episode_index,
                block_seeds=block_seeds,
            )
            summaries.append(summary)
            if config.retain_block_traces:
                traces.append(episode_result.blocks)
            if on_episode_completed is not None:
                on_episode_completed(summary)
        total_steps = initial_steps + config.episodes * config.blocks_per_episode
        artifact = AdaptiveEvePolicyArtifact.create(
            scenario=scenario,
            actions=actions,
            learner_config=effective_config,
            q_table=policy.snapshot(),
            policy_seed=policy_seed,
            completed_steps=total_steps,
            training_episodes=initial_episodes + config.episodes,
            parent_policy_digest=parent_digest,
        )
        return AdaptiveEveTrainingResult(
            base_scenario=scenario,
            config=config,
            episodes=tuple(summaries),
            policy=artifact,
            total_steps=total_steps,
            block_traces=tuple(traces),
        )


def summarize_episode(
    result: AdaptiveEveResult,
    *,
    episode_index: int,
    block_seeds: tuple[int, ...],
) -> AdaptiveEveEpisodeSummary:
    """Build one compact row with scientifically explicit denominators."""

    blocks = result.blocks
    if not blocks:
        raise ValueError("episode result must contain at least one block")
    block_count = len(blocks)
    sifted_total = sum(block.result.metrics.sifted for block in blocks)
    weighted_information = math.fsum(
        block.result.metrics.eve_information_estimate
        * block.result.metrics.sifted
        for block in blocks
    )
    decided = [
        block.observation.threshold_exceeded
        for block in blocks
        if block.observation.threshold_exceeded is not None
    ]
    public_abort_fraction = (
        None
        if not decided
        else sum(decision is True for decision in decided) / len(decided)
    )
    metrics = AdaptiveEveEpisodeMetrics(
        mean_reward_per_block=(
            math.fsum(block.reward.total for block in blocks) / block_count
        ),
        eve_information_fraction=(
            None if sifted_total == 0 else weighted_information / sifted_total
        ),
        public_abort_fraction=public_abort_fraction,
        undecidable_block_count=block_count - len(decided),
        block_count=block_count,
        sifted_total=sifted_total,
    )
    action_counts = Counter(block.decision.action.name for block in blocks)
    return AdaptiveEveEpisodeSummary(
        episode_index=episode_index,
        block_seeds=block_seeds,
        first_global_step=blocks[0].global_step or 0,
        last_global_step=(
            blocks[-1].global_step
            if blocks[-1].global_step is not None
            else block_count - 1
        ),
        metrics=metrics,
        exploration_count=sum(
            block.decision.mode == "explore" for block in blocks
        ),
        exploitation_count=sum(
            block.decision.mode == "exploit" for block in blocks
        ),
        action_counts=dict(sorted(action_counts.items())),
    )


__all__ = [
    "AdaptiveEveEpisodeMetrics",
    "AdaptiveEveEpisodeSummary",
    "AdaptiveEveTrainer",
    "AdaptiveEveTrainingConfig",
    "AdaptiveEveTrainingResult",
    "EpisodeCompletedCallback",
    "TrainingBlockCallback",
    "summarize_episode",
]
