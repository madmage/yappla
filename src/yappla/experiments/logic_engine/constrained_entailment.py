"""Finite-domain constraint-aware entailment built on the simple SLD engine."""

from __future__ import annotations

from typing import Dict, List, Mapping, Tuple

from .constraints import DomainConstraint, NotEqualConstraint
from .entailment import EntailmentEngine, EntailmentResult, _fresh_clause
from .parser import Goal, parse_goals, variables_in
from .terms import Compound, Term, Variable, render, walk, unify


class ConstrainedEntailmentEngine(EntailmentEngine):
    """Entailment engine with finite domains and disequality constraints.

    Finite-domain constraints branch over their allowed values. Disequalities
    are checked after the remaining goals have had a chance to bind variables.
    """

    name = "constrained"
    supports = ("entailment", "finite-domain-constraints")
    description = (
        "Positive Horn-clause entailment with finite-domain constraints and " "disequality checks."
    )

    def query(self, goal: str, *, max_depth: int = 100, max_answers: int = 100) -> EntailmentResult:
        self._ensure_deterministic_knowledge_base()
        if max_depth <= 0 or max_answers <= 0:
            raise ValueError("max_depth and max_answers must be positive integers.")
        goals = parse_goals(goal)
        query_variables = variables_in(goals)
        answers: List[Dict[str, Term]] = []
        seen = set()
        residuals = set()
        steps = 0
        truncated = False

        def finish(
            constraints: Tuple[NotEqualConstraint, ...], substitution: Mapping[Variable, Term]
        ) -> bool:
            for constraint in constraints:
                left = walk(constraint.left, substitution)
                right = walk(constraint.right, substitution)
                if left == right:
                    return False
                if isinstance(left, Variable) or isinstance(right, Variable):
                    residuals.add(f"{render(left)} != {render(right)}")
            return True

        def solve(
            pending: Tuple[Goal, ...],
            substitution: Mapping[Variable, Term],
            residual: Tuple[NotEqualConstraint, ...],
            depth: int,
        ) -> None:
            nonlocal steps, truncated
            if len(answers) >= max_answers:
                truncated = True
                return
            if not pending:
                if not finish(residual, substitution):
                    return
                answer = {
                    variable.name: walk(variable, substitution) for variable in query_variables
                }
                key = tuple(sorted((name, repr(value)) for name, value in answer.items()))
                if key not in seen:
                    seen.add(key)
                    answers.append(answer)
                return
            current, rest = pending[0], pending[1:]
            if isinstance(current, DomainConstraint):
                variable = walk(current.variable, substitution)
                if isinstance(variable, Variable):
                    for value in sorted(current.values, key=render):
                        updated = unify(variable, value, substitution)
                        if updated is not None:
                            solve(rest, updated, residual, depth)
                elif variable in current.values:
                    solve(rest, substitution, residual, depth)
                return
            if isinstance(current, NotEqualConstraint):
                solve(rest, substitution, residual + (current,), depth)
                return

            if depth >= max_depth:
                truncated = True
                return
            current = walk(current, substitution)
            if not isinstance(current, Compound):
                return
            for stored_clause in self.knowledge_base.clauses_for(
                current.name, len(current.arguments)
            ):
                steps += 1
                clause = _fresh_clause(stored_clause)
                updated = unify(current, clause.head, substitution)
                if updated is not None:
                    solve(clause.body + rest, updated, residual, depth + 1)
                if len(answers) >= max_answers:
                    truncated = True
                    return

        solve(goals, {}, (), 0)
        return EntailmentResult(goal, tuple(answers), steps, truncated, tuple(sorted(residuals)))

    def query_is_entailed(self, goal: str, *, max_depth: int = 100) -> bool:
        return self.query(goal, max_depth=max_depth, max_answers=1).entailed
