from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from panel.api.app import create_app
from qiskit_qkd import (
    DynamicConfig,
    ParameterSchedule,
    PostProcessingConfig,
    Scenario,
    SourceConfig,
)
from qiskit_qkd.temporal import LinearRampProfile


def _client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(store_dir=tmp_path, use_processes=False))


def _scenario(*, public_sample: float = 0.5) -> Scenario:
    return Scenario(
        pulses=24,
        clock_rate_hz=1_000_000.0,
        seed=83,
        source=SourceConfig(kind="weak_coherent", mean_photon_number=0.8),
        post_processing=PostProcessingConfig(
            qber_abort_threshold=0.11,
            qber_sample_fraction=public_sample,
        ),
        event_sample_size=0,
    )


def test_adaptive_run_estimate_counts_every_learning_block(tmp_path: Path) -> None:
    response = _client(tmp_path).post(
        "/api/runs/estimate",
        json={
            "scenario": _scenario().to_dict(),
            "adaptive_eve": {"blocks": 4, "policy_seed": 17},
        },
    )

    assert response.status_code == 200
    assert response.json()["evaluations"] == 4
    assert response.json()["pulses_per_evaluation"] == 24
    assert response.json()["total_pulse_events"] == 96


def test_adaptive_run_exposes_strategy_trace_only_after_diagnostics_opt_in(
    tmp_path: Path,
) -> None:
    client = _client(tmp_path)
    created = client.post(
        "/api/runs",
        json={
            "scenario": _scenario().to_dict(),
            "label": "EVE aprende",
            "adaptive_eve": {
                "blocks": 4,
                "policy_seed": 19,
                "initial_exploration_rate": 1.0,
            },
        },
    )

    assert created.status_code == 200
    job_id = created.json()["job_id"]
    status = client.get(f"/api/runs/{job_id}")
    assert status.status_code == 200
    assert status.json()["status"] == "done"
    assert status.json()["progress"] == {"done": 4, "total": 4}
    assert status.json()["result_summary"] == {
        "algorithm": "tabular_q_learning",
        "block_count": 4,
        "mode": "adaptive_eve",
        "public_abort_count": status.json()["result_summary"]["public_abort_count"],
    }

    observed = client.get(f"/api/runs/{job_id}/result")
    assert observed.status_code == 200
    assert observed.json()["mode"] == "adaptive_eve"
    assert len(observed.json()["public_blocks"]) == 4
    assert all("decision" not in block for block in observed.json()["public_blocks"])

    opted_in = client.get(
        f"/api/runs/{job_id}/result",
        params={"include_diagnostics": "true"},
    )
    assert opted_in.status_code == 200
    trace = opted_in.json()["diagnostics"]
    assert trace["algorithm"] == "tabular_q_learning"
    assert len(trace["blocks"]) == 4
    assert all(block["decision"]["action"]["name"] for block in trace["blocks"])
    assert all(block["decision"]["reason"] for block in trace["blocks"])
    assert all("q_value_after" in block for block in trace["blocks"])


def test_adaptive_run_rejects_non_public_qber_feedback(tmp_path: Path) -> None:
    response = _client(tmp_path).post(
        "/api/runs",
        json={
            "scenario": _scenario(public_sample=0.0).to_dict(),
            "adaptive_eve": {"blocks": 3},
        },
    )

    assert response.status_code == 422
    assert response.json()["errors"] == [
        {
            "loc": "scenario.post_processing.qber_sample_fraction",
            "msg": "must be greater than 0 for adaptive EVE public feedback",
        },
    ]


def test_adaptive_run_rejects_an_excessive_block_count(tmp_path: Path) -> None:
    response = _client(tmp_path).post(
        "/api/runs",
        json={
            "scenario": _scenario().to_dict(),
            "adaptive_eve": {"blocks": 129},
        },
    )

    assert response.status_code == 422
    assert response.json()["errors"][0]["loc"] == "adaptive_eve.blocks"


def test_adaptive_run_rejects_unresolved_dynamic_schedules(tmp_path: Path) -> None:
    scenario = _scenario()
    scenario = Scenario.from_dict(
        {
            **scenario.to_dict(),
            "dynamic": DynamicConfig(
                parameter_schedules=(
                    ParameterSchedule(
                        target="channel.distance_km",
                        profile=LinearRampProfile(
                            start_s=0.0,
                            end_s=1.0,
                            start_value=0.0,
                            end_value=1.0,
                        ),
                    ),
                ),
            ).to_dict(),
        },
    )

    response = _client(tmp_path).post(
        "/api/runs",
        json={
            "scenario": scenario.to_dict(),
            "adaptive_eve": {"blocks": 3},
        },
    )

    assert response.status_code == 422
    assert response.json()["errors"][0]["loc"] == (
        "scenario.dynamic.parameter_schedules"
    )


def test_adaptive_run_keeps_bare_scenario_compatibility(tmp_path: Path) -> None:
    response = _client(tmp_path).post(
        "/api/runs/estimate",
        json={
            **_scenario().to_dict(),
            "label": "legacy bare scenario",
            "adaptive_eve": {"blocks": 2},
        },
    )

    assert response.status_code == 200
    assert response.json()["evaluations"] == 2
