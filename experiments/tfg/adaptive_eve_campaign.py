"""Reproducible train-then-evaluate campaign for adaptive EVE.

The campaign trains one tabular Q-learning policy, persists and reloads its
versioned artifact, and evaluates the frozen policy against paired baselines.
All information and reward values are simulator diagnostics, not physical
measurements available to an online attacker.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from importlib import metadata
from pathlib import Path
from typing import Any

from qiskit_qkd import (
    PostProcessingConfig,
    Scenario,
    SourceConfig,
    t_interval,
)
from qiskit_qkd.adaptive import (
    AdaptiveEveBlock,
    AdaptiveEveConfig,
    AdaptiveEveEvaluationConfig,
    AdaptiveEveEvaluationResult,
    AdaptiveEveEvaluator,
    AdaptiveEveRunner,
    AdaptiveEveTrainer,
    AdaptiveEveTrainingConfig,
    EveAction,
    load_policy_artifact,
    write_policy_artifact,
)
from qiskit_qkd.backends import backend_from_scenario

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT_DIR = REPO_ROOT / "artifacts" / "tfg_adaptive_eve_campaign"
CONFIDENCE_LEVEL = 0.95
SCENARIO_SEED = 20_260_831
TRAINING_SEED = 3_101
EVALUATION_SEED = 9_107


@dataclass(frozen=True, slots=True)
class AdaptiveCampaignProfile:
    """Execution scale for one reproducible adaptive-EVE campaign."""

    name: str
    pulses: int
    training_episodes: int
    evaluation_episodes: int
    blocks_per_episode: int

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("name must be a non-empty string")
        for field_name in (
            "pulses",
            "training_episodes",
            "evaluation_episodes",
            "blocks_per_episode",
        ):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{field_name} must be a positive integer")


QUICK_PROFILE = AdaptiveCampaignProfile(
    name="quick",
    pulses=64,
    training_episodes=8,
    evaluation_episodes=4,
    blocks_per_episode=4,
)
THESIS_PROFILE = AdaptiveCampaignProfile(
    name="thesis",
    pulses=512,
    training_episodes=120,
    evaluation_episodes=50,
    blocks_per_episode=10,
)
PROFILES = {profile.name: profile for profile in (QUICK_PROFILE, THESIS_PROFILE)}


def _scenario(profile: AdaptiveCampaignProfile) -> Scenario:
    return Scenario(
        pulses=profile.pulses,
        clock_rate_hz=1_000_000.0,
        seed=SCENARIO_SEED,
        source=SourceConfig(
            kind="weak_coherent",
            mean_photon_number=0.8,
        ),
        post_processing=PostProcessingConfig(
            qber_abort_threshold=0.11,
            qber_sample_fraction=0.50,
        ),
    )


def _learner_config(profile: AdaptiveCampaignProfile) -> AdaptiveEveConfig:
    return AdaptiveEveConfig(
        blocks=profile.blocks_per_episode,
        learning_rate=0.25,
        discount_factor=0.80,
        initial_exploration_rate=0.90,
        minimum_exploration_rate=0.05,
        exploration_decay=0.995,
        safe_qber_ratio=0.60,
        critical_qber_ratio=0.90,
        gain_drop_tolerance=0.10,
        information_reward_weight=1.0,
        qber_risk_penalty_weight=0.35,
        abort_penalty_weight=1.0,
        gain_drop_penalty_weight=0.20,
    )


def _backend_for_scenario(scenario: Scenario):
    backend = backend_from_scenario(scenario)
    backend.max_circuits_per_job = 256
    backend.max_recorded_results = 0
    return backend


def _mean(values: Sequence[float]) -> float | None:
    return None if not values else math.fsum(values) / len(values)


def _summary(values: Sequence[float]) -> dict[str, int | float | None]:
    if not values:
        return {
            "n": 0,
            "estimate": None,
            "ci_lower": None,
            "ci_upper": None,
        }
    interval = t_interval(values, level=CONFIDENCE_LEVEL)
    return {
        "n": len(values),
        "estimate": _mean(values),
        "ci_lower": interval.lower,
        "ci_upper": interval.upper,
    }


def _evaluation_summaries(
    evaluation: AdaptiveEveEvaluationResult,
    evaluation_blocks: Sequence[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    metric_names = (
        "mean_reward_per_block",
        "eve_information_fraction",
        "public_abort_fraction",
    )
    lookup = {
        (row.agent_id, row.episode_index): row
        for row in evaluation.episodes
    }
    common = {
        metric: tuple(
            episode_index
            for episode_index in range(evaluation.config.episodes)
            if all(
                getattr(lookup[agent_id, episode_index].metrics, metric) is not None
                for agent_id in evaluation.agent_ids
            )
        )
        for metric in metric_names
    }
    summaries: list[dict[str, Any]] = []
    for agent_id in evaluation.agent_ids:
        rows = [row for row in evaluation.episodes if row.agent_id == agent_id]
        action_counts: Counter[str] = Counter()
        for row in rows:
            action_counts.update(row.action_counts)
        output: dict[str, Any] = {
            "agent_id": agent_id,
            "episode_count": len(rows),
            "action_counts": dict(sorted(action_counts.items())),
            "dominant_action": (
                None
                if not action_counts
                else action_counts.most_common(1)[0][0]
            ),
        }
        for metric in metric_names:
            values = [
                float(getattr(lookup[agent_id, index].metrics, metric))
                for index in common[metric]
            ]
            for key, value in _summary(values).items():
                output[f"{metric}_{key}"] = value
        agent_blocks = [
            row for row in evaluation_blocks if row["agent_id"] == agent_id
        ]
        for metric, prefix in (
            ("gain", "mean_gain"),
            ("public_qber", "mean_public_qber"),
        ):
            by_episode: dict[int, list[float]] = {}
            for row in agent_blocks:
                value = row[metric]
                if value is None:
                    continue
                by_episode.setdefault(int(row["episode"]), []).append(float(value))
            episode_means = [
                math.fsum(by_episode[index]) / len(by_episode[index])
                for index in sorted(by_episode)
                if by_episode[index]
            ]
            for key, value in _summary(episode_means).items():
                output[f"{prefix}_{key}"] = value
        summaries.append(output)

    adaptive_id = "adaptive_frozen"
    paired: list[dict[str, Any]] = []
    for agent_id in evaluation.agent_ids:
        if agent_id == adaptive_id:
            continue
        for metric in metric_names:
            differences = [
                float(getattr(lookup[adaptive_id, index].metrics, metric))
                - float(getattr(lookup[agent_id, index].metrics, metric))
                for index in common[metric]
            ]
            paired.append(
                {
                    "baseline_id": agent_id,
                    "metric": metric,
                    **_summary(differences),
                }
            )
    return summaries, paired


def _policy_rows(
    actions: Sequence[EveAction],
    q_table: Mapping[str, Mapping[str, float]],
    visits: Mapping[str, int],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for state, values in q_table.items():
        best_value = max(values.values())
        action = next(
            candidate
            for candidate in actions
            if math.isclose(
                values[candidate.name],
                best_value,
                rel_tol=1e-12,
                abs_tol=1e-12,
            )
        )
        rows.append(
            {
                "state": state,
                "training_visits": visits.get(state, 0),
                "selected_action": action.name,
                "selected_q_value": best_value,
                **{f"q_{name}": value for name, value in values.items()},
            }
        )
    return sorted(rows, key=lambda row: (-row["training_visits"], row["state"]))


def _write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    fieldnames = sorted({str(key) for row in rows for key in row})
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    key: (
                        json.dumps(value, ensure_ascii=False, sort_keys=True)
                        if isinstance(value, dict | list | tuple)
                        else value
                    )
                    for key, value in row.items()
                }
            )


def _write_json(path: Path, value: Mapping[str, Any]) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _save_figure(
    trajectory: Sequence[Mapping[str, Any]],
    action_names: Sequence[str],
    output_dir: Path,
) -> None:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as exc:
        raise RuntimeError("the campaign requires the locked plot extra") from exc

    episodes = [int(row["episode"]) for row in trajectory]
    rewards = [float(row["mean_reward_per_block"]) for row in trajectory]
    window = min(12, max(2, len(rewards) // 8))
    rolling = [
        math.fsum(rewards[max(0, index - window + 1) : index + 1])
        / min(window, index + 1)
        for index in range(len(rewards))
    ]
    plt.rcParams.update(
        {
            "font.size": 9,
            "axes.titlesize": 10,
            "axes.labelsize": 9,
            "legend.fontsize": 7.5,
            "figure.dpi": 140,
        }
    )
    figure, axes = plt.subplots(
        1,
        2,
        figsize=(11.4, 4.25),
        constrained_layout=True,
    )
    axes[0].plot(episodes, rewards, color="#8ca5bd", alpha=0.50, linewidth=0.8)
    axes[0].plot(
        episodes,
        rolling,
        color="#174a7e",
        linewidth=2.0,
        label=f"media móvil ({window} episodios)",
    )
    axes[0].axhline(0.0, color="#555555", linewidth=0.7)
    axes[0].set(
        xlabel="Episodio de entrenamiento",
        ylabel="Recompensa media por bloque",
        title="Evolución de la recompensa",
    )
    epsilon_axis = axes[0].twinx()
    epsilon_axis.plot(
        episodes,
        [float(row["epsilon_end"]) for row in trajectory],
        color="#bf6b35",
        linestyle="--",
        linewidth=1.1,
        label=r"$\epsilon$",
    )
    epsilon_axis.set_ylabel(r"Exploración $\epsilon$", color="#9b4f25")
    axes[0].legend(loc="lower right")

    colors = plt.get_cmap("tab10")
    for index, action_name in enumerate(action_names):
        axes[1].plot(
            episodes,
            [float(row[f"q_{action_name}"]) for row in trajectory],
            linewidth=1.35,
            color=colors(index % 10),
            label=action_name.replace("_", " "),
        )
    axes[1].axhline(0.0, color="#555555", linewidth=0.7)
    axes[1].set(
        xlabel="Episodio de entrenamiento",
        ylabel="Valor Q",
        title="Estado inicial: QBER y ganancia desconocidas",
    )
    axes[1].legend(ncol=2, loc="best")
    for axis in axes:
        axis.grid(True, alpha=0.20, linewidth=0.6)
    for extension in ("svg", "png"):
        figure.savefig(
            output_dir / f"adaptive_eve_learning.{extension}",
            dpi=220,
            bbox_inches="tight",
        )
    plt.close(figure)


def _git_state() -> dict[str, Any]:
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    source_status = subprocess.run(
        ["git", "status", "--porcelain", "--", "src/qiskit_qkd"],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    return {
        "commit": commit,
        "dirty": bool(status),
        "dirty_paths": status,
        "simulator_source_dirty": bool(source_status),
        "simulator_source_dirty_paths": source_status,
    }


def _version(package: str) -> str:
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return "unavailable"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run_campaign(
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    *,
    profile: AdaptiveCampaignProfile = THESIS_PROFILE,
    scenario: Scenario | None = None,
    allow_simulator_source_dirty: bool = False,
) -> dict[str, Any]:
    """Run training and paired evaluation, then publish an atomic bundle."""

    if scenario is None:
        scenario = _scenario(profile)
    if not isinstance(scenario, Scenario):
        raise TypeError("scenario must be a Scenario or None")
    if scenario.pulses != profile.pulses:
        raise ValueError("scenario.pulses must equal profile.pulses")
    destination = Path(output_dir)
    if destination.exists():
        raise FileExistsError(f"campaign output already exists: {destination}")
    provenance = _git_state()
    if provenance["simulator_source_dirty"] and not allow_simulator_source_dirty:
        raise RuntimeError(
            "the campaign refuses source changes under src/qiskit_qkd; use a "
            "clean worktree or pass --allow-source-dirty and retain the manifest"
        )
    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(
        tempfile.mkdtemp(prefix=f".{destination.name}-", dir=destination.parent)
    )
    learner_config = _learner_config(profile)
    runner = AdaptiveEveRunner(config=learner_config)
    actions = runner.compatible_actions(scenario)
    action_names = tuple(action.name for action in actions)
    initial_state = "qber:unknown|gain:unknown|source:weak_coherent"
    q_tracker: dict[str, dict[str, float]] = {}
    state_visits: Counter[str] = Counter()
    trajectory: list[dict[str, Any]] = []

    def on_training_block(block: AdaptiveEveBlock) -> None:
        state_visits[block.state_before] += 1
        values = q_tracker.setdefault(
            block.state_before,
            {name: 0.0 for name in action_names},
        )
        values[block.decision.action.name] = block.q_value_after
        if block.block_index < profile.blocks_per_episode - 1:
            q_tracker.setdefault(
                block.state_after,
                {name: 0.0 for name in action_names},
            )

    def on_training_episode(summary: Any) -> None:
        initial_values = q_tracker[initial_state]
        block_count = summary.metrics.block_count
        trajectory.append(
            {
                "episode": summary.episode_index + 1,
                "mean_reward_per_block": summary.metrics.mean_reward_per_block,
                "eve_information_fraction": summary.metrics.eve_information_fraction,
                "public_abort_fraction": summary.metrics.public_abort_fraction,
                "exploration_fraction": summary.exploration_count / block_count,
                "epsilon_end": learner_config.exploration_rate(
                    summary.last_global_step
                ),
                **{f"q_{name}": initial_values[name] for name in action_names},
            }
        )

    try:
        training = AdaptiveEveTrainer(runner).train(
            scenario,
            config=AdaptiveEveTrainingConfig(
                episodes=profile.training_episodes,
                blocks_per_episode=profile.blocks_per_episode,
                seed=TRAINING_SEED,
            ),
            backend_factory=_backend_for_scenario,
            on_block_completed=on_training_block,
            on_episode_completed=on_training_episode,
        )
        write_policy_artifact(stage / "policy.json", training.policy)
        policy = load_policy_artifact(stage / "policy.json")
        if policy.policy_digest != training.policy.policy_digest:
            raise RuntimeError("persisted policy digest changed after reloading")
        evaluation_blocks: list[dict[str, Any]] = []

        def on_evaluation_block(agent_id: str, block: AdaptiveEveBlock) -> None:
            evaluation_blocks.append(
                {
                    "agent_id": agent_id,
                    "episode": block.episode_index,
                    "block": block.block_index,
                    "seed": block.seed,
                    "state_before": block.state_before,
                    "state_after": block.state_after,
                    "action": block.decision.action.name,
                    "reward": block.reward.total,
                    "eve_information": (
                        block.result.metrics.eve_information_estimate
                    ),
                    "gain": block.observation.gain,
                    "public_qber": block.observation.public_qber,
                    "qber_sample_size": block.observation.qber_sample_size,
                    "public_abort": block.observation.threshold_exceeded,
                    "detected": block.result.metrics.detected,
                    "sifted": block.result.metrics.sifted,
                }
            )

        evaluation = AdaptiveEveEvaluator(runner).evaluate(
            scenario,
            policy=policy,
            config=AdaptiveEveEvaluationConfig(
                episodes=profile.evaluation_episodes,
                blocks_per_episode=profile.blocks_per_episode,
                seed=EVALUATION_SEED,
                fixed_action_names=(
                    "no_attack",
                    "intercept_balanced",
                    "pns_full",
                ),
                include_random_uniform=True,
                include_public_heuristic=True,
            ),
            backend_factory=_backend_for_scenario,
            on_block_completed=on_evaluation_block,
        )
        evaluation_summaries, paired = _evaluation_summaries(
            evaluation,
            evaluation_blocks,
        )
        policy_states = _policy_rows(actions, policy.q_table, state_visits)
        episode_rows = [
            {
                "agent_id": row.agent_id,
                "episode": row.episode_index,
                "block_seeds": row.block_seeds,
                **row.metrics.to_dict(),
                "action_counts": dict(row.action_counts),
            }
            for row in evaluation.episodes
        ]
        _write_csv(stage / "training_trajectory.csv", trajectory)
        _write_csv(stage / "evaluation_episodes.csv", episode_rows)
        _write_csv(stage / "evaluation_blocks.csv", evaluation_blocks)
        _write_csv(stage / "evaluation_summary.csv", evaluation_summaries)
        _write_csv(stage / "paired_differences.csv", paired)
        _write_csv(stage / "policy_states.csv", policy_states)
        _save_figure(trajectory, action_names, stage)
        provenance = {
            **provenance,
            "python": sys.version,
            "versions": {
                "qiskit-qkd": _version("qiskit-qkd"),
                "qiskit": _version("qiskit"),
                "qiskit-aer": _version("qiskit-aer"),
                "matplotlib": _version("matplotlib"),
            },
            "command": [sys.executable, *sys.argv],
            "generator": str(Path(__file__).resolve()),
            "generator_sha256": _sha256(Path(__file__).resolve()),
        }
        result = {
            "schema_version": 1,
            "profile": asdict(profile),
            "scenario": scenario.to_dict(),
            "scenario_digest": scenario.digest(),
            "training_seed": TRAINING_SEED,
            "evaluation_seed": EVALUATION_SEED,
            "learner_config": learner_config.to_dict(),
            "policy_digest": policy.policy_digest,
            "completed_steps": policy.completed_steps,
            "training_episodes": policy.training_episodes,
            "evaluation_agent_ids": list(evaluation.agent_ids),
            "evaluation_summary": evaluation_summaries,
            "paired_differences": paired,
            "policy_states": policy_states,
            "provenance": provenance,
            "limitations": [
                "The independent evaluation unit is one episode; its blocks are dependent.",
                "The reward uses simulator-only EVE information during offline training.",
                "One training seed and one declared weak-coherent scenario are studied.",
                "The outputs are pedagogical diagnostics, not finite-key security bounds.",
            ],
        }
        _write_json(stage / "results.json", result)
        files = sorted(path for path in stage.iterdir() if path.is_file())
        _write_json(
            stage / "manifest.json",
            {
                "schema_version": 1,
                "profile": profile.name,
                "policy_digest": policy.policy_digest,
                "files": {path.name: _sha256(path) for path in files},
                "provenance": provenance,
            },
        )
        os.replace(stage, destination)
        return result
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=sorted(PROFILES), default="thesis")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument(
        "--allow-source-dirty",
        action="store_true",
        help="run against source changes and record them in the manifest",
    )
    args = parser.parse_args(argv)
    result = run_campaign(
        args.output_dir,
        profile=PROFILES[args.profile],
        allow_simulator_source_dirty=args.allow_source_dirty,
    )
    print(
        f"Policy {result['policy_digest']} published in {args.output_dir}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "AdaptiveCampaignProfile",
    "PROFILES",
    "QUICK_PROFILE",
    "THESIS_PROFILE",
    "run_campaign",
]
