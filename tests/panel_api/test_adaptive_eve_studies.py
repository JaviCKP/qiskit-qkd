from __future__ import annotations

import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from panel.api.app import create_app
from panel.api.jobs import JobManager
from panel.api.runtime import _study_policy_summaries
from qiskit_qkd import PostProcessingConfig, Scenario, SourceConfig

TERMINAL_JOB_STATUSES = {
    "cancelled",
    "timed_out",
    "done",
    "error",
    "interrupted",
    "expired",
}


def test_policy_summaries_use_common_valid_episode_support() -> None:
    rows = [
        _summary_row("adaptive_frozen", 0, information=0.8),
        _summary_row("adaptive_frozen", 1, information=0.4),
        _summary_row("fixed:no_attack", 0, information=None),
        _summary_row("fixed:no_attack", 1, information=0.2),
    ]

    summaries = _study_policy_summaries(
        rows,
        policy_ids=("adaptive_frozen", "fixed:no_attack"),
    )

    adaptive = summaries[0]["eve_information_fraction"]
    baseline = summaries[1]["eve_information_fraction"]
    assert adaptive == {
        "n_total": 2,
        "n_valid": 1,
        "n_missing": 1,
        "mean": 0.4,
        "minimum": 0.4,
        "maximum": 0.4,
    }
    assert baseline["n_valid"] == 1
    assert baseline["mean"] == 0.2


def _summary_row(
    policy_id: str,
    episode_index: int,
    *,
    information: float | None,
) -> dict[str, Any]:
    return {
        "policy_id": policy_id,
        "episode_index": episode_index,
        "mean_reward_per_block": 0.0,
        "eve_information_fraction": information,
        "public_abort_fraction": 0.0,
        "action_counts": {},
    }


def _blocking_worker(delay_s: float) -> dict[str, str]:
    """Process-pool fixture that deliberately ignores cooperative control."""

    time.sleep(delay_s)
    return {"value": "late"}


def _fast_worker() -> dict[str, str]:
    return {"value": "ready"}


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(store_dir=tmp_path, use_processes=False)) as value:
        yield value


def _scenario(*, emits: bool = True, public_sample: float = 0.5) -> Scenario:
    return Scenario(
        pulses=8,
        clock_rate_hz=1_000_000.0,
        seed=83,
        source=SourceConfig(
            kind="weak_coherent",
            emission_probability=1.0 if emits else 0.0,
            # Weak-coherent emission is Poissonian, so a zero mean is the
            # deterministic no-sifted-key boundary (rather than the
            # Bernoulli-only ``emission_probability`` field).
            mean_photon_number=0.8 if emits else 0.0,
        ),
        post_processing=PostProcessingConfig(
            qber_abort_threshold=0.11,
            qber_sample_fraction=public_sample,
        ),
        event_sample_size=0,
    )


def _study_payload(
    *,
    scenario: Scenario | None = None,
    fixed_actions: list[str] | str | None = None,
) -> dict[str, Any]:
    effective_fixed_actions = (
        ["no_attack", "intercept_probe"]
        if fixed_actions is None
        else fixed_actions
    )
    return {
        "scenario": (scenario or _scenario()).to_dict(),
        "label": "estudio pequeno",
        "experiment_seed": 20260829,
        "training": {
            "episodes": 2,
            "blocks_per_episode": 2,
            "initial_exploration_rate": 0.5,
        },
        "evaluation": {
            "episodes": 2,
            "blocks_per_episode": 2,
            "baselines": {
                "fixed_actions": effective_fixed_actions,
                "include_random_uniform": True,
                "include_public_heuristic": True,
            },
        },
    }


def _minimal_study_payload() -> dict[str, Any]:
    payload = _study_payload(fixed_actions=["no_attack"])
    payload["training"].update({"episodes": 1, "blocks_per_episode": 1})
    payload["evaluation"] = {
        "episodes": 1,
        "blocks_per_episode": 1,
        "baselines": {
            "fixed_actions": ["no_attack"],
            "include_random_uniform": False,
            "include_public_heuristic": False,
        },
    }
    return payload


def _await_terminal(
    client: TestClient,
    job_id: str,
    *,
    timeout_s: float = 5.0,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        response = client.get(f"/api/adaptive-eve/studies/{job_id}")
        assert response.status_code == 200
        payload = response.json()
        if payload["status"] in TERMINAL_JOB_STATUSES:
            return payload
        time.sleep(0.01)
    pytest.fail(f"adaptive EVE study {job_id!r} did not become terminal")


def _await_manager_status(
    manager: JobManager,
    job_id: str,
    expected: set[str],
    *,
    timeout_s: float = 10.0,
) -> str:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        record = manager.get(job_id)
        assert record is not None
        if record.status in expected:
            return record.status
        time.sleep(0.02)
    pytest.fail(f"job {job_id!r} did not reach one of {sorted(expected)!r}")


def test_study_estimate_counts_training_evaluation_and_effective_policies(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/adaptive-eve/studies/estimate",
        json=_study_payload(),
    )

    assert response.status_code == 200
    estimate = response.json()
    assert estimate["training_evaluations"] == 4
    assert estimate["evaluation_evaluations"] == 20
    assert estimate["evaluations"] == 24
    assert estimate["total_pulse_events"] == 24 * 8
    assert estimate["policy_count"] == 5
    assert estimate["policy_ids"] == [
        "adaptive_frozen",
        "fixed:no_attack",
        "fixed:intercept_probe",
        "random_uniform",
        "public_heuristic",
    ]
    assert estimate["warnings"] == [
        "El estudio entrena una política y evalúa todas las alternativas "
        "con las mismas semillas de entorno.",
    ]
    assert estimate["progress_plan"] == {
        "unit": "bb84_block",
        "total": 24,
        "phases": [
            {"id": "training", "start": 0, "total": 4},
            {
                "id": "evaluation",
                "start": 4,
                "total": 20,
                "policy_ids": estimate["policy_ids"],
            },
        ],
    }


def test_combined_study_is_pollable_and_returns_compact_episode_results(
    client: TestClient,
) -> None:
    created = client.post(
        "/api/adaptive-eve/studies",
        json=_study_payload(),
    )

    assert created.status_code == 200
    job_id = created.json()["job_id"]
    status = _await_terminal(client, job_id)
    assert status["status"] == "done"
    assert status["kind"] == "adaptive_eve_study"
    assert status["progress"] == {"done": 24, "total": 24}
    assert "result" not in status

    response = client.get(f"/api/adaptive-eve/studies/{job_id}/result")
    assert response.status_code == 200
    result = response.json()
    assert result["schema_version"] == 1
    assert result["kind"] == "adaptive_eve_study"
    assert result["analysis_scope"] == "simulator_diagnostic"
    assert result["policy"]["artifact_type"] == "adaptive_eve_policy"
    assert len(result["training"]["episode_metrics"]) == 2
    assert len(result["evaluation"]["episode_metrics"]) == 10
    assert len(result["evaluation"]["policy_summaries"]) == 5


def test_terminal_study_result_survives_api_restart(tmp_path: Path) -> None:
    app = create_app(store_dir=tmp_path, use_processes=False)
    with TestClient(app) as first_client:
        created = first_client.post(
            "/api/adaptive-eve/studies",
            json=_minimal_study_payload(),
        )
        assert created.status_code == 200
        job_id = created.json()["job_id"]
        expected = first_client.get(
            f"/api/adaptive-eve/studies/{job_id}/result",
        ).json()
        status = first_client.get(
            f"/api/adaptive-eve/studies/{job_id}",
        ).json()
        assert status["artifact"]["size_bytes"] > 0

    restarted_app = create_app(store_dir=tmp_path, use_processes=False)
    with TestClient(restarted_app) as restarted_client:
        status = restarted_client.get(
            f"/api/adaptive-eve/studies/{job_id}",
        )
        assert status.status_code == 200
        assert status.json()["status"] == "done"
        restored = restarted_client.get(
            f"/api/adaptive-eve/studies/{job_id}/result",
        )
        assert restored.status_code == 200
        assert restored.json() == expected


def test_policy_artifact_can_warm_start_a_followup_study(
    client: TestClient,
) -> None:
    payload = _minimal_study_payload()
    first = client.post("/api/adaptive-eve/studies", json=payload)
    assert first.status_code == 200
    first_result = client.get(
        f"/api/adaptive-eve/studies/{first.json()['job_id']}/result",
    ).json()

    followup_payload = _minimal_study_payload()
    followup_payload["warm_start_policy"] = first_result["policy"]
    second = client.post(
        "/api/adaptive-eve/studies",
        json=followup_payload,
    )

    assert second.status_code == 200
    second_result = client.get(
        f"/api/adaptive-eve/studies/{second.json()['job_id']}/result",
    ).json()
    assert (
        second_result["policy"]["parent_policy_digest"]
        == first_result["policy"]["policy_digest"]
    )
    assert (
        second_result["policy"]["completed_steps"]
        == first_result["policy"]["completed_steps"] + 1
    )


def test_delete_study_reports_terminal_job_without_false_cancellation(
    client: TestClient,
) -> None:
    created = client.post(
        "/api/adaptive-eve/studies",
        json=_minimal_study_payload(),
    )
    assert created.status_code == 200

    response = client.delete(
        f"/api/adaptive-eve/studies/{created.json()['job_id']}",
    )

    assert response.status_code == 200
    assert response.json() == {
        "cancelled": False,
        "cancellation_requested": False,
        "status": "done",
    }


def test_study_uses_recoverable_heavy_pool_without_blocking_runs() -> None:
    manager = JobManager(
        use_processes=True,
        max_workers=2,
        timeout_s=30.0,
        cancellation_grace_s=0.15,
    )
    try:
        study = manager.submit(
            "adaptive_eve_study",
            _blocking_worker,
            30.0,
        )
        _await_manager_status(manager, study.job_id, {"running"})

        run = manager.submit("run", _fast_worker)
        assert _await_manager_status(manager, run.job_id, {"done"}) == "done"
        running_study = manager.get(study.job_id)
        assert running_study is not None
        assert running_study.status == "running"

        assert manager.cancel(study.job_id) is False
        assert (
            _await_manager_status(manager, study.job_id, {"cancelled"})
            == "cancelled"
        )

        # Forced cancellation recreated only the heavy partition; the same
        # pool remains usable by a later sweep.
        sweep = manager.submit("sweep", _fast_worker)
        assert _await_manager_status(manager, sweep.job_id, {"done"}) == "done"
    finally:
        manager.shutdown()


def test_evaluation_freezes_policy_and_pairs_environment_seeds(
    client: TestClient,
) -> None:
    created = client.post(
        "/api/adaptive-eve/studies",
        json=_study_payload(),
    )
    assert created.status_code == 200
    job_id = created.json()["job_id"]
    assert _await_terminal(client, job_id)["status"] == "done"

    result = client.get(
        f"/api/adaptive-eve/studies/{job_id}/result",
    ).json()
    evaluation = result["evaluation"]
    policy_digest = result["policy"]["policy_digest"]
    assert evaluation["learning_applied"] is False
    assert evaluation["policy_digest_before"] == policy_digest
    assert evaluation["policy_digest_after"] == policy_digest

    rows = evaluation["episode_metrics"]
    for episode_index in range(2):
        episode_rows = [
            row for row in rows if row["episode_index"] == episode_index
        ]
        assert len(episode_rows) == 5
        assert len({tuple(row["block_seeds"]) for row in episode_rows}) == 1


def test_evaluation_reports_fixed_random_and_public_heuristic_baselines(
    client: TestClient,
) -> None:
    created = client.post(
        "/api/adaptive-eve/studies",
        json=_study_payload(),
    )
    assert created.status_code == 200
    job_id = created.json()["job_id"]
    assert _await_terminal(client, job_id)["status"] == "done"

    result = client.get(
        f"/api/adaptive-eve/studies/{job_id}/result",
    ).json()
    assert {
        item["policy_id"]
        for item in result["evaluation"]["policy_summaries"]
    } == {
        "adaptive_frozen",
        "fixed:no_attack",
        "fixed:intercept_probe",
        "random_uniform",
        "public_heuristic",
    }


def test_zero_sifted_and_undecidable_blocks_are_null_not_non_finite(
    client: TestClient,
) -> None:
    created = client.post(
        "/api/adaptive-eve/studies",
        json=_study_payload(scenario=_scenario(emits=False)),
    )
    assert created.status_code == 200
    job_id = created.json()["job_id"]
    assert _await_terminal(client, job_id)["status"] == "done"

    result = client.get(
        f"/api/adaptive-eve/studies/{job_id}/result",
    ).json()
    rows = result["evaluation"]["episode_metrics"]
    assert rows
    assert all(row["sifted_total"] == 0 for row in rows)
    assert all(row["eve_information_fraction"] is None for row in rows)
    assert all(row["public_abort_fraction"] is None for row in rows)
    # allow_nan=False is an assertion over the complete wire response, not
    # only over the metrics explicitly rendered by the current panel.
    json.dumps(result, allow_nan=False)


@pytest.mark.parametrize(
    ("payload", "loc_fragment"),
    [
        (
            _study_payload(scenario=_scenario(public_sample=0.0)),
            "qber_sample_fraction",
        ),
        (
            _study_payload(
                scenario=Scenario(
                    pulses=8,
                    clock_rate_hz=1_000_000.0,
                    seed=83,
                    post_processing=PostProcessingConfig(
                        qber_abort_threshold=0.11,
                        qber_sample_fraction=0.5,
                    ),
                ),
                fixed_actions=["pns_probe"],
            ),
            "fixed_actions",
        ),
        (
            _study_payload(fixed_actions=[]),
            "fixed_actions",
        ),
    ],
)
def test_invalid_study_is_rejected_synchronously_before_submission(
    client: TestClient,
    payload: dict[str, Any],
    loc_fragment: str,
) -> None:
    response = client.post("/api/adaptive-eve/studies", json=payload)

    assert response.status_code == 422
    assert "job_id" not in response.json()
    assert any(
        loc_fragment in issue["loc"] for issue in response.json()["errors"]
    )
    assert client.app.state.job_manager.list(kind="adaptive_eve_study") == []


def test_study_cost_limit_is_rejected_before_submission(
    client: TestClient,
) -> None:
    payload = _study_payload()
    payload["training"]["episodes"] = 513

    response = client.post("/api/adaptive-eve/studies", json=payload)

    assert response.status_code == 422
    assert any(
        issue.get("code") == "ADAPTIVE_EVE_STUDY_EPISODE_LIMIT_EXCEEDED"
        for issue in response.json()["errors"]
    )
    assert client.app.state.job_manager.list(kind="adaptive_eve_study") == []


def test_study_config_rejects_unknown_fields(client: TestClient) -> None:
    payload = _study_payload()
    payload["training"]["episdoes"] = 2

    response = client.post("/api/adaptive-eve/studies", json=payload)

    assert response.status_code == 422
    assert any(
        issue["loc"] == "training.episdoes"
        for issue in response.json()["errors"]
    )
    assert client.app.state.job_manager.list(kind="adaptive_eve_study") == []
