from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from panel.api.costs import (
    AdaptiveEveStudyCostEstimate,
    estimate_adaptive_eve_study_cost,
)
from panel.api.errors import ApiValidationError
from panel.api.limits import OperationalLimits
from panel.api.models import (
    AdaptiveEveStudyCostEstimateResponse,
    AdaptiveEveStudyCreatedResponse,
    AdaptiveEveStudyRequest,
    AdaptiveEveStudyResultResponse,
    CancellationResponse,
    JobStatusResponse,
)
from panel.api.runtime import run_adaptive_eve_study_job, scenario_from_body
from qiskit_qkd.adaptive import (
    AdaptiveEveConfig,
    AdaptiveEveEvaluationConfig,
    AdaptiveEvePolicyArtifact,
    AdaptiveEveRunner,
    AdaptiveEveStudyConfig,
    AdaptiveEveTrainingConfig,
)
from qiskit_qkd.config import Scenario

router = APIRouter(
    prefix="/api/adaptive-eve/studies",
    tags=["adaptive-eve-studies"],
)


@dataclass(frozen=True, slots=True)
class _StudyPreflight:
    scenario: Scenario
    learner_config: AdaptiveEveConfig
    study_config: AdaptiveEveStudyConfig
    warm_start_policy: AdaptiveEvePolicyArtifact | None
    policy_ids: tuple[str, ...]
    progress_plan: dict[str, Any]
    cost: AdaptiveEveStudyCostEstimate


@router.post(
    "/estimate",
    response_model=AdaptiveEveStudyCostEstimateResponse,
    response_model_exclude_none=True,
)
def estimate_study(
    body: AdaptiveEveStudyRequest,
    request: Request,
) -> dict[str, Any]:
    preflight = _preflight_study(body, request)
    return {
        **preflight.cost.to_dict(),
        "progress_plan": preflight.progress_plan,
    }


@router.post(
    "",
    response_model=AdaptiveEveStudyCreatedResponse,
    response_model_exclude_none=True,
)
def create_study(
    body: AdaptiveEveStudyRequest,
    request: Request,
) -> dict[str, Any]:
    preflight = _preflight_study(body, request)
    limits = request.app.state.operational_limits
    record = request.app.state.job_manager.submit(
        "adaptive_eve_study",
        run_adaptive_eve_study_job,
        preflight.scenario.to_dict(),
        preflight.learner_config.to_dict(),
        preflight.study_config.to_dict(),
        (
            None
            if preflight.warm_start_policy is None
            else preflight.warm_start_policy.to_dict()
        ),
        preflight.progress_plan,
        limits,
        total=preflight.cost.base.evaluations,
        digest=preflight.scenario.digest(),
        cost=float(preflight.cost.base.total_pulse_events),
        estimated_bytes=max(1024, preflight.cost.estimated_artifact_bytes),
    )
    return {
        "job_id": record.job_id,
        "status": record.status,
        "digest": preflight.scenario.digest(),
        "policy_ids": list(preflight.policy_ids),
        "progress_plan": preflight.progress_plan,
        "cost_estimate": {
            **preflight.cost.to_dict(),
            "progress_plan": preflight.progress_plan,
        },
    }


@router.get(
    "/{job_id}",
    response_model=JobStatusResponse,
    response_model_exclude_none=True,
)
def get_study(job_id: str, request: Request) -> dict[str, object]:
    record = request.app.state.job_manager.get(
        job_id,
        kind="adaptive_eve_study",
    )
    if record is None:
        raise HTTPException(status_code=404, detail="job not found")
    payload = record.to_status()
    payload.pop("result", None)
    return payload


@router.get(
    "/{job_id}/result",
    response_model=AdaptiveEveStudyResultResponse,
)
def get_study_result(job_id: str, request: Request) -> dict[str, Any]:
    record = request.app.state.job_manager.get(
        job_id,
        kind="adaptive_eve_study",
    )
    if record is None:
        raise HTTPException(status_code=404, detail="job not found")
    if record.status != "done":
        raise HTTPException(
            status_code=409,
            detail=(
                "job result is not available while status is "
                f"{record.status!r}"
            ),
        )
    envelope = record.get_result()
    if isinstance(envelope, Mapping):
        result = envelope.get("result")
        if isinstance(result, Mapping):
            return dict(result)
    raise HTTPException(status_code=410, detail="job result is unavailable")


@router.delete(
    "/{job_id}",
    response_model=CancellationResponse,
    response_model_exclude_none=True,
)
def cancel_study(job_id: str, request: Request) -> dict[str, object]:
    manager = request.app.state.job_manager
    cancelled = manager.cancel(job_id, kind="adaptive_eve_study")
    record = manager.get(job_id, kind="adaptive_eve_study")
    if record is None:
        return {"cancelled": cancelled}
    return {
        "cancelled": cancelled,
        "cancellation_requested": record.status == "cancellation_requested",
        "status": record.status,
    }


def _preflight_study(
    body: AdaptiveEveStudyRequest,
    request: Request,
) -> _StudyPreflight:
    limits: OperationalLimits = request.app.state.operational_limits
    scenario = scenario_from_body(
        {"scenario": body.scenario.model_dump(exclude_unset=True)},
        limits=limits,
    )
    _require_study_scenario(scenario)
    training = body.training
    evaluation = body.evaluation
    try:
        learner_config = AdaptiveEveConfig(
            blocks=training.blocks_per_episode,
            learning_rate=training.learning_rate,
            discount_factor=training.discount_factor,
            initial_exploration_rate=training.initial_exploration_rate,
            minimum_exploration_rate=training.minimum_exploration_rate,
            exploration_decay=training.exploration_decay,
            safe_qber_ratio=training.safe_qber_ratio,
            critical_qber_ratio=training.critical_qber_ratio,
            gain_drop_tolerance=training.gain_drop_tolerance,
            information_reward_weight=training.information_reward_weight,
            qber_risk_penalty_weight=training.qber_risk_penalty_weight,
            abort_penalty_weight=training.abort_penalty_weight,
            gain_drop_penalty_weight=training.gain_drop_penalty_weight,
            policy_seed=training.policy_seed,
        )
        training_config = AdaptiveEveTrainingConfig(
            episodes=training.episodes,
            blocks_per_episode=training.blocks_per_episode,
            seed=body.experiment_seed,
            retain_block_traces=False,
        )
    except (TypeError, ValueError) as exc:
        raise ApiValidationError(
            [{"loc": "training", "msg": str(exc)}],
        ) from exc

    runner = AdaptiveEveRunner(config=learner_config)
    actions = runner.compatible_actions(scenario)
    action_names = tuple(action.name for action in actions)
    fixed_input = evaluation.baselines.fixed_actions
    if fixed_input == "all_compatible":
        fixed_action_names: tuple[str, ...] | None = None
        effective_fixed_names = action_names
    else:
        effective_fixed_names = tuple(fixed_input)
        if not effective_fixed_names:
            raise ApiValidationError(
                [
                    {
                        "loc": "evaluation.baselines.fixed_actions",
                        "msg": (
                            "must contain at least one compatible action or "
                            "use 'all_compatible'"
                        ),
                    },
                ],
            )
        if len(effective_fixed_names) != len(set(effective_fixed_names)):
            raise ApiValidationError(
                [
                    {
                        "loc": "evaluation.baselines.fixed_actions",
                        "msg": "fixed action names must be unique",
                    },
                ],
            )
        errors = [
            {
                "loc": f"evaluation.baselines.fixed_actions.{index}",
                "msg": (
                    f"action {name!r} is unknown or incompatible with "
                    f"source kind {scenario.source.kind!r}"
                ),
            }
            for index, name in enumerate(effective_fixed_names)
            if name not in action_names
        ]
        if errors:
            raise ApiValidationError(errors)
        fixed_action_names = effective_fixed_names
    try:
        evaluation_config = AdaptiveEveEvaluationConfig(
            episodes=evaluation.episodes,
            blocks_per_episode=evaluation.blocks_per_episode,
            seed=body.experiment_seed,
            fixed_action_names=fixed_action_names,
            include_random_uniform=(
                evaluation.baselines.include_random_uniform
            ),
            include_public_heuristic=(
                evaluation.baselines.include_public_heuristic
            ),
            retain_block_traces=False,
        )
        study_config = AdaptiveEveStudyConfig(
            training=training_config,
            evaluation=evaluation_config,
        )
    except (TypeError, ValueError) as exc:
        raise ApiValidationError(
            [{"loc": "evaluation", "msg": str(exc)}],
        ) from exc

    policy_ids = (
        "adaptive_frozen",
        *(f"fixed:{name}" for name in effective_fixed_names),
        *(
            ("random_uniform",)
            if evaluation.baselines.include_random_uniform
            else ()
        ),
        *(
            ("public_heuristic",)
            if evaluation.baselines.include_public_heuristic
            else ()
        ),
    )
    policy_payload_bytes = (
        0
        if body.warm_start_policy is None
        else len(
            json.dumps(
                body.warm_start_policy.model_dump(mode="json"),
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode("utf-8"),
        )
    )
    cost = estimate_adaptive_eve_study_cost(
        scenario,
        training_episodes=training.episodes,
        training_blocks_per_episode=training.blocks_per_episode,
        evaluation_episodes=evaluation.episodes,
        evaluation_blocks_per_episode=evaluation.blocks_per_episode,
        policy_ids=policy_ids,
        policy_payload_bytes=policy_payload_bytes,
        limits=limits,
    )
    warm_start_policy = _warm_start_policy(
        body,
        scenario=scenario,
        learner_config=learner_config,
        actions=actions,
        limits=limits,
    )
    progress_plan: dict[str, Any] = {
        "unit": "bb84_block",
        "total": cost.base.evaluations,
        "phases": [
            {
                "id": "training",
                "start": 0,
                "total": cost.training_evaluations,
            },
            {
                "id": "evaluation",
                "start": cost.training_evaluations,
                "total": cost.evaluation_evaluations,
                "policy_ids": list(policy_ids),
            },
        ],
    }
    return _StudyPreflight(
        scenario=scenario,
        learner_config=learner_config,
        study_config=study_config,
        warm_start_policy=warm_start_policy,
        policy_ids=policy_ids,
        progress_plan=progress_plan,
        cost=cost,
    )


def _warm_start_policy(
    body: AdaptiveEveStudyRequest,
    *,
    scenario: Scenario,
    learner_config: AdaptiveEveConfig,
    actions: tuple[Any, ...],
    limits: OperationalLimits,
) -> AdaptiveEvePolicyArtifact | None:
    if body.warm_start_policy is None:
        return None
    raw = body.warm_start_policy.model_dump(mode="json")
    if len(raw["actions"]) > limits.max_adaptive_eve_policy_actions:
        raise ApiValidationError(
            [
                {
                    "loc": "warm_start_policy.actions",
                    "msg": (
                        "policy action count exceeds the operational limit "
                        f"{limits.max_adaptive_eve_policy_actions}"
                    ),
                },
            ],
        )
    q_table = raw["q_table"]
    if len(q_table) > limits.max_adaptive_eve_policy_states:
        raise ApiValidationError(
            [
                {
                    "loc": "warm_start_policy.q_table",
                    "msg": (
                        "policy state count exceeds the operational limit "
                        f"{limits.max_adaptive_eve_policy_states}"
                    ),
                },
            ],
        )
    oversized_rows = [
        state
        for state, row in q_table.items()
        if len(row) > limits.max_adaptive_eve_policy_actions
    ]
    if oversized_rows:
        raise ApiValidationError(
            [
                {
                    "loc": f"warm_start_policy.q_table.{oversized_rows[0]}",
                    "msg": (
                        "policy Q-table row exceeds the operational action "
                        f"limit {limits.max_adaptive_eve_policy_actions}"
                    ),
                },
            ],
        )
    try:
        artifact = AdaptiveEvePolicyArtifact.from_dict(raw)
        artifact.require_compatible_scenario(scenario)
        if artifact.actions != actions:
            raise ValueError("policy action catalog does not match this scenario")
        if replace(
            artifact.learner_config,
            blocks=learner_config.blocks,
        ) != learner_config:
            raise ValueError("policy learner configuration is incompatible")
        return artifact
    except (KeyError, TypeError, ValueError) as exc:
        raise ApiValidationError(
            [{"loc": "warm_start_policy", "msg": str(exc)}],
        ) from exc


def _require_study_scenario(scenario: Scenario) -> None:
    errors: list[dict[str, str]] = []
    if scenario.protocol.name.lower() != "bb84":
        errors.append(
            {"loc": "scenario.protocol.name", "msg": "must be bb84"},
        )
    if scenario.dynamic.parameter_schedules:
        errors.append(
            {
                "loc": "scenario.dynamic.parameter_schedules",
                "msg": "must be empty for an adaptive EVE study",
            },
        )
    if scenario.post_processing.qber_sample_fraction <= 0.0:
        errors.append(
            {
                "loc": "scenario.post_processing.qber_sample_fraction",
                "msg": "must be greater than 0 for public feedback",
            },
        )
    if scenario.post_processing.qber_abort_threshold is None:
        errors.append(
            {
                "loc": "scenario.post_processing.qber_abort_threshold",
                "msg": "must be configured for public abort feedback",
            },
        )
    if errors:
        raise ApiValidationError(errors)
