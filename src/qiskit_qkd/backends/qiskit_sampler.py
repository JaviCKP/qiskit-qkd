"""Minimal Qiskit primitive backend for BB84 measurements."""

from __future__ import annotations

import random
import threading
import weakref
from collections import Counter, OrderedDict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from importlib import metadata
from numbers import Complex, Integral, Real
from typing import Any

import qiskit
from qiskit import QuantumCircuit
from qiskit.primitives import StatevectorSampler
from qiskit.quantum_info import Statevector

from qiskit_qkd._json import JSONObject
from qiskit_qkd._validation import (
    require_finite_number,
    require_non_negative_int,
    require_positive_int,
    require_probability,
)
from qiskit_qkd.channel_core import PreparedState
from qiskit_qkd.provenance import backend_provenance
from qiskit_qkd.qiskit_integration import CircuitFactory, TranspilationOptions
from qiskit_qkd.qiskit_integration.transpilation import (
    disabled_transpilation_summary,
)

_MAX_AER_CACHE_ENTRIES = 16
_AER_CACHE_LOCK = threading.Lock()
_AER_SCENARIO_ADAPTER_CACHE: OrderedDict[
    tuple[str, float, float, float, float, float],
    tuple[Any, JSONObject],
] = OrderedDict()
_AER_RUNTIME_CACHE: OrderedDict[
    int,
    tuple[weakref.ReferenceType[Any], Any, Any],
] = OrderedDict()


def _scenario_aer_cache_key(
    scenario: Any,
) -> tuple[str, float, float, float, float, float]:
    """Return the hashable key identifying the Aer noise model for ``scenario``."""

    protocol_name = getattr(
        getattr(scenario, "protocol", None),
        "name",
        "",
    ).lower()
    protocol_kind = "e91" if protocol_name == "e91" else "bb84"
    return (protocol_kind, *_scenario_aer_signature(scenario))


def _cached_aer_noise_for_scenario(scenario: Any) -> tuple[Any, JSONObject]:
    """Build or reuse the immutable Aer NoiseModel and summary for ``scenario``."""

    key = _scenario_aer_cache_key(scenario)
    with _AER_CACHE_LOCK:
        cached = _AER_SCENARIO_ADAPTER_CACHE.get(key)
        if cached is not None:
            _AER_SCENARIO_ADAPTER_CACHE.move_to_end(key)
            noise_model, summary = cached
            return noise_model, dict(summary)

    from qiskit_qkd.qiskit_integration.noise import AerNoiseModelAdapter

    adapter = AerNoiseModelAdapter.from_scenario(scenario)
    noise_model = adapter.noise_model
    summary = adapter.summary()
    with _AER_CACHE_LOCK:
        _AER_SCENARIO_ADAPTER_CACHE[key] = (noise_model, summary)
        _AER_SCENARIO_ADAPTER_CACHE.move_to_end(key)
        while len(_AER_SCENARIO_ADAPTER_CACHE) > _MAX_AER_CACHE_ENTRIES:
            _AER_SCENARIO_ADAPTER_CACHE.popitem(last=False)
    return noise_model, dict(summary)


def _cached_aer_simulator_and_sampler(noise_model: Any) -> tuple[Any, Any]:
    """Build or reuse one AerSimulator + SamplerV2 pair per NoiseModel instance."""

    try:
        from qiskit_aer import AerSimulator  # type: ignore[import-not-found]
        from qiskit_aer.primitives import (  # type: ignore[import-not-found]
            SamplerV2,
        )
    except ImportError as exc:  # pragma: no cover - depends on optional extra
        raise ImportError(
            "Qiskit Aer is required when noise_model is provided.",
        ) from exc

    try:
        noise_ref = weakref.ref(noise_model)
    except TypeError:
        simulator = AerSimulator(
            noise_model=noise_model,
            max_parallel_threads=1,
        )
        return simulator, SamplerV2.from_backend(simulator)

    cache_key = id(noise_model)
    with _AER_CACHE_LOCK:
        cached = _AER_RUNTIME_CACHE.get(cache_key)
        if cached is not None:
            cached_ref, simulator, sampler = cached
            if cached_ref() is noise_model:
                _AER_RUNTIME_CACHE.move_to_end(cache_key)
                return simulator, sampler
            del _AER_RUNTIME_CACHE[cache_key]

    simulator = AerSimulator(
        noise_model=noise_model,
        max_parallel_threads=1,
    )
    sampler = SamplerV2.from_backend(simulator)
    with _AER_CACHE_LOCK:
        _AER_RUNTIME_CACHE[cache_key] = (noise_ref, simulator, sampler)
        _AER_RUNTIME_CACHE.move_to_end(cache_key)
        while len(_AER_RUNTIME_CACHE) > _MAX_AER_CACHE_ENTRIES:
            _AER_RUNTIME_CACHE.popitem(last=False)
    return simulator, sampler


def clear_aer_runtime_caches() -> None:
    """Clear cached Aer NoiseModel, AerSimulator, and SamplerV2 instances."""

    with _AER_CACHE_LOCK:
        _AER_SCENARIO_ADAPTER_CACHE.clear()
        _AER_RUNTIME_CACHE.clear()


def _qiskit_aer_version() -> str | None:
    try:
        return metadata.version("qiskit-aer")
    except metadata.PackageNotFoundError:
        return None


def scenario_requires_aer_noise(scenario: Any) -> bool:
    """Return whether a scenario has Aer-level quantum/readout noise enabled."""

    alice_readout, bob_readout = _scenario_detector_readout_probabilities(scenario)
    return (
        scenario.channel.depolarizing_probability > 0.0
        or scenario.channel.phase_damping_probability > 0.0
        or alice_readout > 0.0
        or bob_readout > 0.0
    )


def _scenario_detector_readout_probabilities(scenario: Any) -> tuple[float, float]:
    """Return effective Alice/Bob readout probabilities for ``scenario``."""

    global_probability = float(scenario.detector.readout_error_probability)
    alice_probability = global_probability
    bob_probability = global_probability
    protocol_name = getattr(
        getattr(scenario, "protocol", None),
        "name",
        "",
    ).lower()
    e91 = getattr(scenario, "e91", None)
    if protocol_name == "e91" and e91 is not None:
        alice_probability = float(
            e91.detector_for_alice(scenario.detector).readout_error_probability,
        )
        bob_probability = float(
            e91.detector_for_bob(scenario.detector).readout_error_probability,
        )
    return alice_probability, bob_probability


def _scenario_aer_signature(scenario: Any) -> tuple[float, float, float, float, float]:
    """Return the scenario fields that must be represented by Aer."""

    alice_readout, bob_readout = _scenario_detector_readout_probabilities(scenario)
    protocol_name = getattr(
        getattr(scenario, "protocol", None),
        "name",
        "",
    ).lower()
    return (
        float(scenario.channel.depolarizing_probability),
        float(scenario.channel.phase_damping_probability),
        (
            float(scenario.detector.readout_error_probability)
            if protocol_name != "e91"
            else 0.0
        ),
        alice_readout,
        bob_readout,
    )


def _validate_backend_compatibility(scenario: Any, backend: Any) -> None:
    """Reject a backend whose noise boundary cannot execute ``scenario``."""

    requires_aer = scenario_requires_aer_noise(scenario)
    has_noise_model = getattr(backend, "noise_model", None) is not None
    if requires_aer and not has_noise_model:
        raise ValueError(
            "scenario requires Qiskit Aer noise for channel/detector fields; "
            "the supplied backend has no noise_model. Pass no backend to let "
            "backend_from_scenario build one, or provide an Aer-compatible "
            "backend with noise_model."
        )
    if requires_aer and getattr(backend, "_sampler_provided", False):
        sampler = getattr(backend, "sampler", None)
        sampler_module = type(sampler).__module__
        if not sampler_module.startswith("qiskit_aer"):
            raise ValueError(
                "scenario requires Aer noise, but the supplied backend uses "
                f"non-Aer sampler {type(sampler).__name__}; provide an Aer "
                "SamplerV2 or let backend_from_scenario construct it"
            )
    if not requires_aer and has_noise_model:
        raise ValueError(
            "scenario has no Aer quantum/readout noise, but the supplied "
            "backend has a noise_model. Use an ideal backend or pass no backend "
            "so the scenario factory can select the correct execution path."
        )

    configured_signature = getattr(
        backend,
        "_configured_scenario_aer_signature",
        None,
    )
    if configured_signature is not None:
        requested_signature = _scenario_aer_signature(scenario)
        if configured_signature != requested_signature:
            raise ValueError(
                "supplied Qiskit backend was already configured for a different "
                "scenario Aer-noise signature; create a fresh backend from the "
                "new Scenario instead of reusing it"
            )


def backend_from_scenario(
    scenario: Any,
    backend: QiskitSamplerBackend | Any | None = None,
) -> QiskitSamplerBackend | Any:
    """Resolve one backend path for a scenario.

    With no explicit backend, this constructs the ideal or Aer-backed sampler
    implied by the scenario.  An explicit backend remains supported for custom
    samplers/shots/transpilation, but must have the same Aer/no-Aer boundary and
    cannot be reused after being configured for different scenario noise.
    """

    if backend is None:
        if not scenario_requires_aer_noise(scenario):
            backend = QiskitSamplerBackend(seed=scenario.seed)
        else:
            noise_model, noise_summary = _cached_aer_noise_for_scenario(scenario)
            backend = QiskitSamplerBackend(
                seed=scenario.seed,
                seed_simulator=scenario.seed,
                noise_model=noise_model,
                noise_summary=noise_summary,
            )

    _validate_backend_compatibility(scenario, backend)
    if hasattr(backend, "configure_from_scenario"):
        backend.configure_from_scenario(scenario)
    return backend


class QiskitSamplerBackend:
    """Execute BB84 circuits through a Qiskit Sampler V2 primitive."""

    def __init__(
        self,
        sampler: Any | None = None,
        *,
        seed: int | None = None,
        seed_simulator: int | None = None,
        shots_per_circuit: int = 1,
        max_circuits_per_job: int = 256,
        max_recorded_results: int = 16,
        max_statevector_cache_entries: int = 128,
        noise_model: Any | None = None,
        noise_summary: Mapping[str, Any] | None = None,
        transpilation: TranspilationOptions | None = None,
        preparation_error_probability: float = 0.0,
        channel_rotation_y_rad: float = 0.0,
        channel_rotation_z_rad: float = 0.0,
    ) -> None:
        self.seed = None if seed is None else require_non_negative_int("seed", seed)
        self.initial_seed = self.seed
        self.effective_scenario_seed = self.seed
        self.seed_simulator = (
            None
            if seed_simulator is None
            else require_non_negative_int("seed_simulator", seed_simulator)
        )
        self.shots_per_circuit = require_positive_int(
            "shots_per_circuit",
            shots_per_circuit,
        )
        self.max_circuits_per_job = require_positive_int(
            "max_circuits_per_job",
            max_circuits_per_job,
        )
        self.max_recorded_results = require_non_negative_int(
            "max_recorded_results",
            max_recorded_results,
        )
        self.max_statevector_cache_entries = require_non_negative_int(
            "max_statevector_cache_entries",
            max_statevector_cache_entries,
        )
        self.noise_model = noise_model
        self.noise_summary = (
            dict(noise_summary) if noise_summary is not None else None
        )
        self.transpilation = transpilation
        self.preparation_error_probability = require_probability(
            "preparation_error_probability",
            preparation_error_probability,
        )
        self.channel_rotation_y_rad = require_finite_number(
            "channel_rotation_y_rad",
            channel_rotation_y_rad,
        )
        self.channel_rotation_z_rad = require_finite_number(
            "channel_rotation_z_rad",
            channel_rotation_z_rad,
        )
        self._preparation_rng = random.Random(
            None if self.seed is None else self.seed + 0x51A7E,
        )
        self._measurement_rng = random.Random(
            None if self.seed is None else self.seed + 0xE91,
        )
        sampler_seed = (
            self.seed_simulator if self.seed_simulator is not None else self.seed
        )
        self._sampler_job_rng = random.Random(
            None if sampler_seed is None else sampler_seed + 0xA3E,
        )
        self._transpilation_backend: Any | None = None
        self._sampler_provided = sampler is not None
        self._configured_scenario_aer_signature: (
            tuple[float, float, float, float, float] | None
        ) = None
        self.primitive_seed = (
            None
            if self._sampler_provided
            else self.seed_simulator if self.seed_simulator is not None else self.seed
        )
        self.sampler = sampler or self._default_sampler()
        self._statevector_cache: OrderedDict[tuple[Any, ...], dict[str, float]] = (
            OrderedDict()
        )
        self._bb84_template_cache: dict[tuple[Any, ...], QuantumCircuit] = {}
        self._e91_template_cache: dict[tuple[Any, ...], QuantumCircuit] = {}
        self._bb84_prepared_cache: dict[tuple[Any, ...], QuantumCircuit] = {}
        self._e91_prepared_cache: dict[tuple[Any, ...], QuantumCircuit] = {}
        self._prepared_cache_transpilation: TranspilationOptions | None = None
        self.reset_execution_summary()

    def reset_execution_summary(self) -> None:
        """Clear per-run execution artifacts and counters."""

        self.last_circuits: list[QuantumCircuit] = []
        self.last_counts: list[dict[str, int]] = []
        self.circuit_count = 0
        self.counts_by_outcome: dict[str, int] = {}
        self.e91_distribution_shots_per_circuit: int | None = None
        self.e91_noiseless_statevector_used = False
        self.bb84_noiseless_statevector_used = False
        self.e91_omitted_circuit_count = 0
        self.constructed_circuit_count = 0
        self.statevector_cache_hits = 0
        self.statevector_cache_misses = 0
        self.statevector_cache_evictions = 0
        self._statevector_cache.clear()
        self._bb84_template_cache.clear()
        self._e91_template_cache.clear()
        self._bb84_prepared_cache.clear()
        self._e91_prepared_cache.clear()
        self._prepared_cache_transpilation = None
        self._effective_transpilation: TranspilationOptions | None = None

    def measure_bb84(
        self,
        bit: int,
        alice_basis: str,
        bob_basis: str,
        *,
        cancellation_check: Callable[[], None] | None = None,
    ) -> int:
        """Measure one BB84 pulse and return Bob's classical bit."""

        return self.measure_bb84_batch(
            [(bit, alice_basis, bob_basis)],
            cancellation_check=cancellation_check,
        )[0]

    def measure_bb84_batch(
        self,
        rounds: Sequence[tuple[int, str, str] | tuple[PreparedState, str]],
        *,
        cancellation_check: Callable[[], None] | None = None,
    ) -> tuple[int, ...]:
        """Measure BB84 pulses in primitive jobs and return Bob's bits in order."""

        measured_bits: list[int] = []
        normalized_rounds: list[tuple[int, str, str, PreparedState | None]] = []
        for round_ in rounds:
            if len(round_) == 2 and isinstance(round_[0], PreparedState):
                state, bob_basis = round_
                normalized_rounds.append(
                    (
                        (
                            state.prepared_bit
                            if state.preparation_error_applied
                            else state.alice_bit
                        ),
                        state.alice_basis,
                        bob_basis,
                        state,
                    ),
                )
            elif len(round_) == 3:
                bit, alice_basis, bob_basis = round_
                normalized_rounds.append((bit, alice_basis, bob_basis, None))
            else:
                raise ValueError(
                    "BB84 rounds must be (bit, alice_basis, bob_basis) or "
                    "(PreparedState, bob_basis)",
                )
        for start in range(0, len(rounds), self.max_circuits_per_job):
            if cancellation_check is not None:
                cancellation_check()
            batch = normalized_rounds[start : start + self.max_circuits_per_job]
            if self._can_sample_noiseless_statevector():
                specifications = [
                    (
                        bit,
                        alice_basis,
                        bob_basis,
                        (prepared_state.preparation_error
                         and not prepared_state.preparation_error_applied
                         if prepared_state is not None
                        else self._sample_preparation_error()),
                        prepared_state is not None and prepared_state.preparation_error,
                    )
                    for bit, alice_basis, bob_basis, prepared_state in batch
                ]
                circuits_by_specification: dict[
                    tuple[int, str, str, bool, bool],
                    tuple[QuantumCircuit, dict[str, float]],
                ] = {}
                for specification, _round_data in zip(
                    specifications,
                    batch,
                    strict=True,
                ):
                    cached = circuits_by_specification.get(specification)
                    if cached is None:
                        (
                            bit,
                            alice_basis,
                            bob_basis,
                            preparation_bit_flip,
                            source_preparation_error,
                        ) = specification
                        circuit = CircuitFactory.bb84_prepare_measure(
                            bit,
                            alice_basis,
                            bob_basis,
                            preparation_bit_flip=preparation_bit_flip,
                            channel_rotation_y_rad=self.channel_rotation_y_rad,
                            channel_rotation_z_rad=self.channel_rotation_z_rad,
                        )
                        if source_preparation_error:
                            circuit.metadata = dict(circuit.metadata or {})
                            circuit.metadata["preparation_error"] = True
                        probabilities = self._statevector_probabilities(circuit)
                        circuits_by_specification[specification] = (
                            circuit,
                            probabilities,
                        )
                        self.constructed_circuit_count += 1
                    else:
                        circuit, probabilities = cached
                        self.statevector_cache_hits += 1
                    counts = self._sample_probabilities_counts(
                        probabilities,
                        outcome_is_valid=lambda outcome: outcome in {"0", "1"},
                        expected="single-bit",
                    )
                    self.bb84_noiseless_statevector_used = True
                    self._record_execution(circuit, counts)
                    measured_bits.append(self._bit_from_counts(counts))
                if cancellation_check is not None:
                    cancellation_check()
                continue
            if self._can_run_grouped_aer():
                if not batch:
                    if cancellation_check is not None:
                        cancellation_check()
                    continue
                self._measure_bb84_aer_grouped_batch(batch, measured_bits)
                if cancellation_check is not None:
                    cancellation_check()
                continue
            circuits = [
                CircuitFactory.bb84_prepare_measure(
                    bit,
                    alice_basis,
                    bob_basis,
                    preparation_bit_flip=(
                        prepared_state.preparation_error
                        and not prepared_state.preparation_error_applied
                        if prepared_state is not None
                        else self._sample_preparation_error()
                    ),
                    channel_rotation_y_rad=self.channel_rotation_y_rad,
                    channel_rotation_z_rad=self.channel_rotation_z_rad,
                )
                for bit, alice_basis, bob_basis, prepared_state in batch
            ]
            for circuit, (_bit, _basis, _bob_basis, prepared_state) in zip(
                circuits,
                batch,
                strict=True,
            ):
                if prepared_state is not None and prepared_state.preparation_error:
                    circuit.metadata = dict(circuit.metadata or {})
                    circuit.metadata["preparation_error"] = True
                    circuit.metadata["prepared_bit"] = prepared_state.prepared_bit
            self.constructed_circuit_count += len(circuits)
            if not circuits:
                if cancellation_check is not None:
                    cancellation_check()
                continue
            circuits = self._prepare_circuits(circuits)
            job = self._run_sampler(circuits, shots=self.shots_per_circuit)
            result = job.result()
            for circuit, pub_result in zip(circuits, result, strict=True):
                counts = dict(pub_result.data.c.get_counts())
                self._record_execution(circuit, counts)
                measured_bits.append(self._sample_bit_from_counts(counts))
            if cancellation_check is not None:
                cancellation_check()
        return tuple(measured_bits)

    def measure_bb84_prepared_batch(
        self,
        rounds: Sequence[tuple[PreparedState, str]],
        *,
        cancellation_check: Callable[[], None] | None = None,
    ) -> tuple[int, ...]:
        """Measure states whose source preparation was already sampled.

        Unlike the legacy ``(bit, basis, basis)`` API this path never samples
        ``preparation_error_probability`` inside the backend.
        """

        return self.measure_bb84_batch(
            rounds,
            cancellation_check=cancellation_check,
        )

    def measure_e91_batch(
        self,
        rounds: Sequence[tuple[float, float, str]],
        *,
        cancellation_check: Callable[[], None] | None = None,
    ) -> tuple[tuple[int, int], ...]:
        """Measure E91 Bell pairs and return Alice/Bob bits in order."""

        measured_pairs: list[tuple[int, int]] = []
        for start in range(0, len(rounds), self.max_circuits_per_job):
            if cancellation_check is not None:
                cancellation_check()
            batch = rounds[start : start + self.max_circuits_per_job]
            if self._can_sample_noiseless_statevector():
                specifications = [
                    (
                        alice_angle_rad,
                        bob_angle_rad,
                        bell_state,
                        self._sample_source_pair_error(),
                    )
                    for alice_angle_rad, bob_angle_rad, bell_state in batch
                ]
                circuits_by_specification: dict[
                    tuple[float, float, str, str | None],
                    tuple[QuantumCircuit, dict[str, float]],
                ] = {}
                for specification in specifications:
                    cached = circuits_by_specification.get(specification)
                    if cached is None:
                        (
                            alice_angle_rad,
                            bob_angle_rad,
                            bell_state,
                            source_pair_error,
                        ) = specification
                        circuit = CircuitFactory.e91_bell_measure(
                            bell_state=bell_state,
                            alice_angle_rad=alice_angle_rad,
                            bob_angle_rad=bob_angle_rad,
                            source_pair_error=source_pair_error,
                            channel_rotation_y_rad=self.channel_rotation_y_rad,
                            channel_rotation_z_rad=self.channel_rotation_z_rad,
                        )
                        probabilities = self._statevector_probabilities(circuit)
                        circuits_by_specification[specification] = (
                            circuit,
                            probabilities,
                        )
                        self.constructed_circuit_count += 1
                    else:
                        circuit, probabilities = cached
                        self.statevector_cache_hits += 1
                    counts = self._sample_probabilities_counts(
                        probabilities,
                        outcome_is_valid=lambda outcome: len(outcome) == 2
                        and all(bit in {"0", "1"} for bit in outcome),
                        expected="two-bit",
                    )
                    self.e91_noiseless_statevector_used = True
                    self._record_execution(circuit, counts)
                    measured_pairs.append(self._bit_pair_from_counts(counts))
                if cancellation_check is not None:
                    cancellation_check()
                continue
            if self._can_run_grouped_aer():
                if not batch:
                    if cancellation_check is not None:
                        cancellation_check()
                    continue
                self._measure_e91_aer_grouped_batch(batch, measured_pairs)
                if cancellation_check is not None:
                    cancellation_check()
                continue
            circuits = [
                CircuitFactory.e91_bell_measure(
                    bell_state=bell_state,
                    alice_angle_rad=alice_angle_rad,
                    bob_angle_rad=bob_angle_rad,
                    source_pair_error=self._sample_source_pair_error(),
                    channel_rotation_y_rad=self.channel_rotation_y_rad,
                    channel_rotation_z_rad=self.channel_rotation_z_rad,
                )
                for alice_angle_rad, bob_angle_rad, bell_state in batch
            ]
            self.constructed_circuit_count += len(circuits)
            if not circuits:
                if cancellation_check is not None:
                    cancellation_check()
                continue
            circuits = self._prepare_circuits(circuits)
            e91_shots = max(self.shots_per_circuit, 64)
            self.e91_distribution_shots_per_circuit = e91_shots
            job = self._run_sampler(circuits, shots=e91_shots)
            result = job.result()
            for circuit, pub_result in zip(circuits, result, strict=True):
                counts = dict(pub_result.data.c.get_counts())
                self._record_execution(circuit, counts)
                measured_pairs.append(self._sample_bit_pair_from_counts(counts))
            if cancellation_check is not None:
                cancellation_check()
        return tuple(measured_pairs)

    def can_omit_e91_unused_results(self) -> bool:
        """Return whether selected E91 rounds can skip circuit evaluation."""

        return self._can_sample_noiseless_statevector()

    def measure_e91_batch_selected(
        self,
        rounds: Sequence[tuple[float, float, str]],
        required: Sequence[bool],
        *,
        cancellation_check: Callable[[], None] | None = None,
    ) -> tuple[tuple[int, int] | None, ...]:
        """Measure selected noiseless E91 rounds while preserving both RNG streams."""

        if len(rounds) != len(required):
            raise ValueError(
                "E91 selection length mismatch: "
                f"got {len(required)} flags for {len(rounds)} rounds",
            )
        if not self.can_omit_e91_unused_results():
            raise ValueError(
                "selected E91 measurement requires the noiseless Statevector path",
            )
        specifications = [
            (
                alice_angle_rad,
                bob_angle_rad,
                bell_state,
                self._sample_source_pair_error(),
            )
            for alice_angle_rad, bob_angle_rad, bell_state in rounds
        ]
        circuits_by_specification: dict[
            tuple[float, float, str, str | None],
            tuple[QuantumCircuit, dict[str, float]],
        ] = {}
        measured_pairs: list[tuple[int, int] | None] = []
        for specification, is_required in zip(
            specifications,
            required,
            strict=True,
        ):
            if cancellation_check is not None:
                cancellation_check()
            if not is_required:
                self._measurement_rng.random()
                self.e91_omitted_circuit_count += 1
                measured_pairs.append(None)
                continue
            cached = circuits_by_specification.get(specification)
            if cached is None:
                (
                    alice_angle_rad,
                    bob_angle_rad,
                    bell_state,
                    source_pair_error,
                ) = specification
                circuit = CircuitFactory.e91_bell_measure(
                    bell_state=bell_state,
                    alice_angle_rad=alice_angle_rad,
                    bob_angle_rad=bob_angle_rad,
                    source_pair_error=source_pair_error,
                    channel_rotation_y_rad=self.channel_rotation_y_rad,
                    channel_rotation_z_rad=self.channel_rotation_z_rad,
                )
                probabilities = self._statevector_probabilities(circuit)
                circuits_by_specification[specification] = (
                    circuit,
                    probabilities,
                )
                self.constructed_circuit_count += 1
            else:
                circuit, probabilities = cached
                self.statevector_cache_hits += 1
            counts = self._sample_probabilities_counts(
                probabilities,
                outcome_is_valid=lambda outcome: len(outcome) == 2
                and all(bit in {"0", "1"} for bit in outcome),
                expected="two-bit",
            )
            self.e91_noiseless_statevector_used = True
            self._record_execution(circuit, counts)
            measured_pairs.append(self._bit_pair_from_counts(counts))
        if cancellation_check is not None:
            cancellation_check()
        return tuple(measured_pairs)

    def provenance(self) -> JSONObject:
        """Return JSON-safe execution provenance for simulation results."""

        details: JSONObject = {
            "primitive": type(self.sampler).__name__,
            "shots_per_circuit": self.shots_per_circuit,
            "max_circuits_per_job": self.max_circuits_per_job,
            "max_recorded_results": self.max_recorded_results,
            "max_statevector_cache_entries": self.max_statevector_cache_entries,
            "qiskit_version": qiskit.__version__,
            "qiskit_aer_version": _qiskit_aer_version(),
        }
        if self.effective_scenario_seed is not None:
            details["backend_seed"] = self.effective_scenario_seed
            details["effective_scenario_seed"] = self.effective_scenario_seed
            details["preparation_rng_seed"] = (
                self.effective_scenario_seed + 0x51A7E
            )
            details["measurement_rng_seed"] = (
                self.effective_scenario_seed + 0xE91
            )
        if self.initial_seed is not None:
            details["backend_initial_seed"] = self.initial_seed
        if self.primitive_seed is not None:
            details["primitive_seed"] = self.primitive_seed
        if self.seed_simulator is not None:
            details["seed_simulator"] = self.seed_simulator
        if self.e91_omitted_circuit_count:
            details["e91_omitted_circuit_count"] = (
                self.e91_omitted_circuit_count
            )
            details["e91_omission_mode"] = (
                "noiseless_unobserved_round_rng_compatible"
            )
        return backend_provenance(self, details)

    def configure_from_scenario(self, scenario: Any) -> None:
        """Bind scenario-level source/channel quantum imperfections."""

        _validate_backend_compatibility(scenario, self)
        self.reset_execution_summary()
        self.preparation_error_probability = require_probability(
            "preparation_error_probability",
            scenario.source.preparation_error_probability,
        )
        self.channel_rotation_y_rad = require_finite_number(
            "channel_rotation_y_rad",
            scenario.channel.polarization_rotation_y_rad,
        )
        self.channel_rotation_z_rad = require_finite_number(
            "channel_rotation_z_rad",
            scenario.channel.polarization_rotation_z_rad,
        )
        self.effective_scenario_seed = require_non_negative_int(
            "scenario.seed",
            scenario.seed,
        )
        self._preparation_rng = random.Random(scenario.seed + 0x51A7E)
        self._measurement_rng = random.Random(scenario.seed + 0xE91)
        self._sampler_job_rng = random.Random(scenario.seed + 0xA3E)
        self._configured_scenario_aer_signature = _scenario_aer_signature(scenario)

    def qiskit_summary(self, *, sample_size: int = 16) -> JSONObject:
        """Return a JSON-safe summary of the latest primitive execution."""

        summary = self.provenance()
        transpilation = self._transpilation_summary()
        summary.update(
            {
                "circuit_count": self.circuit_count,
                "constructed_circuit_count": self.constructed_circuit_count,
                "recorded_circuit_count": len(self.last_circuits),
                "counts_sample": self.last_counts[:sample_size],
                "circuit_metadata_sample": [
                    dict(circuit.metadata or {})
                    for circuit in self.last_circuits[:sample_size]
                ],
                "counts_by_outcome": dict(self.counts_by_outcome),
                "noise_model": self._noise_model_summary(),
                "transpilation": transpilation,
                "statevector_cache_hits": self.statevector_cache_hits,
                "statevector_cache_misses": self.statevector_cache_misses,
                "statevector_cache_evictions": self.statevector_cache_evictions,
                "statevector_cache_size": len(self._statevector_cache),
            },
        )
        if self.e91_distribution_shots_per_circuit is not None:
            summary["e91_distribution_shots_per_circuit"] = (
                self.e91_distribution_shots_per_circuit
            )
        if self.e91_noiseless_statevector_used:
            summary["e91_noiseless_sampler"] = "Statevector"
        if self.bb84_noiseless_statevector_used:
            summary["bb84_noiseless_sampler"] = "Statevector"
        return summary

    def _default_sampler(self) -> Any:
        if self.noise_model is None:
            return StatevectorSampler(seed=self.seed)
        simulator, sampler = _cached_aer_simulator_and_sampler(self.noise_model)
        self._transpilation_backend = simulator
        return sampler

    def _run_sampler(
        self,
        circuits: Sequence[QuantumCircuit],
        *,
        shots: int,
    ) -> Any:
        """Run one batch without restarting the default Aer random stream."""

        if self.noise_model is not None and not self._sampler_provided:
            seed = self._sampler_job_rng.randrange(2**32)
            if hasattr(self.sampler, "_seed"):
                self.sampler._seed = seed
                return self.sampler.run(circuits, shots=shots)
            sampler_type = type(self.sampler)
            self.sampler = sampler_type(
                seed=seed,
                options={"backend_options": {"noise_model": self.noise_model}},
            )
        return self.sampler.run(circuits, shots=shots)

    def _can_run_grouped_aer(self) -> bool:
        return (
            self.noise_model is not None
            and not self._sampler_provided
            and self._transpilation_backend is not None
        )

    def _prepare_grouped_templates(
        self,
        unique_specs: Sequence[tuple[Any, ...]],
        raw_templates: Mapping[tuple[Any, ...], QuantumCircuit],
        prepared_cache: dict[tuple[Any, ...], QuantumCircuit],
    ) -> list[QuantumCircuit]:
        if self.transpilation is None:
            return [raw_templates[spec] for spec in unique_specs]
        if self._prepared_cache_transpilation != self.transpilation:
            self._bb84_prepared_cache.clear()
            self._e91_prepared_cache.clear()
            self._prepared_cache_transpilation = self.transpilation
        missing_specs = [spec for spec in unique_specs if spec not in prepared_cache]
        if missing_specs:
            transpiled = self._prepare_circuits(
                [raw_templates[spec] for spec in missing_specs],
            )
            for spec, circuit in zip(missing_specs, transpiled, strict=True):
                prepared_cache[spec] = circuit
        elif self._effective_transpilation is None:
            self._effective_transpilation = self._transpilation_for_circuits(
                [raw_templates[spec] for spec in unique_specs],
            )
        return [prepared_cache[spec] for spec in unique_specs]

    def _run_aer_grouped_circuits(
        self,
        circuits: Sequence[QuantumCircuit],
        shots_per_spec: Sequence[int],
    ) -> list[list[str]]:
        """Execute unique template circuits on the reused AerSimulator."""

        if not circuits:
            return []
        max_shots = max(shots_per_spec)
        min_shots = min(shots_per_spec)
        if max_shots <= 2048 or max_shots <= 4 * min_shots:
            seed = self._sampler_job_rng.randrange(2**32)
            result = self._transpilation_backend.run(
                list(circuits),
                shots=max_shots,
                seed_simulator=seed,
                memory=True,
            ).result()
            return [
                list(result.get_memory(index)[:needed])
                for index, needed in enumerate(shots_per_spec)
            ]

        grouped_indices: dict[int, list[int]] = {}
        for index, needed in enumerate(shots_per_spec):
            grouped_indices.setdefault(needed, []).append(index)
        memories: list[list[str]] = [[] for _ in circuits]
        for needed, indices in grouped_indices.items():
            seed = self._sampler_job_rng.randrange(2**32)
            bucket_circuits = [circuits[index] for index in indices]
            result = self._transpilation_backend.run(
                bucket_circuits,
                shots=needed,
                seed_simulator=seed,
                memory=True,
            ).result()
            for bucket_pos, original_index in enumerate(indices):
                memories[original_index] = list(result.get_memory(bucket_pos))
        return memories

    def _measure_bb84_aer_grouped_batch(
        self,
        batch: Sequence[tuple[int, str, str, PreparedState | None]],
        measured_bits: list[int],
    ) -> None:
        specifications: list[tuple[Any, ...]] = []
        spec_counts: dict[tuple[Any, ...], int] = {}
        rot_y = self.channel_rotation_y_rad
        rot_z = self.channel_rotation_z_rad
        for bit, alice_basis, bob_basis, prepared_state in batch:
            preparation_bit_flip = (
                prepared_state.preparation_error
                and not prepared_state.preparation_error_applied
                if prepared_state is not None
                else self._sample_preparation_error()
            )
            source_preparation_error = (
                prepared_state is not None and prepared_state.preparation_error
            )
            prepared_bit_meta = (
                prepared_state.prepared_bit if source_preparation_error else None
            )
            spec = (
                bit,
                alice_basis,
                bob_basis,
                preparation_bit_flip,
                source_preparation_error,
                prepared_bit_meta,
                rot_y,
                rot_z,
            )
            specifications.append(spec)
            spec_counts[spec] = spec_counts.get(spec, 0) + 1

        unique_specs = list(spec_counts)
        for spec in unique_specs:
            if spec not in self._bb84_template_cache:
                (
                    bit,
                    alice_basis,
                    bob_basis,
                    preparation_bit_flip,
                    source_preparation_error,
                    prepared_bit_meta,
                    _,
                    _,
                ) = spec
                circuit = CircuitFactory.bb84_prepare_measure(
                    bit,
                    alice_basis,
                    bob_basis,
                    preparation_bit_flip=preparation_bit_flip,
                    channel_rotation_y_rad=rot_y,
                    channel_rotation_z_rad=rot_z,
                )
                if source_preparation_error:
                    circuit.metadata = dict(circuit.metadata or {})
                    circuit.metadata["preparation_error"] = True
                    circuit.metadata["prepared_bit"] = prepared_bit_meta
                self._bb84_template_cache[spec] = circuit
                self.constructed_circuit_count += 1

        prepared_circuits = self._prepare_grouped_templates(
            unique_specs,
            self._bb84_template_cache,
            self._bb84_prepared_cache,
        )
        shots = self.shots_per_circuit
        shots_per_spec = [spec_counts[spec] * shots for spec in unique_specs]
        memories = self._run_aer_grouped_circuits(prepared_circuits, shots_per_spec)

        prepared_by_spec = dict(zip(unique_specs, prepared_circuits, strict=True))
        memory_by_spec = dict(zip(unique_specs, memories, strict=True))
        offsets = dict.fromkeys(unique_specs, 0)

        if shots == 1:
            for spec in specifications:
                offset = offsets[spec]
                outcome = memory_by_spec[spec][offset]
                offsets[spec] = offset + 1
                if outcome not in {"0", "1"}:
                    raise ValueError(f"Expected single-bit counts, got {outcome!r}")
                self._record_execution(prepared_by_spec[spec], {outcome: 1})
                measured_bits.append(int(outcome))
            return

        for spec in specifications:
            offset = offsets[spec]
            end = offset + shots
            offsets[spec] = end
            counts = dict(Counter(memory_by_spec[spec][offset:end]))
            self._record_execution(prepared_by_spec[spec], counts)
            measured_bits.append(self._sample_bit_from_counts(counts))

    def _measure_e91_aer_grouped_batch(
        self,
        batch: Sequence[tuple[float, float, str]],
        measured_pairs: list[tuple[int, int]],
    ) -> None:
        specifications: list[tuple[Any, ...]] = []
        spec_counts: dict[tuple[Any, ...], int] = {}
        rot_y = self.channel_rotation_y_rad
        rot_z = self.channel_rotation_z_rad
        for alice_angle_rad, bob_angle_rad, bell_state in batch:
            spec = (
                alice_angle_rad,
                bob_angle_rad,
                bell_state,
                self._sample_source_pair_error(),
                rot_y,
                rot_z,
            )
            specifications.append(spec)
            spec_counts[spec] = spec_counts.get(spec, 0) + 1

        unique_specs = list(spec_counts)
        for spec in unique_specs:
            if spec not in self._e91_template_cache:
                (
                    alice_angle_rad,
                    bob_angle_rad,
                    bell_state,
                    source_pair_error,
                    _,
                    _,
                ) = spec
                circuit = CircuitFactory.e91_bell_measure(
                    bell_state=bell_state,
                    alice_angle_rad=alice_angle_rad,
                    bob_angle_rad=bob_angle_rad,
                    source_pair_error=source_pair_error,
                    channel_rotation_y_rad=rot_y,
                    channel_rotation_z_rad=rot_z,
                )
                self._e91_template_cache[spec] = circuit
                self.constructed_circuit_count += 1

        prepared_circuits = self._prepare_grouped_templates(
            unique_specs,
            self._e91_template_cache,
            self._e91_prepared_cache,
        )
        shots = self.shots_per_circuit
        shots_per_spec = [spec_counts[spec] * shots for spec in unique_specs]
        memories = self._run_aer_grouped_circuits(prepared_circuits, shots_per_spec)

        prepared_by_spec = dict(zip(unique_specs, prepared_circuits, strict=True))
        memory_by_spec = dict(zip(unique_specs, memories, strict=True))
        offsets = dict.fromkeys(unique_specs, 0)

        if shots == 1:
            for spec in specifications:
                offset = offsets[spec]
                outcome = memory_by_spec[spec][offset]
                offsets[spec] = offset + 1
                if len(outcome) != 2 or any(bit not in {"0", "1"} for bit in outcome):
                    raise ValueError(f"Expected two-bit counts, got {outcome!r}")
                self._record_execution(prepared_by_spec[spec], {outcome: 1})
                measured_pairs.append((int(outcome[-1]), int(outcome[-2])))
            return

        self.e91_distribution_shots_per_circuit = shots
        for spec in specifications:
            offset = offsets[spec]
            end = offset + shots
            offsets[spec] = end
            counts = dict(Counter(memory_by_spec[spec][offset:end]))
            self._record_execution(prepared_by_spec[spec], counts)
            measured_pairs.append(self._sample_bit_pair_from_counts(counts))

    def _prepare_circuits(
        self,
        circuits: Sequence[QuantumCircuit],
    ) -> list[QuantumCircuit]:
        if self.transpilation is None:
            return list(circuits)
        transpilation = self._transpilation_for_circuits(circuits)
        self._effective_transpilation = transpilation
        return transpilation.run(
            circuits,
            backend=self._transpilation_backend,
        )

    def _transpilation_for_circuits(
        self,
        circuits: Sequence[QuantumCircuit],
    ) -> TranspilationOptions:
        if (
            self._channel_marker_noise_enabled()
            and self.transpilation is not None
            and self.transpilation.optimization_level > 0
            and any(circuit.count_ops().get("id", 0) > 0 for circuit in circuits)
        ):
            return replace(self.transpilation, optimization_level=0)
        if self.transpilation is None:
            raise ValueError("transpilation options are not configured")
        return self.transpilation

    def _channel_marker_noise_enabled(self) -> bool:
        if self.noise_model is None:
            return False
        if self.noise_summary is None:
            return True
        if "quantum_error_operations" not in self.noise_summary:
            return True
        operations = self.noise_summary["quantum_error_operations"]
        return "id" in operations

    def _transpilation_summary(self) -> JSONObject:
        active = (
            self._effective_transpilation
            if self._effective_transpilation is not None
            else self.transpilation
        )
        if active is None:
            return disabled_transpilation_summary()
        summary = active.to_dict()
        if (
            self.transpilation is not None
            and active.optimization_level != self.transpilation.optimization_level
        ):
            summary["requested_optimization_level"] = (
                self.transpilation.optimization_level
            )
            summary["adjustment"] = "preserve_aer_channel_marker"
        return summary

    def _noise_model_summary(self) -> JSONObject:
        if self.noise_summary is not None:
            return dict(self.noise_summary)
        if self.noise_model is None:
            return {"enabled": False, "components": []}
        return {
            "enabled": True,
            "components": ["external_noise_model"],
            "basis_gates": list(getattr(self.noise_model, "basis_gates", [])),
        }

    def _sample_preparation_error(self) -> bool:
        return (
            self.preparation_error_probability > 0.0
            and self._preparation_rng.random() < self.preparation_error_probability
        )

    def _sample_source_pair_error(self) -> str | None:
        if (
            self.preparation_error_probability == 0.0
            or self._preparation_rng.random() >= self.preparation_error_probability
        ):
            return None
        return self._preparation_rng.choice(("x", "y", "z"))

    @staticmethod
    def _bit_from_counts(counts: dict[str, int]) -> int:
        if not counts:
            raise ValueError("Sampler returned no counts")
        measured, _ = max(counts.items(), key=lambda item: (item[1], item[0]))
        if measured not in {"0", "1"}:
            raise ValueError(f"Expected single-bit counts, got {measured!r}")
        return int(measured)

    def _sample_bit_from_counts(self, counts: dict[str, int]) -> int:
        if not counts:
            raise ValueError("Sampler returned no counts")
        total = sum(counts.values())
        sample = self._measurement_rng.randrange(total)
        cumulative = 0
        for measured, count in sorted(counts.items()):
            if measured not in {"0", "1"}:
                raise ValueError(f"Expected single-bit counts, got {measured!r}")
            cumulative += count
            if sample < cumulative:
                return int(measured)
        raise ValueError("Sampler counts could not be sampled")

    def _add_counts(self, counts: dict[str, int]) -> None:
        for outcome, count in counts.items():
            self.counts_by_outcome[outcome] = (
                self.counts_by_outcome.get(outcome, 0) + count
            )

    def _record_execution(
        self,
        circuit: QuantumCircuit,
        counts: dict[str, int],
    ) -> None:
        self.circuit_count += 1
        self._add_counts(counts)
        if len(self.last_circuits) < self.max_recorded_results:
            self.last_circuits.append(circuit)
            self.last_counts.append(counts)

    @staticmethod
    def _bit_pair_from_counts(counts: dict[str, int]) -> tuple[int, int]:
        if not counts:
            raise ValueError("Sampler returned no counts")
        measured, _ = max(counts.items(), key=lambda item: (item[1], item[0]))
        if len(measured) != 2 or any(bit not in {"0", "1"} for bit in measured):
            raise ValueError(f"Expected two-bit counts, got {measured!r}")
        alice_bit = int(measured[-1])
        bob_bit = int(measured[-2])
        return alice_bit, bob_bit

    def _sample_bit_pair_from_counts(self, counts: dict[str, int]) -> tuple[int, int]:
        if not counts:
            raise ValueError("Sampler returned no counts")
        total = sum(counts.values())
        sample = self._measurement_rng.randrange(total)
        cumulative = 0
        for measured, count in sorted(counts.items()):
            if len(measured) != 2 or any(bit not in {"0", "1"} for bit in measured):
                raise ValueError(f"Expected two-bit counts, got {measured!r}")
            cumulative += count
            if sample < cumulative:
                alice_bit = int(measured[-1])
                bob_bit = int(measured[-2])
                return alice_bit, bob_bit
        raise ValueError("Sampler counts could not be sampled")

    def _can_sample_noiseless_statevector(self) -> bool:
        return (
            not self._sampler_provided
            and self.noise_model is None
            and self.transpilation is None
        )

    def _sample_bb84_statevector_counts(
        self,
        circuit: QuantumCircuit,
    ) -> dict[str, int]:
        return self._sample_statevector_counts(
            circuit,
            outcome_is_valid=lambda outcome: outcome in {"0", "1"},
            expected="single-bit",
        )

    def _sample_e91_statevector_counts(
        self,
        circuit: QuantumCircuit,
    ) -> dict[str, int]:
        return self._sample_statevector_counts(
            circuit,
            outcome_is_valid=lambda outcome: len(outcome) == 2
            and all(bit in {"0", "1"} for bit in outcome),
            expected="two-bit",
        )

    def _sample_statevector_counts(
        self,
        circuit: QuantumCircuit,
        *,
        outcome_is_valid: Callable[[str], bool],
        expected: str,
    ) -> dict[str, int]:
        return self._sample_probabilities_counts(
            self._statevector_probabilities(circuit),
            outcome_is_valid=outcome_is_valid,
            expected=expected,
        )

    def _sample_probabilities_counts(
        self,
        probabilities: Mapping[str, float],
        *,
        outcome_is_valid: Callable[[str], bool],
        expected: str,
    ) -> dict[str, int]:
        sample = self._measurement_rng.random()
        cumulative = 0.0
        sorted_outcomes = sorted(probabilities.items())
        for outcome, probability in sorted_outcomes:
            if not outcome_is_valid(outcome):
                raise ValueError(
                    f"Expected {expected} statevector outcome, got {outcome!r}",
                )
            cumulative += probability
            if sample < cumulative:
                return {outcome: 1}
        outcome = sorted_outcomes[-1][0]
        return {outcome: 1}

    def _statevector_probabilities(
        self,
        circuit: QuantumCircuit,
    ) -> dict[str, float]:
        unitary = circuit.remove_final_measurements(inplace=False)
        cache_key = _circuit_cache_key(unitary)
        if cache_key is not None and cache_key in self._statevector_cache:
            self.statevector_cache_hits += 1
            self._statevector_cache.move_to_end(cache_key)
            return self._statevector_cache[cache_key]

        self.statevector_cache_misses += 1
        probabilities = Statevector.from_instruction(unitary).probabilities_dict()
        if cache_key is None or self.max_statevector_cache_entries == 0:
            return probabilities
        if len(self._statevector_cache) >= self.max_statevector_cache_entries:
            self._statevector_cache.popitem(last=False)
            self.statevector_cache_evictions += 1
        self._statevector_cache[cache_key] = probabilities
        return probabilities


def _circuit_cache_key(circuit: QuantumCircuit) -> tuple[Any, ...] | None:
    global_phase = _freeze_circuit_parameter(circuit.global_phase)
    if global_phase is None:
        return None
    instructions: list[tuple[Any, ...]] = []
    for instruction in circuit.data:
        operation = instruction.operation
        if getattr(operation, "condition", None) is not None:
            return None
        parameters: list[tuple[Any, ...]] = []
        for parameter in operation.params:
            frozen = _freeze_circuit_parameter(parameter)
            if frozen is None:
                return None
            parameters.append(frozen)
        instructions.append(
            (
                type(operation).__module__,
                type(operation).__qualname__,
                operation.name,
                tuple(parameters),
                tuple(circuit.find_bit(bit).index for bit in instruction.qubits),
                tuple(circuit.find_bit(bit).index for bit in instruction.clbits),
            ),
        )
    return (
        circuit.num_qubits,
        circuit.num_clbits,
        global_phase,
        tuple(instructions),
    )


def _freeze_circuit_parameter(value: Any) -> tuple[Any, ...] | None:
    if value is None or isinstance(value, str):
        return (type(value).__name__, value)
    if isinstance(value, bool):
        return ("bool", value)
    if isinstance(value, Integral):
        return ("int", int(value))
    if isinstance(value, Real):
        return ("float", float(value).hex())
    if isinstance(value, Complex):
        normalized = complex(value)
        return ("complex", normalized.real.hex(), normalized.imag.hex())
    parameters = getattr(value, "parameters", None)
    if parameters == set():
        try:
            return ("float", float(value).hex())
        except (TypeError, ValueError):
            return None
    return None
