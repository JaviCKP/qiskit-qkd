"""Stable, domain-separated seeds for adaptive-EVE studies."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence

from qiskit_qkd._validation import require_non_empty_str, require_non_negative_int


def derive_labeled_seed(base_seed: int, *labels: str) -> int:
    """Derive a portable 32-bit seed from a seed and explicit domain labels.

    The hashed byte representation is compact UTF-8 JSON containing
    ``[base_seed, *labels]``.  Fixing that framing makes the derivation stable
    across processes and prevents ambiguous concatenations such as
    ``("ab", "c")`` and ``("a", "bc")``.
    """

    seed = require_non_negative_int("base_seed", base_seed)
    if not labels:
        raise ValueError("labels must contain at least one domain label")
    normalized = [
        require_non_empty_str(f"labels[{index}]", label)
        for index, label in enumerate(labels)
    ]
    encoded = json.dumps(
        [seed, *normalized],
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return int.from_bytes(hashlib.sha256(encoded).digest()[:4], "big")


def _derive_unique_labeled_seeds(
    base_seed: int,
    label_groups: Sequence[Sequence[str]],
) -> tuple[int, ...]:
    """Derive a deterministic batch without reusing a truncated 32-bit seed."""

    used: set[int] = set()
    result: list[int] = []
    for labels in label_groups:
        retry = 0
        while True:
            retry_labels = (
                tuple(labels)
                if retry == 0
                else (*labels, f"collision_retry:{retry}")
            )
            candidate = derive_labeled_seed(base_seed, *retry_labels)
            if candidate not in used:
                used.add(candidate)
                result.append(candidate)
                break
            retry += 1
            if retry > 1_000:
                raise RuntimeError(
                    "could not derive a unique 32-bit seed after 1,000 retries",
                )
    return tuple(result)


__all__ = ["derive_labeled_seed"]
