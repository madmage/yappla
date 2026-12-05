"""Terms and unification for the experimental Horn-clause engine."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import count
from typing import Dict, Mapping, Optional, Union


_variable_ids = count()


@dataclass(frozen=True)
class Variable:
    name: str
    identity: int

    @classmethod
    def create(cls, name: str) -> "Variable":
        return cls(name, next(_variable_ids))


@dataclass(frozen=True)
class Atom:
    value: str


@dataclass(frozen=True)
class Number:
    value: Union[int, float]


@dataclass(frozen=True)
class Compound:
    name: str
    arguments: tuple


Term = Union[Variable, Atom, Number, Compound]
Substitution = Dict[Variable, Term]


def dereference(term: Term, substitution: Mapping[Variable, Term]) -> Term:
    while isinstance(term, Variable) and term in substitution:
        term = substitution[term]
    return term


def walk(term: Term, substitution: Mapping[Variable, Term]) -> Term:
    term = dereference(term, substitution)
    if isinstance(term, Compound):
        return Compound(
            term.name, tuple(walk(argument, substitution) for argument in term.arguments)
        )
    return term


def _occurs(variable: Variable, term: Term, substitution: Mapping[Variable, Term]) -> bool:
    term = dereference(term, substitution)
    if term == variable:
        return True
    if isinstance(term, Compound):
        return any(_occurs(variable, argument, substitution) for argument in term.arguments)
    return False


def unify(left: Term, right: Term, substitution: Mapping[Variable, Term]) -> Optional[Substitution]:
    result = dict(substitution)
    pending = [(left, right)]
    while pending:
        left_term, right_term = pending.pop()
        left_term = dereference(left_term, result)
        right_term = dereference(right_term, result)
        if left_term == right_term:
            continue
        if isinstance(left_term, Variable):
            if _occurs(left_term, right_term, result):
                return None
            result[left_term] = right_term
            continue
        if isinstance(right_term, Variable):
            if _occurs(right_term, left_term, result):
                return None
            result[right_term] = left_term
            continue
        if (
            isinstance(left_term, Compound)
            and isinstance(right_term, Compound)
            and left_term.name == right_term.name
            and len(left_term.arguments) == len(right_term.arguments)
        ):
            pending.extend(zip(left_term.arguments, right_term.arguments))
            continue
        return None
    return result


def render(term: Term, substitution: Mapping[Variable, Term] = None) -> str:
    substitution = substitution or {}
    term = walk(term, substitution)
    if isinstance(term, Variable):
        return term.name
    if isinstance(term, Atom):
        if (
            term.value
            and (term.value[0].islower() or term.value[0] == "_")
            and all(char.isalnum() or char == "_" for char in term.value)
        ):
            return term.value
        return repr(term.value)
    if isinstance(term, Number):
        return str(term.value)
    arguments = ", ".join(render(argument, substitution) for argument in term.arguments)
    return f"{term.name}({arguments})"
