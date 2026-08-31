"""Reproducible paired execution and all-or-nothing artifact publication."""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from qiskit_qkd import Scenario
from qiskit_qkd.experiments import write_artifact

from .common import (
    CancellationCheck,
    aggregate_run_rows,
    extract_run_row,
    modify_scenario_parameter,
    run_scenario,
)
from .configuration import DEFAULT_CONFIG, TFGExperimentConfig
from .plotting import save_experiment_figure

_SAFE_EXPERIMENT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


@dataclass(frozen=True, slots=True)
class ExperimentCase:
    """One scenario point; repetitions are supplied centrally by the runner."""

    label: str
    scenario: Scenario
    parameter_name: str | None = None
    parameter_value: Any = None

    def __post_init__(self) -> None:
        if not isinstance(self.label, str) or not self.label.strip():
            raise ValueError("case label must be a non-empty string")
        if not isinstance(self.scenario, Scenario):
            raise TypeError("case scenario must be a Scenario")


@dataclass(frozen=True, slots=True)
class ArtifactBundle:
    """Paths published by a completed experiment."""

    output_dir: Path
    manifest: Path
    raw_csv: Path
    aggregate_manifest: Path
    aggregate_csv: Path
    configuration: Path
    svg: Path
    png: Path
    summary: Path


def sweep_cases(
    base_scenario: Scenario,
    *,
    parameter: str,
    values: Sequence[Any],
    label_format: str = "{parameter}={value}",
) -> list[ExperimentCase]:
    """Build a validated one-parameter sweep without mutating the baseline."""

    if not values:
        raise ValueError("sweep values must not be empty")
    return [
        ExperimentCase(
            label=label_format.format(parameter=parameter, value=value, index=index),
            scenario=modify_scenario_parameter(base_scenario, parameter, value),
            parameter_name=parameter,
            parameter_value=value,
        )
        for index, value in enumerate(values)
    ]


def _utc_stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ")


def _check_experiment_id(experiment_id: str) -> None:
    if not isinstance(experiment_id, str) or not _SAFE_EXPERIMENT_ID.fullmatch(
        experiment_id
    ):
        raise ValueError(
            "experiment_id must use only letters, digits, underscores, and hyphens"
        )


def _atomic_text(path: Path, text: str) -> None:
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temporary, path)


def _summary_markdown(
    experiment_id: str,
    rows: Sequence[dict[str, Any]],
    aggregate: Sequence[dict[str, Any]],
    confidence_level: float,
) -> str:
    lines = [
        f"# {experiment_id}",
        "",
        "Resumen de ejecución y trazabilidad. No contiene conclusiones científicas.",
        "",
        f"- Ejecuciones completadas: {len(rows)}",
        f"- Casos: {len(aggregate)}",
        f"- Nivel de confianza configurado: {confidence_level:.3f}",
        "- QBER: usar `qber_defined`, `qber_value`, `qber_error_count` y "
        "`qber_bit_count`.",
        "- Tasa: usar `rate_estimate_bps` junto con `rate_status` y "
        "`rate_applicable`.",
        "- Los campos `legacy_*` se conservan únicamente para auditoría.",
        "",
        "| Caso | Protocolo | Repeticiones | QBER definida |",
        "| --- | --- | ---: | ---: |",
    ]
    for summary in aggregate:
        lines.append(
            f"| {summary['case_label']} | {summary['protocol']} | "
            f"{summary['samples']} | {summary['qber_value_finite_count']} |"
        )
    return "\n".join(lines) + "\n"


def _used_configuration(
    config: TFGExperimentConfig,
    *,
    experiment_id: str,
    cases: Sequence[ExperimentCase],
) -> dict[str, Any]:
    return {
        "experiment_id": experiment_id,
        "framework": config.to_dict(),
        "cases": [
            {
                "label": case.label,
                "parameter_name": case.parameter_name,
                "parameter_value": case.parameter_value,
                "requested_scenario": case.scenario.to_dict(),
                "requested_scenario_digest": case.scenario.digest(),
            }
            for case in cases
        ],
    }


def run_experiment(
    experiment_id: str,
    cases: Sequence[ExperimentCase],
    *,
    config: TFGExperimentConfig = DEFAULT_CONFIG,
    output_dir: Path | None = None,
    cancellation_check: CancellationCheck | None = None,
    generator_path: Path | None = None,
) -> ArtifactBundle:
    """Run paired repeats and publish a complete bundle without overwriting."""

    _check_experiment_id(experiment_id)
    cases = tuple(cases)
    if not cases:
        raise ValueError("experiment cases must not be empty")
    labels = [case.label for case in cases]
    if len(set(labels)) != len(labels):
        raise ValueError("experiment case labels must be unique")
    if cancellation_check is not None:
        cancellation_check()

    timestamp = _utc_stamp()
    final_dir = (
        Path(output_dir)
        if output_dir is not None
        else config.output_root
        / config.run_name_format.format(
            experiment_id=experiment_id,
            timestamp_utc=timestamp,
        )
    )
    if final_dir.exists():
        raise FileExistsError(
            f"experiment output already exists at {final_dir}; choose a new directory"
        )

    rows: list[dict[str, Any]] = []
    for case in cases:
        for repetition, seed in enumerate(config.repetition_seeds):
            if cancellation_check is not None:
                cancellation_check()
            effective = modify_scenario_parameter(case.scenario, "seed", seed)
            result = run_scenario(
                effective,
                cancellation_check=cancellation_check,
            )
            rows.append(
                extract_run_row(
                    experiment_id=experiment_id,
                    case_label=case.label,
                    repetition=repetition,
                    requested_scenario=case.scenario,
                    result=result,
                    parameter_name=case.parameter_name,
                    parameter_value=case.parameter_value,
                    diagnostic_view=config.diagnostic_view,
                )
            )
    if cancellation_check is not None:
        cancellation_check()
    aggregate = aggregate_run_rows(rows, confidence_level=config.confidence_level)

    final_dir.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{final_dir.name}-", dir=final_dir.parent))
    raw_name = config.artifact_name_format.format(
        experiment_id=experiment_id,
        suffix="",
    )
    aggregate_name = config.artifact_name_format.format(
        experiment_id=experiment_id,
        suffix="_aggregate",
    )
    try:
        source = generator_path or Path(__file__)
        raw_paths = write_artifact(
            stage,
            name=raw_name,
            rows=rows,
            scenarios=[row["scenario"] for row in rows],
            generator_path=source,
            repo_root=Path(__file__).resolve().parents[2],
        )
        aggregate_paths = write_artifact(
            stage,
            name=aggregate_name,
            rows=aggregate,
            scenarios=[case.scenario for case in cases],
            generator_path=source,
            repo_root=Path(__file__).resolve().parents[2],
        )
        _atomic_text(
            stage / "configuration.json",
            json.dumps(
                _used_configuration(
                    config,
                    experiment_id=experiment_id,
                    cases=cases,
                ),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n",
        )
        _atomic_text(
            stage / "summary.md",
            _summary_markdown(
                experiment_id,
                rows,
                aggregate,
                config.confidence_level,
            ),
        )
        save_experiment_figure(
            rows,
            svg_path=stage / "figure.svg",
            png_path=stage / "figure.png",
        )
        if cancellation_check is not None:
            cancellation_check()
        stage.rename(final_dir)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise

    return ArtifactBundle(
        output_dir=final_dir,
        manifest=final_dir / raw_paths.manifest.name,
        raw_csv=final_dir / raw_paths.csv.name,
        aggregate_manifest=final_dir / aggregate_paths.manifest.name,
        aggregate_csv=final_dir / aggregate_paths.csv.name,
        configuration=final_dir / "configuration.json",
        svg=final_dir / "figure.svg",
        png=final_dir / "figure.png",
        summary=final_dir / "summary.md",
    )


def run_sweep(
    experiment_id: str,
    base_scenario: Scenario,
    *,
    parameter: str,
    values: Sequence[Any],
    config: TFGExperimentConfig = DEFAULT_CONFIG,
    output_dir: Path | None = None,
    cancellation_check: CancellationCheck | None = None,
    generator_path: Path | None = None,
) -> ArtifactBundle:
    """Execute a paired one-parameter sweep with the central seed set."""

    return run_experiment(
        experiment_id,
        sweep_cases(base_scenario, parameter=parameter, values=values),
        config=config,
        output_dir=output_dir,
        cancellation_check=cancellation_check,
        generator_path=generator_path,
    )


__all__ = [
    "ArtifactBundle",
    "ExperimentCase",
    "run_experiment",
    "run_sweep",
    "sweep_cases",
]
