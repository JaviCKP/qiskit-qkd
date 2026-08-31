"""Fast BB84 + E91 smoke experiment for the TFG harness."""

from __future__ import annotations

import argparse
from pathlib import Path

from .common import modify_scenario_parameter
from .configuration import DEFAULT_OUTPUT_ROOT, TFGExperimentConfig
from .runner import ExperimentCase, run_experiment


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-root",
        type=Path,
        default=DEFAULT_OUTPUT_ROOT,
        help="Root directory for a new timestamped output bundle.",
    )
    args = parser.parse_args(argv)
    config = TFGExperimentConfig(
        seeds=(17,),
        repetitions=1,
        sample_sizes=(32,),
        output_root=args.output_root,
    )
    cases = [
        ExperimentCase(
            "bb84_ideal",
            modify_scenario_parameter(config.bb84, "pulses", 32),
        ),
        ExperimentCase(
            "e91_ideal",
            modify_scenario_parameter(config.e91, "pulses", 48),
        ),
    ]
    bundle = run_experiment(
        "exp00_smoke",
        cases,
        config=config,
        generator_path=Path(__file__),
    )
    print(f"Smoke completado: {bundle.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
