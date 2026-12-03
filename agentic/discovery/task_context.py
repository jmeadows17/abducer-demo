# SPDX-FileCopyrightText: © 2026 Idiap Research Institute <contact@idiap.ch>
# SPDX-License-Identifier: MIT
"""Explicit public task intake shared by production callers and evaluations."""
from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Mapping

from .contracts import ContractError, canonical_digest, validate_identifier


class TaskNotSuitable(RuntimeError):
    """A recorded public-task diagnosis declined the conceptual workflow."""


def canonical_authoring_context(state):
    """Exact semantic fields; omit duplicated receipt/event envelopes from prompts.

    The complete state stays in the verified transaction store. This explicit
    projection is data for authors, never a replacement state or authority.
    Prior authored critiques are supplied separately by the task lifecycle.
    """
    fields = ('target_id', 'run_id', 'generation', 'concepts', 'hypotheses',
              'conceptual_systems', 'branches', 'retired_routes', 'stale_branches',
              'understanding_deltas', 'branch_attempts', 'active_theory_constellation')
    return {"canonical_state_digest": canonical_digest(state),
            "canonical_projection_fields": list(fields),
            "canonical_state_projection": {k: copy.deepcopy(state[k]) for k in fields if k in state}}


@dataclass(frozen=True)
class DiscoveryTaskSpec:
    target_id: str
    topic: str
    statement: str
    commitments: tuple[str, ...]
    answer_depth: str
    role: str
    evidence_round: int
    public_inputs: Mapping[str, Any]

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "DiscoveryTaskSpec":
        fields = set(cls.__dataclass_fields__)
        if not isinstance(value, Mapping) or set(value) != fields:
            raise ContractError("public task requires exactly the declared task-context fields")
        validate_identifier(value["target_id"], "target_id")
        for name in ("topic", "statement", "answer_depth", "role"):
            if not isinstance(value[name], str) or not value[name].strip():
                raise ContractError(f"public task {name} must be nonempty text")
        commitments = value["commitments"]
        if (not isinstance(commitments, (list, tuple)) or not commitments
                or any(not isinstance(x, str) or not x.strip() for x in commitments)):
            raise ContractError("public task requires explicit commitments")
        if type(value["evidence_round"]) is not int or value["evidence_round"] < 0:
            raise ContractError("invalid evidence round")
        if not isinstance(value["public_inputs"], Mapping):
            raise ContractError("public inputs must be an object")
        canonical_digest(value)  # Reject values outside the canonical JSON domain.
        return cls(**{**copy.deepcopy(dict(value)), "commitments": tuple(commitments)})

    def as_dict(self) -> dict[str, Any]:
        return {**copy.deepcopy(self.__dict__), "commitments": list(self.commitments)}

    def target_context(self) -> dict[str, Any]:
        return {"target_id": self.target_id, "topic": self.topic,
                "statement": self.statement, "commitments": list(self.commitments),
                "answer_depth": self.answer_depth, "role": self.role,
                "evidence_round": self.evidence_round,
                "public_inputs": copy.deepcopy(dict(self.public_inputs))}

    def validate_successor(self, earlier: "DiscoveryTaskSpec") -> None:
        for key in ("target_id", "topic", "statement", "commitments", "answer_depth", "role"):
            if getattr(self, key) != getattr(earlier, key):
                raise ContractError(f"evidence update changes frozen task field {key}")
        if self.evidence_round != earlier.evidence_round + 1:
            raise ContractError("evidence must advance exactly one round")
        old = earlier.public_inputs.get("observations", [])
        new = self.public_inputs.get("observations", [])
        if not isinstance(old, list) or not isinstance(new, list) or new[:len(old)] != old:
            raise ContractError("evidence update removed or rewrote earlier observations")
        mutable = {"observations", "queries", "round"}
        if ({k: v for k, v in self.public_inputs.items() if k not in mutable}
                != {k: v for k, v in earlier.public_inputs.items() if k not in mutable}):
            raise ContractError("evidence update changes frozen public scope or resources")
