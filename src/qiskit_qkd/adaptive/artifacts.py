"""Versioned, validated policy artifacts for adaptive EVE."""

from __future__ import annotations

import hashlib
import hmac
import math
import os
import re
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Self

from qiskit_qkd import __version__
from qiskit_qkd._json import JSONObject, dumps_canonical, dumps_pretty, loads_object
from qiskit_qkd._validation import (
    reject_unknown_fields,
    require_non_empty_str,
    require_non_negative_int,
)
from qiskit_qkd.config import Scenario

from .eve import (
    AdaptiveEveConfig,
    EveAction,
    EveDecision,
    EveObservation,
    _normalize_actions,
    _require_adaptive_scenario,
)

ADAPTIVE_EVE_POLICY_SCHEMA_VERSION = 1
ADAPTIVE_EVE_STATE_ENCODER_VERSION = 1
DEFAULT_MAX_POLICY_ARTIFACT_BYTES = 8 * 1024 * 1024
_POLICY_ARTIFACT_TYPE = "adaptive_eve_policy"
_ALGORITHM = "tabular_q_learning"
_STATE_PATTERN = re.compile(
    r"^qber:(unknown|safe|watch|critical|aborted)\|"
    r"gain:(unknown|down|stable|up)\|"
    r"source:(single_photon|weak_coherent)$",
)


@dataclass(frozen=True, slots=True)
class AdaptiveEveStateEncoderSpec:
    schema_version: int
    name: str
    safe_qber_ratio: float
    critical_qber_ratio: float
    gain_drop_tolerance: float

    @classmethod
    def from_config(cls, config: AdaptiveEveConfig) -> Self:
        return cls(
            schema_version=ADAPTIVE_EVE_STATE_ENCODER_VERSION,
            name="public_qber_gain_source_v1",
            safe_qber_ratio=config.safe_qber_ratio,
            critical_qber_ratio=config.critical_qber_ratio,
            gain_drop_tolerance=config.gain_drop_tolerance,
        )

    def to_dict(self) -> JSONObject:
        return {
            "schema_version": self.schema_version,
            "name": self.name,
            "safe_qber_ratio": self.safe_qber_ratio,
            "critical_qber_ratio": self.critical_qber_ratio,
            "gain_drop_tolerance": self.gain_drop_tolerance,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> Self:
        if not isinstance(value, Mapping):
            raise TypeError("state_encoder must be a mapping")
        reject_unknown_fields(
            "AdaptiveEveStateEncoderSpec",
            value,
            {
                "schema_version",
                "name",
                "safe_qber_ratio",
                "critical_qber_ratio",
                "gain_drop_tolerance",
            },
        )
        version = _require_exact_version(
            "state_encoder.schema_version",
            value["schema_version"],
            ADAPTIVE_EVE_STATE_ENCODER_VERSION,
        )
        name = require_non_empty_str("state_encoder.name", value["name"])
        if name != "public_qber_gain_source_v1":
            raise ValueError("unsupported adaptive EVE state encoder")
        config = AdaptiveEveConfig(
            blocks=1,
            safe_qber_ratio=value["safe_qber_ratio"],
            critical_qber_ratio=value["critical_qber_ratio"],
            gain_drop_tolerance=value["gain_drop_tolerance"],
        )
        return cls(
            schema_version=version,
            name=name,
            safe_qber_ratio=config.safe_qber_ratio,
            critical_qber_ratio=config.critical_qber_ratio,
            gain_drop_tolerance=config.gain_drop_tolerance,
        )


@dataclass(frozen=True, slots=True)
class AdaptiveEveEnvironmentSignature:
    schema_version: int
    semantic_scenario_digest: str
    protocol_name: str
    source_mode: str
    attack_position: str

    @classmethod
    def from_scenario(cls, scenario: Scenario) -> Self:
        if not isinstance(scenario, Scenario):
            raise TypeError("scenario must be a Scenario")
        source_mode = (
            "weak_coherent"
            if scenario.source.kind in {"weak_coherent", "decoy_weak_coherent"}
            else "single_photon"
        )
        return cls(
            schema_version=1,
            semantic_scenario_digest=_semantic_scenario_digest(scenario),
            protocol_name=scenario.protocol.name.lower(),
            source_mode=source_mode,
            attack_position=scenario.eavesdropper.attack_position,
        )

    def to_dict(self) -> JSONObject:
        return {
            "schema_version": self.schema_version,
            "semantic_scenario_digest": self.semantic_scenario_digest,
            "protocol_name": self.protocol_name,
            "source_mode": self.source_mode,
            "attack_position": self.attack_position,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> Self:
        if not isinstance(value, Mapping):
            raise TypeError("environment must be a mapping")
        reject_unknown_fields(
            "AdaptiveEveEnvironmentSignature",
            value,
            {
                "schema_version",
                "semantic_scenario_digest",
                "protocol_name",
                "source_mode",
                "attack_position",
            },
        )
        version = _require_exact_version(
            "environment.schema_version",
            value["schema_version"],
            1,
        )
        digest = _require_sha256(
            "environment.semantic_scenario_digest",
            value["semantic_scenario_digest"],
        )
        protocol_name = require_non_empty_str(
            "environment.protocol_name",
            value["protocol_name"],
        ).lower()
        if protocol_name != "bb84":
            raise ValueError("environment.protocol_name must be bb84")
        source_mode = require_non_empty_str(
            "environment.source_mode",
            value["source_mode"],
        )
        if source_mode not in {"single_photon", "weak_coherent"}:
            raise ValueError("environment.source_mode is unsupported")
        return cls(
            schema_version=version,
            semantic_scenario_digest=digest,
            protocol_name=protocol_name,
            source_mode=source_mode,
            attack_position=require_non_empty_str(
                "environment.attack_position",
                value["attack_position"],
            ),
        )


@dataclass(frozen=True, slots=True)
class AdaptiveEvePolicyArtifact:
    """Portable policy plus the semantics required to interpret its Q-table."""

    schema_version: int
    artifact_type: str
    algorithm: str
    state_encoder: AdaptiveEveStateEncoderSpec
    environment: AdaptiveEveEnvironmentSignature
    actions: tuple[EveAction, ...]
    action_catalog_digest: str
    q_table: Mapping[str, Mapping[str, float]]
    fallback_action: str
    learner_config: AdaptiveEveConfig
    policy_seed: int
    completed_steps: int
    training_episodes: int
    library_version: str
    parent_policy_digest: str | None
    policy_digest: str

    @classmethod
    def create(
        cls,
        *,
        scenario: Scenario,
        actions: Sequence[EveAction],
        learner_config: AdaptiveEveConfig,
        q_table: Mapping[str, Mapping[str, int | float]],
        policy_seed: int,
        completed_steps: int,
        training_episodes: int,
        parent_policy_digest: str | None = None,
    ) -> Self:
        _require_adaptive_scenario(scenario)
        normalized_actions = _normalize_actions(actions)
        environment = AdaptiveEveEnvironmentSignature.from_scenario(scenario)
        _require_catalog_compatible_environment(normalized_actions, environment)
        normalized_q_table = _normalize_q_table(
            q_table,
            actions=normalized_actions,
            source_mode=environment.source_mode,
        )
        fallback_action = _require_no_attack_fallback(normalized_actions)
        normalized_steps = require_non_negative_int(
            "completed_steps",
            completed_steps,
        )
        normalized_episodes = require_non_negative_int(
            "training_episodes",
            training_episodes,
        )
        _require_training_metadata(
            completed_steps=normalized_steps,
            training_episodes=normalized_episodes,
            q_table=normalized_q_table,
        )
        fields: dict[str, Any] = {
            "schema_version": ADAPTIVE_EVE_POLICY_SCHEMA_VERSION,
            "artifact_type": _POLICY_ARTIFACT_TYPE,
            "algorithm": _ALGORITHM,
            "state_encoder": AdaptiveEveStateEncoderSpec.from_config(
                learner_config,
            ),
            "environment": environment,
            "actions": normalized_actions,
            "action_catalog_digest": _action_catalog_digest(normalized_actions),
            "q_table": normalized_q_table,
            "fallback_action": fallback_action,
            "learner_config": learner_config,
            "policy_seed": require_non_negative_int("policy_seed", policy_seed),
            "completed_steps": normalized_steps,
            "training_episodes": normalized_episodes,
            "library_version": str(__version__),
            "parent_policy_digest": (
                None
                if parent_policy_digest is None
                else _require_sha256("parent_policy_digest", parent_policy_digest)
            ),
        }
        fields["policy_digest"] = _policy_digest(fields)
        return cls(**fields)

    def __post_init__(self) -> None:
        _require_exact_version(
            "schema_version",
            self.schema_version,
            ADAPTIVE_EVE_POLICY_SCHEMA_VERSION,
        )
        if self.artifact_type != _POLICY_ARTIFACT_TYPE:
            raise ValueError("artifact_type must be adaptive_eve_policy")
        if self.algorithm != _ALGORITHM:
            raise ValueError("algorithm must be tabular_q_learning")
        if not isinstance(self.state_encoder, AdaptiveEveStateEncoderSpec):
            raise TypeError("state_encoder must be an AdaptiveEveStateEncoderSpec")
        if not isinstance(self.environment, AdaptiveEveEnvironmentSignature):
            raise TypeError(
                "environment must be an AdaptiveEveEnvironmentSignature",
            )
        if not isinstance(self.learner_config, AdaptiveEveConfig):
            raise TypeError("learner_config must be an AdaptiveEveConfig")
        validated_encoder = AdaptiveEveStateEncoderSpec.from_dict(
            self.state_encoder.to_dict(),
        )
        if validated_encoder != AdaptiveEveStateEncoderSpec.from_config(
            self.learner_config,
        ):
            raise ValueError(
                "state_encoder does not match learner_config state bins",
            )
        validated_environment = AdaptiveEveEnvironmentSignature.from_dict(
            self.environment.to_dict(),
        )
        object.__setattr__(self, "state_encoder", validated_encoder)
        object.__setattr__(self, "environment", validated_environment)
        actions = _normalize_actions(self.actions)
        _require_catalog_compatible_environment(actions, self.environment)
        expected_catalog_digest = _action_catalog_digest(actions)
        _require_sha256("action_catalog_digest", self.action_catalog_digest)
        if not hmac.compare_digest(
            self.action_catalog_digest,
            expected_catalog_digest,
        ):
            raise ValueError("action_catalog_digest does not match actions")
        normalized_q_table = _normalize_q_table(
            self.q_table,
            actions=actions,
            source_mode=self.environment.source_mode,
        )
        fallback = _require_no_attack_fallback(actions)
        if self.fallback_action != fallback:
            raise ValueError("fallback_action must be no_attack")
        require_non_negative_int("policy_seed", self.policy_seed)
        completed_steps = require_non_negative_int(
            "completed_steps",
            self.completed_steps,
        )
        training_episodes = require_non_negative_int(
            "training_episodes",
            self.training_episodes,
        )
        _require_training_metadata(
            completed_steps=completed_steps,
            training_episodes=training_episodes,
            q_table=normalized_q_table,
        )
        require_non_empty_str("library_version", self.library_version)
        if self.parent_policy_digest is not None:
            _require_sha256("parent_policy_digest", self.parent_policy_digest)
        _require_sha256("policy_digest", self.policy_digest)
        object.__setattr__(self, "actions", actions)
        object.__setattr__(self, "q_table", _freeze_q_table(normalized_q_table))
        expected_policy_digest = _policy_digest(self._fields_without_digest())
        if not hmac.compare_digest(self.policy_digest, expected_policy_digest):
            raise ValueError("policy_digest does not match the policy artifact")

    def require_compatible_scenario(self, scenario: Scenario) -> None:
        actual = AdaptiveEveEnvironmentSignature.from_scenario(scenario)
        if actual != self.environment:
            raise ValueError(
                "scenario is incompatible with the policy environment signature",
            )

    def _fields_without_digest(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "artifact_type": self.artifact_type,
            "algorithm": self.algorithm,
            "state_encoder": self.state_encoder,
            "environment": self.environment,
            "actions": self.actions,
            "action_catalog_digest": self.action_catalog_digest,
            "q_table": self.q_table,
            "fallback_action": self.fallback_action,
            "learner_config": self.learner_config,
            "policy_seed": self.policy_seed,
            "completed_steps": self.completed_steps,
            "training_episodes": self.training_episodes,
            "library_version": self.library_version,
            "parent_policy_digest": self.parent_policy_digest,
        }

    def to_dict(self) -> JSONObject:
        payload = _artifact_payload(self._fields_without_digest())
        payload["policy_digest"] = self.policy_digest
        return payload

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> Self:
        if not isinstance(value, Mapping):
            raise TypeError("adaptive EVE policy artifact must be a mapping")
        allowed = {
            "schema_version",
            "artifact_type",
            "algorithm",
            "state_encoder",
            "environment",
            "actions",
            "action_catalog_digest",
            "q_table",
            "fallback_action",
            "learner_config",
            "policy_seed",
            "completed_steps",
            "training_episodes",
            "library_version",
            "parent_policy_digest",
            "policy_digest",
        }
        reject_unknown_fields("AdaptiveEvePolicyArtifact", value, allowed)
        missing = allowed - set(value)
        if missing:
            raise ValueError(
                "AdaptiveEvePolicyArtifact missing field(s): "
                + ", ".join(sorted(missing)),
            )
        actions_value = value["actions"]
        if not isinstance(actions_value, list | tuple):
            raise TypeError("actions must be a JSON array")
        actions = tuple(EveAction.from_dict(item) for item in actions_value)
        return cls(
            schema_version=_require_exact_version(
                "schema_version",
                value["schema_version"],
                ADAPTIVE_EVE_POLICY_SCHEMA_VERSION,
            ),
            artifact_type=require_non_empty_str(
                "artifact_type",
                value["artifact_type"],
            ),
            algorithm=require_non_empty_str("algorithm", value["algorithm"]),
            state_encoder=AdaptiveEveStateEncoderSpec.from_dict(
                _require_mapping("state_encoder", value["state_encoder"]),
            ),
            environment=AdaptiveEveEnvironmentSignature.from_dict(
                _require_mapping("environment", value["environment"]),
            ),
            actions=actions,
            action_catalog_digest=_require_sha256(
                "action_catalog_digest",
                value["action_catalog_digest"],
            ),
            q_table=_require_mapping("q_table", value["q_table"]),
            fallback_action=require_non_empty_str(
                "fallback_action",
                value["fallback_action"],
            ),
            learner_config=AdaptiveEveConfig.from_dict(
                _require_mapping("learner_config", value["learner_config"]),
            ),
            policy_seed=require_non_negative_int("policy_seed", value["policy_seed"]),
            completed_steps=require_non_negative_int(
                "completed_steps",
                value["completed_steps"],
            ),
            training_episodes=require_non_negative_int(
                "training_episodes",
                value["training_episodes"],
            ),
            library_version=require_non_empty_str(
                "library_version",
                value["library_version"],
            ),
            parent_policy_digest=(
                None
                if value["parent_policy_digest"] is None
                else _require_sha256(
                    "parent_policy_digest",
                    value["parent_policy_digest"],
                )
            ),
            policy_digest=_require_sha256("policy_digest", value["policy_digest"]),
        )

    def to_json(self) -> str:
        return dumps_pretty(self.to_dict())

    @classmethod
    def from_json(cls, payload: str) -> Self:
        return cls.from_dict(loads_object(payload))


class FrozenEvePolicy:
    """Immutable greedy policy used only for evaluation."""

    def __init__(self, artifact: AdaptiveEvePolicyArtifact) -> None:
        if not isinstance(artifact, AdaptiveEvePolicyArtifact):
            raise TypeError("artifact must be an AdaptiveEvePolicyArtifact")
        self.artifact = artifact
        self.actions = artifact.actions
        self.seed = artifact.policy_seed
        self._actions_by_name = {action.name: action for action in self.actions}

    @classmethod
    def from_artifact(cls, artifact: AdaptiveEvePolicyArtifact) -> Self:
        return cls(artifact)

    def choose_action(
        self,
        observation: EveObservation,
        *,
        block_index: int,
        allowed_actions: Sequence[EveAction],
        exploration_step: int | None = None,
    ) -> EveDecision:
        del block_index, exploration_step
        if not isinstance(observation, EveObservation):
            raise TypeError("observation must be an EveObservation")
        allowed = _normalize_actions(allowed_actions)
        for action in allowed:
            if self._actions_by_name.get(action.name) != action:
                raise ValueError(f"unknown or inconsistent action {action.name!r}")
        values = self.artifact.q_table.get(observation.state_key)
        if values is None:
            fallback = self._actions_by_name[self.artifact.fallback_action]
            if fallback not in allowed:
                raise ValueError("no_attack fallback is not allowed in this scenario")
            return EveDecision(
                action=fallback,
                mode="exploit",
                epsilon=0.0,
                q_value=0.0,
                reason=(
                    "Frozen evaluation used no_attack because state "
                    f"{observation.state_key!r} was not present in the artifact."
                ),
            )
        best_value = max(values[action.name] for action in allowed)
        action = next(
            candidate
            for candidate in self.actions
            if candidate in allowed
            and math.isclose(
                values[candidate.name],
                best_value,
                rel_tol=1e-12,
                abs_tol=1e-12,
            )
        )
        return EveDecision(
            action=action,
            mode="exploit",
            epsilon=0.0,
            q_value=values[action.name],
            reason=(
                f"Frozen evaluation selected {action.name!r} deterministically "
                f"for state {observation.state_key!r}."
            ),
        )

    def snapshot(self) -> dict[str, dict[str, float]]:
        return {
            state: dict(values)
            for state, values in self.artifact.q_table.items()
        }

    def learned_policy(self) -> dict[str, str]:
        result: dict[str, str] = {}
        for state, values in sorted(self.artifact.q_table.items()):
            best = max(values.values())
            result[state] = next(
                action.name
                for action in self.actions
                if math.isclose(
                    values[action.name],
                    best,
                    rel_tol=1e-12,
                    abs_tol=1e-12,
                )
            )
        return result


def write_policy_artifact(
    path: str | os.PathLike[str],
    artifact: AdaptiveEvePolicyArtifact,
) -> Path:
    """Atomically persist one validated policy artifact."""

    if not isinstance(artifact, AdaptiveEvePolicyArtifact):
        raise TypeError("artifact must be an AdaptiveEvePolicyArtifact")
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    data = artifact.to_json().encode("utf-8")
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.",
        dir=destination.parent,
    )
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, destination)
    except BaseException:
        try:
            os.unlink(temporary_name)
        except OSError:
            pass
        raise
    return destination


def load_policy_artifact(
    path: str | os.PathLike[str],
    *,
    max_bytes: int = DEFAULT_MAX_POLICY_ARTIFACT_BYTES,
) -> AdaptiveEvePolicyArtifact:
    """Load a bounded policy JSON file and validate it before use."""

    limit = require_non_negative_int("max_bytes", max_bytes)
    if limit == 0:
        raise ValueError("max_bytes must be greater than 0")
    source = Path(path)
    with source.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError(
            f"policy artifact exceeds the maximum of {limit} bytes",
        )
    return AdaptiveEvePolicyArtifact.from_json(data.decode("utf-8"))


def _semantic_scenario_digest(scenario: Scenario) -> str:
    payload = scenario.to_dict(schema_version=1)
    semantic: JSONObject = {
        "pulses": payload["pulses"],
        "clock_rate_hz": payload["clock_rate_hz"],
        "protocol": payload["protocol"],
        "source": payload["source"],
        "channel": payload["channel"],
        "detector": payload["detector"],
        "timing": payload["timing"],
        "post_processing": payload["post_processing"],
        "e91": payload["e91"],
        "dynamic": payload["dynamic"],
        "attack_position": scenario.eavesdropper.attack_position,
    }
    return hashlib.sha256(dumps_canonical(semantic).encode("utf-8")).hexdigest()


def _require_catalog_compatible_environment(
    actions: Sequence[EveAction],
    environment: AdaptiveEveEnvironmentSignature,
) -> None:
    if environment.source_mode == "weak_coherent":
        return
    incompatible = [
        action.name
        for action in actions
        if action.kind == "photon_number_splitting"
    ]
    if incompatible:
        raise ValueError(
            "actions "
            f"{incompatible!r} are incompatible with source_mode="
            f"{environment.source_mode!r}",
        )


def _require_training_metadata(
    *,
    completed_steps: int,
    training_episodes: int,
    q_table: Mapping[str, Mapping[str, float]],
) -> None:
    if completed_steps < training_episodes:
        raise ValueError(
            "completed_steps must be at least training_episodes because each "
            "trained episode contains one or more blocks",
        )
    if training_episodes > 0 and not q_table:
        raise ValueError("q_table must not be empty after a trained episode")


def _normalize_q_table(
    value: Mapping[str, Mapping[str, int | float]],
    *,
    actions: Sequence[EveAction],
    source_mode: str,
) -> dict[str, dict[str, float]]:
    if not isinstance(value, Mapping):
        raise TypeError("q_table must be a mapping")
    action_names = {action.name for action in actions}
    result: dict[str, dict[str, float]] = {}
    for state, row in value.items():
        if not isinstance(state, str) or _STATE_PATTERN.fullmatch(state) is None:
            raise ValueError(f"invalid adaptive EVE state key {state!r}")
        if not state.endswith(f"source:{source_mode}"):
            raise ValueError(
                f"state {state!r} is incompatible with source mode {source_mode!r}",
            )
        if not isinstance(row, Mapping):
            raise TypeError(f"q_table[{state!r}] must be a mapping")
        if set(row) != action_names:
            raise ValueError(
                f"q_table[{state!r}] actions must exactly match the catalog",
            )
        normalized_row: dict[str, float] = {}
        for action_name in sorted(action_names):
            raw = row[action_name]
            if not isinstance(raw, int | float) or isinstance(raw, bool):
                raise TypeError(
                    f"q_table[{state!r}][{action_name!r}] must be a number",
                )
            number = float(raw)
            if not math.isfinite(number):
                raise ValueError(
                    f"q_table[{state!r}][{action_name!r}] must be finite",
                )
            normalized_row[action_name] = number
        result[state] = normalized_row
    return result


def _freeze_q_table(
    value: Mapping[str, Mapping[str, float]],
) -> Mapping[str, Mapping[str, float]]:
    return MappingProxyType(
        {
            state: MappingProxyType(dict(row))
            for state, row in value.items()
        },
    )


def _artifact_payload(fields: Mapping[str, Any]) -> JSONObject:
    return {
        "schema_version": fields["schema_version"],
        "artifact_type": fields["artifact_type"],
        "algorithm": fields["algorithm"],
        "state_encoder": fields["state_encoder"].to_dict(),
        "environment": fields["environment"].to_dict(),
        "actions": [action.to_dict() for action in fields["actions"]],
        "action_catalog_digest": fields["action_catalog_digest"],
        "q_table": {
            state: dict(row)
            for state, row in fields["q_table"].items()
        },
        "fallback_action": fields["fallback_action"],
        "learner_config": fields["learner_config"].to_dict(),
        "policy_seed": fields["policy_seed"],
        "completed_steps": fields["completed_steps"],
        "training_episodes": fields["training_episodes"],
        "library_version": fields["library_version"],
        "parent_policy_digest": fields["parent_policy_digest"],
    }


def _policy_digest(fields: Mapping[str, Any]) -> str:
    return hashlib.sha256(
        dumps_canonical(_artifact_payload(fields)).encode("utf-8"),
    ).hexdigest()


def _action_catalog_digest(actions: Sequence[EveAction]) -> str:
    payload: JSONObject = {"actions": [action.to_dict() for action in actions]}
    return hashlib.sha256(dumps_canonical(payload).encode("utf-8")).hexdigest()


def _require_no_attack_fallback(actions: Sequence[EveAction]) -> str:
    for action in actions:
        if action.name == "no_attack" and action.kind == "none":
            return action.name
    raise ValueError("policy action catalog requires a no_attack fallback")


def _require_exact_version(name: str, value: Any, expected: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise TypeError(f"{name} must be an integer")
    if value != expected:
        raise ValueError(f"unsupported {name} {value!r}; expected {expected}")
    return value


def _require_sha256(name: str, value: Any) -> str:
    normalized = require_non_empty_str(name, value).lower()
    if len(normalized) != 64 or any(
        character not in "0123456789abcdef" for character in normalized
    ):
        raise ValueError(f"{name} must be a lowercase SHA-256 hex digest")
    return normalized


def _require_mapping(name: str, value: Any) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise TypeError(f"{name} must be a mapping")
    return value


__all__ = [
    "ADAPTIVE_EVE_POLICY_SCHEMA_VERSION",
    "ADAPTIVE_EVE_STATE_ENCODER_VERSION",
    "AdaptiveEveEnvironmentSignature",
    "AdaptiveEvePolicyArtifact",
    "AdaptiveEveStateEncoderSpec",
    "DEFAULT_MAX_POLICY_ARTIFACT_BYTES",
    "FrozenEvePolicy",
    "load_policy_artifact",
    "write_policy_artifact",
]
