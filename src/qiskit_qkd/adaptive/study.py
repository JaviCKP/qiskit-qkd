"""End-to-end adaptive-EVE training and paired evaluation study."""

from __future__ import annotations

from dataclasses import dataclass

from qiskit_qkd._json import JSONObject, normalize_json_object
from qiskit_qkd.config import Scenario

from .artifacts import AdaptiveEvePolicyArtifact
from .evaluation import (
    AdaptiveEveEvaluationConfig,
    AdaptiveEveEvaluationResult,
    AdaptiveEveEvaluator,
    EvaluationBlockCallback,
)
from .eve import AdaptiveEveRunner, BackendFactory, CancellationCheck
from .training import (
    AdaptiveEveTrainer,
    AdaptiveEveTrainingConfig,
    AdaptiveEveTrainingResult,
    EpisodeCompletedCallback,
    TrainingBlockCallback,
)

ADAPTIVE_EVE_STUDY_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class AdaptiveEveStudyConfig:
    training: AdaptiveEveTrainingConfig
    evaluation: AdaptiveEveEvaluationConfig

    def __post_init__(self) -> None:
        if not isinstance(self.training, AdaptiveEveTrainingConfig):
            raise TypeError("training must be an AdaptiveEveTrainingConfig")
        if not isinstance(self.evaluation, AdaptiveEveEvaluationConfig):
            raise TypeError("evaluation must be an AdaptiveEveEvaluationConfig")

    def to_dict(self) -> JSONObject:
        return {
            "training": self.training.to_dict(),
            "evaluation": self.evaluation.to_dict(),
        }


@dataclass(frozen=True, slots=True)
class AdaptiveEveStudyResult:
    training: AdaptiveEveTrainingResult
    evaluation: AdaptiveEveEvaluationResult
    policy: AdaptiveEvePolicyArtifact
    schema_version: int = ADAPTIVE_EVE_STUDY_SCHEMA_VERSION

    def to_dict(self) -> JSONObject:
        return normalize_json_object(
            {
                "schema_version": self.schema_version,
                "training": self.training.to_dict(include_policy=False),
                "evaluation": self.evaluation.to_dict(),
                "policy": self.policy.to_dict(),
            },
            path="adaptive_eve_study_result",
        )


class AdaptiveEveStudyRunner:
    """Train once, freeze the policy, then compare paired baselines."""

    def __init__(self, runner: AdaptiveEveRunner) -> None:
        if not isinstance(runner, AdaptiveEveRunner):
            raise TypeError("runner must be an AdaptiveEveRunner")
        self.runner = runner

    def run(
        self,
        scenario: Scenario,
        *,
        config: AdaptiveEveStudyConfig,
        warm_start_policy: AdaptiveEvePolicyArtifact | None = None,
        backend_factory: BackendFactory | None = None,
        cancellation_check: CancellationCheck | None = None,
        on_training_block_completed: TrainingBlockCallback | None = None,
        on_training_episode_completed: EpisodeCompletedCallback | None = None,
        on_evaluation_block_completed: EvaluationBlockCallback | None = None,
    ) -> AdaptiveEveStudyResult:
        if not isinstance(config, AdaptiveEveStudyConfig):
            raise TypeError("config must be an AdaptiveEveStudyConfig")
        training = AdaptiveEveTrainer(self.runner).train(
            scenario,
            config=config.training,
            initial_policy=warm_start_policy,
            backend_factory=backend_factory,
            cancellation_check=cancellation_check,
            on_block_completed=on_training_block_completed,
            on_episode_completed=on_training_episode_completed,
        )
        evaluation = AdaptiveEveEvaluator(self.runner).evaluate(
            scenario,
            policy=training.policy,
            config=config.evaluation,
            backend_factory=backend_factory,
            cancellation_check=cancellation_check,
            on_block_completed=on_evaluation_block_completed,
        )
        return AdaptiveEveStudyResult(
            training=training,
            evaluation=evaluation,
            policy=training.policy,
        )


__all__ = [
    "ADAPTIVE_EVE_STUDY_SCHEMA_VERSION",
    "AdaptiveEveStudyConfig",
    "AdaptiveEveStudyResult",
    "AdaptiveEveStudyRunner",
]
