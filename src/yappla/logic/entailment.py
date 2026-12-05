"""Depth-bounded SLD entailment sub-engine."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Mapping, Optional, Tuple

from .constraints import DomainConstraint, NotEqualConstraint
from .knowledge_base import KnowledgeBase
from .parser import Clause, parse_goals, variables_in
from .terms import Compound, Substitution, Term, Variable, walk, unify


@dataclass(frozen=True)
class EntailmentResult:
    query: str
    answers: Tuple[Dict[str, Term], ...]
    steps: int
    truncated: bool
    residual_constraints: Tuple[str, ...] = ()

    @property
    def entailed(self) -> bool:
        return bool(self.answers)


def _fresh_clause(clause: Clause) -> Clause:
    variables: Dict[Variable, Variable] = {}

    def fresh(term: Term) -> Term:
        if isinstance(term, Variable):
            if term not in variables:
                variables[term] = Variable.create(term.name)
            return variables[term]
        if isinstance(term, Compound):
            return Compound(term.name, tuple(fresh(arg) for arg in term.arguments))
        return term

    def fresh_goal(goal):
        if isinstance(goal, DomainConstraint):
            return DomainConstraint(
                fresh(goal.variable), frozenset(fresh(value) for value in goal.values)
            )
        if isinstance(goal, NotEqualConstraint):
            return NotEqualConstraint(fresh(goal.left), fresh(goal.right))
        return fresh(goal)

    return Clause(fresh(clause.head), tuple(fresh_goal(goal) for goal in clause.body))


class EntailmentEngine:
    """Answer positive Horn-clause queries against a ``KnowledgeBase``."""

    name = "simple"
    supports = ("entailment",)
    description = "Positive Horn-clause entailment with depth-first SLD resolution."

    def __init__(self, knowledge_base: KnowledgeBase):
        self.knowledge_base = knowledge_base

    def _ensure_deterministic_knowledge_base(self) -> None:
        if self.knowledge_base.has_probabilistic_clauses:
            raise ValueError(
                "This entailment engine does not support probabilistic clauses; "
                "select the 'probabilistic' engine."
            )

    def query(self, goal: str, *, max_depth: int = 100, max_answers: int = 100) -> EntailmentResult:
        self._ensure_deterministic_knowledge_base()
        if max_depth <= 0 or max_answers <= 0:
            raise ValueError("max_depth and max_answers must be positive integers.")
        goals = parse_goals(goal)
        if any(not isinstance(item, Compound) for item in goals) or any(
            not isinstance(item, Compound) for clause in self.knowledge_base for item in clause.body
        ):
            raise ValueError("This entailment engine does not support finite-domain constraints.")
        query_variables = variables_in(goals)
        answers: List[Dict[str, Term]] = []
        seen = set()
        steps = 0
        truncated = False

        def solve(
            pending: Tuple[Compound, ...], substitution: Mapping[Variable, Term], depth: int
        ) -> None:
            nonlocal steps, truncated
            if len(answers) >= max_answers:
                truncated = True
                return
            if not pending:
                answer = {
                    variable.name: walk(variable, substitution) for variable in query_variables
                }
                key = tuple(sorted((name, repr(value)) for name, value in answer.items()))
                if key not in seen:
                    seen.add(key)
                    answers.append(answer)
                return
            if depth >= max_depth:
                truncated = True
                return

            current = walk(pending[0], substitution)
            if not isinstance(current, Compound):
                return
            rest = pending[1:]
            for stored_clause in self.knowledge_base.clauses_for(
                current.name, len(current.arguments)
            ):
                steps += 1
                clause = _fresh_clause(stored_clause)
                updated = unify(current, clause.head, substitution)
                if updated is not None:
                    solve(clause.body + rest, updated, depth + 1)
                if len(answers) >= max_answers:
                    truncated = True
                    return

        solve(goals, {}, 0)
        return EntailmentResult(goal, tuple(answers), steps, truncated)

    def query_is_entailed(self, goal: str, *, max_depth: int = 100) -> bool:
        return self.query(goal, max_depth=max_depth, max_answers=1).entailed
