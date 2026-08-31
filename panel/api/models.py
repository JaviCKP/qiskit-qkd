"""Typed FastAPI boundary models with compatibility for legacy extra fields."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    FiniteFloat,
    StrictBool,
    StrictInt,
    StrictStr,
)


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="allow", allow_inf_nan=False)


class StrictContractModel(BaseModel):
    """Response models whose fields are part of the versioned wire contract."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class ScenarioInput(ApiModel):
    """Typed scenario envelope; domain dataclasses remain the source of truth."""

    schema_version: StrictInt | None = None
    pulses: StrictInt | None = None
    clock_rate_hz: FiniteFloat | None = None
    seed: StrictInt | None = None
    protocol: Any | None = None
    source: Any | None = None
    channel: Any | None = None
    detector: Any | None = None
    timing: Any | None = None
    post_processing: Any | None = None
    eavesdropper: Any | None = None
    e91: Any | None = None
    dynamic: Any | None = None
    event_sample_size: StrictInt | None = None
    store_full_event_log: StrictBool | None = None
    metadata: Any | None = None


class ScenarioRequest(ApiModel):
    """Common request shape; extra fields keep bare-scenario compatibility."""

    scenario: ScenarioInput | None = None

    def as_payload(self) -> dict[str, Any]:
        return self.model_dump(exclude_unset=True)


class AdaptiveEveRunInput(StrictContractModel):
    """Optional seeded tabular-Q-learning controls for repeated BB84 blocks."""

    blocks: StrictInt = Field(default=8, ge=1)
    learning_rate: FiniteFloat = Field(default=0.35, ge=0.0, le=1.0)
    discount_factor: FiniteFloat = Field(default=0.80, ge=0.0, le=1.0)
    initial_exploration_rate: FiniteFloat = Field(default=0.65, ge=0.0, le=1.0)
    minimum_exploration_rate: FiniteFloat = Field(default=0.05, ge=0.0, le=1.0)
    exploration_decay: FiniteFloat = Field(default=0.92, ge=0.0, le=1.0)
    policy_seed: StrictInt | None = Field(default=None, ge=0)


class AdaptiveEveStudyTrainingInput(StrictContractModel):
    """Multi-episode training plus the existing tabular learner controls."""

    episodes: StrictInt = Field(default=40, ge=1)
    blocks_per_episode: StrictInt = Field(default=16, ge=1)
    learning_rate: FiniteFloat = Field(default=0.35, ge=0.0, le=1.0)
    discount_factor: FiniteFloat = Field(default=0.80, ge=0.0, le=1.0)
    initial_exploration_rate: FiniteFloat = Field(default=0.65, ge=0.0, le=1.0)
    minimum_exploration_rate: FiniteFloat = Field(default=0.05, ge=0.0, le=1.0)
    exploration_decay: FiniteFloat = Field(default=0.92, ge=0.0, le=1.0)
    safe_qber_ratio: FiniteFloat = Field(default=0.60, ge=0.0, le=1.0)
    critical_qber_ratio: FiniteFloat = Field(default=0.90, ge=0.0, le=1.0)
    gain_drop_tolerance: FiniteFloat = Field(default=0.10, ge=0.0, le=1.0)
    information_reward_weight: FiniteFloat = Field(default=1.0, ge=0.0)
    qber_risk_penalty_weight: FiniteFloat = Field(default=0.35, ge=0.0)
    abort_penalty_weight: FiniteFloat = Field(default=1.0, ge=0.0)
    gain_drop_penalty_weight: FiniteFloat = Field(default=0.20, ge=0.0)
    policy_seed: StrictInt | None = Field(default=None, ge=0)


class AdaptiveEveStudyBaselinesInput(StrictContractModel):
    fixed_actions: Literal["all_compatible"] | list[StrictStr] = "all_compatible"
    include_random_uniform: StrictBool = True
    include_public_heuristic: StrictBool = True


class AdaptiveEveStudyEvaluationInput(StrictContractModel):
    episodes: StrictInt = Field(default=30, ge=1)
    blocks_per_episode: StrictInt = Field(default=16, ge=1)
    baselines: AdaptiveEveStudyBaselinesInput = Field(
        default_factory=AdaptiveEveStudyBaselinesInput,
    )


class AdaptiveEveActionContract(StrictContractModel):
    name: StrictStr
    kind: Literal["none", "intercept_resend", "photon_number_splitting"]
    intercept_probability: FiniteFloat
    pns_split_probability: FiniteFloat
    pns_block_single_photon_probability: FiniteFloat


class AdaptiveEveStateEncoderContract(StrictContractModel):
    schema_version: Literal[1]
    name: Literal["public_qber_gain_source_v1"]
    safe_qber_ratio: FiniteFloat
    critical_qber_ratio: FiniteFloat
    gain_drop_tolerance: FiniteFloat


class AdaptiveEveEnvironmentContract(StrictContractModel):
    schema_version: Literal[1]
    semantic_scenario_digest: StrictStr
    protocol_name: Literal["bb84"]
    source_mode: Literal["single_photon", "weak_coherent"]
    attack_position: StrictStr


class AdaptiveEveLearnerConfigContract(StrictContractModel):
    blocks: StrictInt
    learning_rate: FiniteFloat
    discount_factor: FiniteFloat
    initial_exploration_rate: FiniteFloat
    minimum_exploration_rate: FiniteFloat
    exploration_decay: FiniteFloat
    safe_qber_ratio: FiniteFloat
    critical_qber_ratio: FiniteFloat
    gain_drop_tolerance: FiniteFloat
    information_reward_weight: FiniteFloat
    qber_risk_penalty_weight: FiniteFloat
    abort_penalty_weight: FiniteFloat
    gain_drop_penalty_weight: FiniteFloat
    policy_seed: StrictInt | None


class AdaptiveEvePolicyArtifactContract(StrictContractModel):
    schema_version: Literal[1]
    artifact_type: Literal["adaptive_eve_policy"]
    algorithm: Literal["tabular_q_learning"]
    state_encoder: AdaptiveEveStateEncoderContract
    environment: AdaptiveEveEnvironmentContract
    actions: list[AdaptiveEveActionContract]
    action_catalog_digest: StrictStr
    q_table: dict[StrictStr, dict[StrictStr, FiniteFloat]]
    fallback_action: StrictStr
    learner_config: AdaptiveEveLearnerConfigContract
    policy_seed: StrictInt
    completed_steps: StrictInt
    training_episodes: StrictInt
    library_version: StrictStr
    parent_policy_digest: StrictStr | None
    policy_digest: StrictStr


class AdaptiveEveStudyRequest(StrictContractModel):
    scenario: ScenarioInput
    label: StrictStr | None = None
    experiment_seed: StrictInt = Field(ge=0)
    training: AdaptiveEveStudyTrainingInput = Field(
        default_factory=AdaptiveEveStudyTrainingInput,
    )
    evaluation: AdaptiveEveStudyEvaluationInput = Field(
        default_factory=AdaptiveEveStudyEvaluationInput,
    )
    warm_start_policy: AdaptiveEvePolicyArtifactContract | None = None


class RunRequest(ScenarioRequest):
    label: str | None = None
    adaptive_eve: AdaptiveEveRunInput | None = None

    def as_payload(self) -> dict[str, Any]:
        payload = super().as_payload()
        if self.scenario is None:
            payload.pop("label", None)
            payload.pop("adaptive_eve", None)
        return payload


class AxisInput(ApiModel):
    target: str | None = None
    values: Any | None = None
    time_axis: Any | None = None


class SweepRequest(ScenarioRequest):
    axis: AxisInput | None = None
    series: AxisInput | None = None
    repeats: Any = 1


class ScenarioInspectRequest(ScenarioRequest):
    pass


class CatalogFieldMetadata(ApiModel):
    """Additive scientific metadata carried alongside legacy catalog fields."""

    key: str
    default: Any | None = None
    unit: str | None = None
    options: list[str] | None = None
    visible_when: dict[str, Any] | None = None
    conditions: dict[str, Any] | None = None
    dependencies: list[str] = Field(default_factory=list)
    applicable_protocols: list[str] = Field(default_factory=list)
    applicable_source_kinds: list[str] = Field(default_factory=list)
    applicable_channel_kinds: list[str] = Field(default_factory=list)
    applicable_detector_kinds: list[str] = Field(default_factory=list)


class CatalogResponse(ApiModel):
    """Versioned catalog envelope; legacy keys remain permissive/additive."""

    metadata_version: StrictInt | None = None
    default_medium_id: str | None = None
    default_scenario: dict[str, Any] | None = None
    field_defaults: dict[str, Any] = Field(default_factory=dict)
    fields: list[CatalogFieldMetadata] = Field(default_factory=list)
    media: list[dict[str, Any]] = Field(default_factory=list)
    sections: list[dict[str, Any]] = Field(default_factory=list)
    metrics: list[dict[str, Any]] = Field(default_factory=list)
    capabilities: dict[str, Any] = Field(default_factory=dict)


class PresetResponse(ApiModel):
    name: str
    digest: str
    scenario: dict[str, Any]


class PresetsResponse(ApiModel):
    presets: list[PresetResponse] = Field(default_factory=list)


class CostEstimateResponse(ApiModel):
    estimate_kind: Literal["upper_bound"]
    evaluations: StrictInt
    pulses_per_evaluation: StrictInt
    total_pulse_events: StrictInt
    estimated_max_circuits: StrictInt
    shots_per_circuit: StrictInt
    estimated_max_shots: StrictInt
    estimated_stored_events: StrictInt
    backend: Literal["statevector", "aer", "mixed"]
    full_event_log: StrictBool
    warnings: list[str]


class SweepCostEstimateResponse(CostEstimateResponse):
    """Sweep estimate adds compact payload/artifact admission bounds."""

    estimated_payload_bytes: StrictInt
    estimated_artifact_bytes: StrictInt
    estimated_total_bytes: StrictInt


class AdaptiveEveStudyProgressPhaseResponse(StrictContractModel):
    id: Literal["training", "evaluation"]
    start: StrictInt = Field(ge=0)
    total: StrictInt = Field(ge=1)
    policy_ids: list[StrictStr] | None = None


class AdaptiveEveStudyProgressPlanResponse(StrictContractModel):
    unit: Literal["bb84_block"]
    total: StrictInt = Field(ge=1)
    phases: list[AdaptiveEveStudyProgressPhaseResponse]


class AdaptiveEveStudyCostEstimateResponse(CostEstimateResponse):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    training_evaluations: StrictInt = Field(ge=1)
    evaluation_evaluations: StrictInt = Field(ge=1)
    policy_count: StrictInt = Field(ge=1)
    policy_ids: list[StrictStr]
    estimated_result_rows: StrictInt = Field(ge=1)
    estimated_artifact_bytes: StrictInt = Field(ge=1)
    progress_plan: AdaptiveEveStudyProgressPlanResponse


JobStatusValue = Literal[
    "queued",
    "running",
    "cancellation_requested",
    "cancelled",
    "timed_out",
    "done",
    "error",
    "interrupted",
    "expired",
]


class RunCreatedResponse(ApiModel):
    job_id: str
    status: JobStatusValue
    digest: str
    cost_estimate: CostEstimateResponse


class SweepCreatedResponse(ApiModel):
    job_id: str
    status: JobStatusValue
    cost_estimate: SweepCostEstimateResponse


class AdaptiveEveStudyCreatedResponse(StrictContractModel):
    job_id: StrictStr
    status: JobStatusValue
    digest: StrictStr
    policy_ids: list[StrictStr]
    progress_plan: AdaptiveEveStudyProgressPlanResponse
    cost_estimate: AdaptiveEveStudyCostEstimateResponse


class AdaptiveEveTrainingConfigResponse(StrictContractModel):
    episodes: StrictInt = Field(ge=1)
    blocks_per_episode: StrictInt = Field(ge=1)
    seed: StrictInt | None = Field(default=None, ge=0)
    retain_block_traces: Literal[False]


class AdaptiveEveEvaluationConfigResponse(AdaptiveEveTrainingConfigResponse):
    fixed_action_names: list[StrictStr] | None
    include_random_uniform: StrictBool
    include_public_heuristic: StrictBool


class AdaptiveEveTrainingEpisodeResponse(StrictContractModel):
    episode_index: StrictInt
    block_seeds: list[StrictInt]
    first_global_step: StrictInt
    last_global_step: StrictInt
    mean_reward_per_block: FiniteFloat
    eve_information_fraction: FiniteFloat | None
    public_abort_fraction: FiniteFloat | None
    undecidable_block_count: StrictInt
    block_count: StrictInt
    sifted_total: StrictInt
    exploration_count: StrictInt
    exploitation_count: StrictInt
    action_counts: dict[StrictStr, StrictInt]


class AdaptiveEveTrainingResultResponse(StrictContractModel):
    phase: Literal["training"]
    base_scenario_digest: StrictStr
    config: AdaptiveEveTrainingConfigResponse
    episode_metrics: list[AdaptiveEveTrainingEpisodeResponse]
    total_steps: StrictInt
    policy_digest: StrictStr


class AdaptiveEveEvaluationEpisodeResponse(StrictContractModel):
    policy_id: StrictStr
    episode_index: StrictInt
    block_seeds: list[StrictInt]
    mean_reward_per_block: FiniteFloat
    eve_information_fraction: FiniteFloat | None
    public_abort_fraction: FiniteFloat | None
    undecidable_block_count: StrictInt
    block_count: StrictInt
    sifted_total: StrictInt
    action_counts: dict[StrictStr, StrictInt]


class AdaptiveEveMetricAggregateResponse(StrictContractModel):
    n_total: StrictInt
    n_valid: StrictInt
    n_missing: StrictInt
    mean: FiniteFloat | None
    minimum: FiniteFloat | None
    maximum: FiniteFloat | None


class AdaptiveEvePolicySummaryResponse(StrictContractModel):
    policy_id: StrictStr
    episode_count: StrictInt
    mean_reward_per_block: AdaptiveEveMetricAggregateResponse
    eve_information_fraction: AdaptiveEveMetricAggregateResponse
    public_abort_fraction: AdaptiveEveMetricAggregateResponse
    action_counts: dict[StrictStr, StrictInt]


class AdaptiveEveEvaluationResultResponse(StrictContractModel):
    phase: Literal["evaluation"]
    config: AdaptiveEveEvaluationConfigResponse
    learning_applied: Literal[False]
    common_environment_seeds: Literal[True]
    policy_digest_before: StrictStr
    policy_digest_after: StrictStr
    policy_ids: list[StrictStr]
    episode_metrics: list[AdaptiveEveEvaluationEpisodeResponse]
    policy_summaries: list[AdaptiveEvePolicySummaryResponse]


class AdaptiveEveStudyProvenanceResponse(StrictContractModel):
    seed_derivation: Literal["sha256_labeled_v1"]
    training_seed: StrictInt | None = Field(default=None, ge=0)
    evaluation_seed: StrictInt | None = Field(default=None, ge=0)
    common_environment_seeds: Literal[True]
    training_reward_scope: Literal["simulator_diagnostic"]
    evaluation_learning_applied: Literal[False]
    warm_start_policy_digest: StrictStr | None


class AdaptiveEveStudyResultResponse(StrictContractModel):
    schema_version: Literal[1]
    kind: Literal["adaptive_eve_study"]
    analysis_scope: Literal["simulator_diagnostic"]
    requested_scenario_digest: StrictStr
    effective_scenario_digest: StrictStr
    progress_plan: AdaptiveEveStudyProgressPlanResponse
    training: AdaptiveEveTrainingResultResponse
    evaluation: AdaptiveEveEvaluationResultResponse
    policy: AdaptiveEvePolicyArtifactContract
    provenance: AdaptiveEveStudyProvenanceResponse


SweepScalar = StrictBool | StrictInt | FiniteFloat | StrictStr | None


class CompactSweepSummaryResponse(StrictContractModel):
    schema_version: Literal[2]
    row_count: StrictInt
    columns: dict[str, list[SweepScalar]]
    missing: dict[str, list[StrictInt]] = Field(default_factory=dict)


class CompactSweepResultResponse(StrictContractModel):
    """Versioned, metadata-factorized sweep artifact returned on demand."""

    schema_version: Literal[2]
    row_encoding: Literal["scalar-records-v1"]
    row_count: StrictInt
    requested_scenario_digest: str
    provenance: dict[str, Any]
    assessment: dict[str, Any]
    effective_model: dict[str, Any]
    row_invariants: dict[str, SweepScalar]
    rows: list[dict[str, SweepScalar]]
    provenance_columns: dict[str, Any] = Field(default_factory=dict)
    provenance_missing: dict[str, list[StrictInt]] = Field(default_factory=dict)
    assessment_columns: dict[str, Any] = Field(default_factory=dict)
    assessment_missing: dict[str, list[StrictInt]] = Field(default_factory=dict)
    effective_model_columns: dict[str, Any] = Field(default_factory=dict)
    effective_model_missing: dict[str, list[StrictInt]] = Field(default_factory=dict)
    summary: CompactSweepSummaryResponse


class JobProgressResponse(ApiModel):
    done: StrictInt
    total: StrictInt


class JobTimestampsResponse(ApiModel):
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None
    expires_at: str | None = None
    expired_at: str | None = None
    updated_at: str


class JobArtifactResponse(ApiModel):
    digest: str | None = None
    size_bytes: StrictInt


class JobStatusResponse(ApiModel):
    job_id: str
    kind: str
    status: JobStatusValue
    progress: JobProgressResponse
    elapsed_s: FiniteFloat
    timestamps: JobTimestampsResponse
    timed_out: StrictBool | None = None
    error: str | None = None
    error_code: str | None = None
    issues: list[dict[str, Any]] | None = None
    artifact: JobArtifactResponse | None = None
    result: dict[str, Any] | None = None
    result_summary: dict[str, Any] | None = None


class CancellationResponse(ApiModel):
    cancelled: StrictBool
    cancellation_requested: StrictBool | None = None
    status: JobStatusValue | None = None


class ScenarioValidationResponse(ApiModel):
    valid: StrictBool
    digest: str
    scenario: dict[str, Any]
    warnings: list[dict[str, Any]]


class ScenarioInspectionResponse(ScenarioValidationResponse):
    effective_digest: str
    effective_scenario: dict[str, Any]
    resolution_time_s: FiniteFloat
    characterizations: dict[str, dict[str, Any]]
    cost_estimate: CostEstimateResponse


class ExperimentCreateRequest(ScenarioRequest):
    name: str = "Experimento sin titulo"
    tags: list[StrictStr] = Field(default_factory=list)
    schema_version: StrictInt = 2
    last_result: ExperimentResult | None = None
    curve_recipes: list[dict[str, Any]] = Field(default_factory=list)
    runs: list[ExperimentRun] = Field(default_factory=list)
    curves: list[ExperimentCurve] = Field(default_factory=list)
    provenance: dict[str, Any] = Field(default_factory=dict)


class ExperimentUpdateRequest(ApiModel):
    name: str


class ExperimentImportRequest(ApiModel):
    experiment: dict[str, Any] | None = None

    def as_payload(self) -> dict[str, Any]:
        return self.model_dump(exclude_unset=True)


class ExperimentResponse(ApiModel):
    id: str
    origin: Literal["user"]
    name: str
    schema_version: StrictInt = 2
    digest: str
    scenario: dict[str, Any]
    tags: list[StrictStr]
    created_at: str
    updated_at: str
    last_result: ExperimentResult | None = None
    curve_recipes: list[dict[str, Any]] = Field(default_factory=list)
    runs: list[ExperimentRun] = Field(default_factory=list)
    curves: list[ExperimentCurve] = Field(default_factory=list)
    provenance: dict[str, Any] = Field(default_factory=dict)


class ExperimentEnvelopeResponse(ApiModel):
    experiment: ExperimentResponse


class ExperimentListResponse(ApiModel):
    """Backward-compatible envelope containing lightweight summaries."""

    experiments: list[ExperimentSummary]
    pagination: ExperimentPagination | None = None


class ExperimentRun(ApiModel):
    """Common run DTO; extra fields preserve producer-specific evidence."""

    job_id: str | None = None
    jobId: str | None = None
    run_id: str | None = None
    id: str | None = None
    digest: str | None = None
    result: dict[str, Any] | None = None


class ExperimentCurve(ApiModel):
    """Common curve DTO; metric/axis details remain producer-extensible."""

    job_id: str | None = None
    jobId: str | None = None
    curve_id: str | None = None
    id: str | None = None
    metric: str | None = None
    result: dict[str, Any] | None = None


class ExperimentResult(ApiModel):
    """Result summary DTO with typed evidence sections."""

    metrics: dict[str, Any] | None = None
    provenance: dict[str, Any] | None = None
    classical: dict[str, Any] | None = None
    qiskit: dict[str, Any] | None = None
    decoy: dict[str, Any] | None = None
    bell: dict[str, Any] | None = None
    event_sample: list[dict[str, Any]] | None = None


class ExperimentSummary(StrictContractModel):
    """List representation that intentionally omits scenario/results/logs."""

    id: str
    origin: Literal["user"]
    name: str
    schema_version: StrictInt
    digest: str
    tags: list[StrictStr]
    created_at: str
    updated_at: str
    runs_count: StrictInt = 0
    curves_count: StrictInt = 0


class ExperimentPagination(ApiModel):
    offset: StrictInt
    limit: StrictInt
    total: StrictInt
    has_more: StrictBool


class DeletionResponse(ApiModel):
    deleted: StrictBool


ExperimentListResponse.model_rebuild()
ExperimentCreateRequest.model_rebuild()
ExperimentResponse.model_rebuild()
