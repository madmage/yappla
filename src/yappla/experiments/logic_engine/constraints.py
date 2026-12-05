"""Finite-domain constraints shared by constrained entailment and search."""

from __future__ import annotations

from dataclasses import dataclass
from typing import FrozenSet, Union

from .terms import Term, Variable


@dataclass(frozen=True)
class DomainConstraint:
    variable: Variable
    values: FrozenSet[Term]


@dataclass(frozen=True)
class NotEqualConstraint:
    left: Term
    right: Term


Constraint = Union[DomainConstraint, NotEqualConstraint]
