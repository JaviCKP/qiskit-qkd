"""Non-learning policies used as transparent adaptive-EVE baselines."""

from __future__ import annotations

import random
from collections.abc import Sequence

from qiskit_qkd._validation import require_non_negative_int

from .eve import EveAction, EveDecision, EveObservation, _normalize_actions


class _BaselinePolicy:
    def __init__(self, *, actions: Sequence[EveAction], seed: int) -> None:
        self.actions = _normalize_actions(actions)
        self.seed = require_non_negative_int("seed", seed)
        self._actions_by_name = {action.name: action for action in self.actions}

    def _allowed(self, actions: Sequence[EveAction]) -> tuple[EveAction, ...]:
        allowed = _normalize_actions(actions)
        for action in allowed:
            if self._actions_by_name.get(action.name) != action:
                raise ValueError(f"unknown or inconsistent action {action.name!r}")
        return allowed

    def snapshot(self) -> dict[str, dict[str, float]]:
        return {}

    def learned_policy(self) -> dict[str, str]:
        return {}


class FixedEvePolicy(_BaselinePolicy):
    def __init__(
        self,
        *,
        actions: Sequence[EveAction],
        action_name: str,
        seed: int,
    ) -> None:
        super().__init__(actions=actions, seed=seed)
        if action_name not in self._actions_by_name:
            raise ValueError(f"unknown fixed EVE action {action_name!r}")
        self.action = self._actions_by_name[action_name]
        self.agent_id = f"fixed:{action_name}"

    def choose_action(
        self,
        observation: EveObservation,
        *,
        block_index: int,
        allowed_actions: Sequence[EveAction],
        exploration_step: int | None = None,
    ) -> EveDecision:
        del observation, block_index, exploration_step
        allowed = self._allowed(allowed_actions)
        if self.action not in allowed:
            raise ValueError(f"fixed action {self.action.name!r} is not compatible")
        return EveDecision(
            action=self.action,
            mode="exploit",
            epsilon=0.0,
            q_value=0.0,
            reason=f"Fixed baseline always selects {self.action.name!r}.",
        )


class RandomUniformEvePolicy(_BaselinePolicy):
    agent_id = "random_uniform"

    def __init__(self, *, actions: Sequence[EveAction], seed: int) -> None:
        super().__init__(actions=actions, seed=seed)
        self._rng = random.Random(self.seed)

    def choose_action(
        self,
        observation: EveObservation,
        *,
        block_index: int,
        allowed_actions: Sequence[EveAction],
        exploration_step: int | None = None,
    ) -> EveDecision:
        del observation, block_index, exploration_step
        action = self._rng.choice(self._allowed(allowed_actions))
        return EveDecision(
            action=action,
            mode="explore",
            epsilon=1.0,
            q_value=0.0,
            reason=f"Uniform random baseline sampled {action.name!r}.",
        )


class PublicHeuristicEvePolicy(_BaselinePolicy):
    """Deterministic safety heuristic using only the public observation."""

    agent_id = "public_heuristic"

    def choose_action(
        self,
        observation: EveObservation,
        *,
        block_index: int,
        allowed_actions: Sequence[EveAction],
        exploration_step: int | None = None,
    ) -> EveDecision:
        del block_index, exploration_step
        allowed = self._allowed(allowed_actions)
        no_attack = next((action for action in allowed if action.kind == "none"), None)
        if no_attack is None:
            raise ValueError("public_heuristic requires a no_attack action")
        attacks = tuple(action for action in allowed if action.kind != "none")
        if (
            not attacks
            or observation.qber_band in {"unknown", "critical", "aborted"}
            or observation.gain_trend == "down"
        ):
            action = no_attack
            reason = (
                "Public heuristic selected no_attack for missing or risky feedback."
            )
        elif observation.qber_band == "watch":
            action = min(attacks, key=_attack_score)
            reason = "Public heuristic selected the least aggressive compatible attack."
        else:
            action = max(attacks, key=_attack_score)
            reason = (
                "Public heuristic selected the strongest attack in a safe public state."
            )
        return EveDecision(
            action=action,
            mode="exploit",
            epsilon=0.0,
            q_value=0.0,
            reason=reason,
        )


def _attack_score(action: EveAction) -> tuple[float, float, str]:
    if action.kind == "intercept_resend":
        return (action.intercept_probability, 0.0, action.name)
    return (
        action.pns_split_probability,
        action.pns_block_single_photon_probability,
        action.name,
    )


__all__ = [
    "FixedEvePolicy",
    "PublicHeuristicEvePolicy",
    "RandomUniformEvePolicy",
]
