"""Finite-domain labeling and optimization, independent of entailment."""

from __future__ import annotations

from copy import deepcopy
from typing import Callable, Dict, Iterable, List, Mapping, Optional, Set

from .constraints import Constraint, DomainConstraint, NotEqualConstraint
from .terms import Term, Variable, render


Assignment = Dict[str, Term]
Objective = Callable[[Assignment], float]
BoundsFunction = Callable[[Mapping[Variable, Set[Term]], List[Variable], int, bool], float]


class FiniteDomainSearch:
    """Enumerate finite-domain assignments or optimize an objective over them.

    This search API can be used without constructing an entailment engine.
    Variables in ``domains`` are ``Variable`` instances; constraints may
    further restrict those domains or require two terms to differ.
    """

    def search(
        self,
        domains: Mapping[Variable, Iterable[Term]],
        constraints: Iterable[Constraint] = (),
        *,
        objective: Optional[Objective] = None,
        maximize: bool = True,
        bounds_fn: Optional[BoundsFunction] = None,
    ) -> List[Assignment]:
        current = {variable: set(values) for variable, values in domains.items()}
        if any(not values for values in current.values()):
            return []

        constraint_list = list(constraints)
        variables = list(current)
        for constraint in constraint_list:
            involved = (
                [constraint.variable]
                if isinstance(constraint, DomainConstraint)
                else [
                    term
                    for term in (constraint.left, constraint.right)
                    if isinstance(term, Variable)
                ]
            )
            if any(variable not in current for variable in involved):
                raise ValueError("Every constrained variable must have a finite domain.")

        if not self._propagate(current, constraint_list):
            return []

        best_score = None
        solutions: List[Assignment] = []

        def visit(index: int, possible: Dict[Variable, Set[Term]]) -> None:
            nonlocal best_score, solutions
            if index == len(variables):
                assignment = {
                    variable.name: next(iter(possible[variable])) for variable in variables
                }
                if objective is None:
                    solutions.append(assignment)
                    return
                score = objective(assignment)
                if best_score is None or (score > best_score if maximize else score < best_score):
                    best_score = score
                    solutions = [assignment]
                elif score == best_score:
                    solutions.append(assignment)
                return

            variable = variables[index]
            for value in sorted(possible[variable], key=render):
                branch = deepcopy(possible)
                branch[variable] = {value}
                if not self._propagate(branch, constraint_list):
                    continue
                if bounds_fn is not None and best_score is not None:
                    bound = bounds_fn(branch, variables, index, maximize)
                    if maximize and bound < best_score:
                        continue
                    if not maximize and bound > best_score:
                        continue
                visit(index + 1, branch)

        visit(0, current)
        return solutions

    @staticmethod
    def _propagate(domains: Dict[Variable, Set[Term]], constraints: List[Constraint]) -> bool:
        changed = True
        while changed:
            changed = False
            for constraint in constraints:
                if isinstance(constraint, DomainConstraint):
                    domain = domains[constraint.variable]
                    narrowed = domain & set(constraint.values)
                    if not narrowed:
                        return False
                    if narrowed != domain:
                        domains[constraint.variable] = narrowed
                        changed = True
                    continue

                left, right = constraint.left, constraint.right
                if left == right:
                    return False
                if isinstance(left, Variable) and isinstance(right, Variable):
                    left_domain, right_domain = domains[left], domains[right]
                    if left_domain == right_domain and len(left_domain) == 1:
                        return False
                    if len(left_domain) == 1:
                        narrowed = right_domain - left_domain
                        if not narrowed:
                            return False
                        if narrowed != right_domain:
                            domains[right] = narrowed
                            changed = True
                    if len(right_domain) == 1:
                        narrowed = left_domain - right_domain
                        if not narrowed:
                            return False
                        if narrowed != left_domain:
                            domains[left] = narrowed
                            changed = True
                elif isinstance(left, Variable):
                    narrowed = domains[left] - {right}
                    if not narrowed:
                        return False
                    if narrowed != domains[left]:
                        domains[left] = narrowed
                        changed = True
                elif isinstance(right, Variable):
                    narrowed = domains[right] - {left}
                    if not narrowed:
                        return False
                    if narrowed != domains[right]:
                        domains[right] = narrowed
                        changed = True
                elif left == right:
                    return False
        return True
