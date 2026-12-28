"""Controlled Qiskit transpilation options for QKD circuits."""

from __future__ import annotations

import threading
import weakref
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from qiskit import QuantumCircuit
from qiskit.transpiler import generate_preset_pass_manager

from qiskit_qkd._json import JSONObject
from qiskit_qkd._validation import require_non_negative_int

_MAX_PASS_MANAGER_CACHE_ENTRIES = 32
_SINGLE_PROCESS_MAX_QUBITS = 4
_PASS_MANAGER_CACHE_LOCK = threading.Lock()
_PASS_MANAGER_CACHE: OrderedDict[
    tuple[int, int | None, tuple[str, ...] | None, int | None, int | None],
    tuple[weakref.ReferenceType[Any] | None, weakref.ReferenceType[Any] | None, Any],
] = OrderedDict()


def _cached_pass_manager(
    *,
    optimization_level: int,
    seed_transpiler: int | None,
    basis_gates: tuple[str, ...] | None,
    backend: Any | None,
    target: Any | None,
) -> Any:
    """Return a cached preset PassManager without retaining backend/target refs."""

    backend_ref: weakref.ReferenceType[Any] | None = None
    target_ref: weakref.ReferenceType[Any] | None = None
    cacheable = True
    try:
        if backend is not None:
            backend_ref = weakref.ref(backend)
        if target is not None:
            target_ref = weakref.ref(target)
    except TypeError:
        cacheable = False

    if not cacheable:
        return generate_preset_pass_manager(
            optimization_level=optimization_level,
            backend=backend,
            target=target,
            basis_gates=list(basis_gates) if basis_gates else None,
            seed_transpiler=seed_transpiler,
        )

    key = (
        optimization_level,
        seed_transpiler,
        basis_gates,
        None if backend is None else id(backend),
        None if target is None else id(target),
    )
    with _PASS_MANAGER_CACHE_LOCK:
        cached = _PASS_MANAGER_CACHE.get(key)
        if cached is not None:
            cached_backend_ref, cached_target_ref, pass_manager = cached
            backend_matches = (
                backend is None and cached_backend_ref is None
            ) or (cached_backend_ref is not None and cached_backend_ref() is backend)
            target_matches = (
                target is None and cached_target_ref is None
            ) or (cached_target_ref is not None and cached_target_ref() is target)
            if backend_matches and target_matches:
                _PASS_MANAGER_CACHE.move_to_end(key)
                return pass_manager
            del _PASS_MANAGER_CACHE[key]

    pass_manager = generate_preset_pass_manager(
        optimization_level=optimization_level,
        backend=backend,
        target=target,
        basis_gates=list(basis_gates) if basis_gates else None,
        seed_transpiler=seed_transpiler,
    )
    with _PASS_MANAGER_CACHE_LOCK:
        _PASS_MANAGER_CACHE[key] = (backend_ref, target_ref, pass_manager)
        _PASS_MANAGER_CACHE.move_to_end(key)
        while len(_PASS_MANAGER_CACHE) > _MAX_PASS_MANAGER_CACHE_ENTRIES:
            _PASS_MANAGER_CACHE.popitem(last=False)
    return pass_manager


def clear_pass_manager_cache() -> None:
    """Clear the cached preset PassManager instances."""

    with _PASS_MANAGER_CACHE_LOCK:
        _PASS_MANAGER_CACHE.clear()


def _normalize_basis_gates(value: Sequence[str] | None) -> tuple[str, ...] | None:
    if value is None:
        return None
    return tuple(str(gate) for gate in value)


@dataclass(frozen=True, slots=True)
class TranspilationOptions:
    """Small JSON-reportable wrapper around Qiskit's pass-manager flow."""

    optimization_level: int = 1
    seed_transpiler: int | None = None
    basis_gates: tuple[str, ...] | None = None
    backend: Any | None = None
    target: Any | None = None

    def __post_init__(self) -> None:
        level = require_non_negative_int(
            "optimization_level",
            self.optimization_level,
        )
        if level > 3:
            raise ValueError("optimization_level must be between 0 and 3")
        object.__setattr__(self, "optimization_level", level)
        if self.seed_transpiler is not None:
            object.__setattr__(
                self,
                "seed_transpiler",
                require_non_negative_int("seed_transpiler", self.seed_transpiler),
            )
        object.__setattr__(
            self,
            "basis_gates",
            _normalize_basis_gates(self.basis_gates),
        )

    def run(
        self,
        circuits: Sequence[QuantumCircuit],
        *,
        backend: Any | None = None,
    ) -> list[QuantumCircuit]:
        """Transpile circuits while preserving circuit metadata."""

        circuit_list = list(circuits)
        if not circuit_list:
            return []
        effective_backend = self.backend if self.backend is not None else backend
        pass_manager = _cached_pass_manager(
            optimization_level=self.optimization_level,
            seed_transpiler=self.seed_transpiler,
            basis_gates=self.basis_gates,
            backend=effective_backend,
            target=self.target,
        )
        # Small QKD circuits (1-2 qubits) spend orders of magnitude more time
        # forking/pickling across worker processes than transpiling inline.
        num_processes = (
            1
            if all(
                circuit.num_qubits <= _SINGLE_PROCESS_MAX_QUBITS
                for circuit in circuit_list
            )
            else None
        )
        transpiled = pass_manager.run(circuit_list, num_processes=num_processes)
        return list(transpiled) if isinstance(transpiled, list) else [transpiled]

    def to_dict(self) -> JSONObject:
        """Return JSON-safe transpilation provenance."""

        return {
            "enabled": True,
            "optimization_level": self.optimization_level,
            "seed_transpiler": self.seed_transpiler,
            "basis_gates": list(self.basis_gates) if self.basis_gates else None,
            "backend": type(self.backend).__name__ if self.backend else None,
            "target": type(self.target).__name__ if self.target else None,
        }


def disabled_transpilation_summary() -> JSONObject:
    """Return the standard JSON-safe summary for no transpilation."""

    return {
        "enabled": False,
        "optimization_level": None,
        "seed_transpiler": None,
        "basis_gates": None,
        "backend": None,
        "target": None,
    }
