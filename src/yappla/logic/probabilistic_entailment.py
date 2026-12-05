"""Exact possible-worlds entailment for probabilistic Horn clauses."""

from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
from itertools import product
from typing import Dict, Optional, Tuple

from .entailment import EntailmentEngine
from .knowledge_base import KnowledgeBase
from .parser import parse_goals, variables_in
from .terms import Compound, Term, render


@dataclass(frozen=True)
class ProbabilisticAnswer:
    bindings: Dict[str, Term]
    probability: Fraction


@dataclass(frozen=True)
class ProbabilisticEntailmentResult:
    query: str
    answers: Tuple[ProbabilisticAnswer, ...]
    probability: Optional[Fraction]
    worlds_evaluated: int
    steps: int

    @property
    def entailed(self) -> bool:
        if self.probability is not None:
            return self.probability > 0
        return bool(self.answers)


class ProbabilisticEntailmentEngine:
    """Compute query probabilities by enumerating independent clause switches."""

    name = "probabilistic"
    supports = ("entailment", "probabilistic")
    description = (
        "Exact possible-worlds entailment; each probabilistic clause is one " "independent switch."
    )
    DEFAULT_MAX_WORLDS = 65536

    def __init__(self, knowledge_base: KnowledgeBase):
        self.knowledge_base = knowledge_base

    def query(
        self,
        goal: str,
        *,
        max_depth: int = 100,
        max_answers: int = 100,
        max_worlds: int = DEFAULT_MAX_WORLDS,
    ) -> ProbabilisticEntailmentResult:
        if max_depth <= 0 or max_answers <= 0 or max_worlds <= 0:
            raise ValueError("max_depth, max_answers, and max_worlds must be positive integers.")
        goals = parse_goals(goal)
        if any(not isinstance(item, Compound) for item in goals) or any(
            not isinstance(item, Compound) for clause in self.knowledge_base for item in clause.body
        ):
            raise ValueError(
                "Probabilistic entailment supports predicate goals and Horn-clause bodies only."
            )

        fixed_clauses = []
        switches = []
        for clause in self.knowledge_base:
            if clause.probability is None:
                fixed_clauses.append(clause)
                continue
            probability = Fraction(str(clause.probability))
            if not 0 <= probability <= 1:
                raise ValueError("Clause probabilities must be between 0 and 1.")
            if probability == 1:
                fixed_clauses.append(clause)
            elif probability > 0:
                switches.append((clause, probability))

        world_count = 1 << len(switches)
        if world_count > max_worlds:
            raise ValueError(
                f"Exact inference requires {world_count} possible worlds, "
                f"exceeding max_worlds={max_worlds}."
            )

        query_variables = variables_in(goals)
        answer_probabilities: Dict[Tuple[Tuple[str, str], ...], Fraction] = {}
        answer_bindings: Dict[Tuple[Tuple[str, str], ...], Dict[str, Term]] = {}
        ground_probability = Fraction(0)
        steps = 0
        worlds_evaluated = 0

        for enabled in product((False, True), repeat=len(switches)):
            world_probability = Fraction(1)
            world_clauses = list(fixed_clauses)
            for (clause, probability), is_enabled in zip(switches, enabled):
                if is_enabled:
                    world_probability *= probability
                    world_clauses.append(clause)
                else:
                    world_probability *= 1 - probability

            deterministic_kb = KnowledgeBase(
                replace(clause, probability=None) for clause in world_clauses
            )
            result = EntailmentEngine(deterministic_kb).query(
                goal, max_depth=max_depth, max_answers=max_answers
            )
            worlds_evaluated += 1
            steps += result.steps
            if result.truncated:
                raise ValueError(
                    "Exact inference was truncated in a possible world; "
                    "increase max_depth or max_answers."
                )

            if not query_variables:
                if result.entailed:
                    ground_probability += world_probability
                continue

            for answer in result.answers:
                key = tuple(
                    sorted(
                        ((name, render(value)) for name, value in answer.items()),
                        key=lambda item: item[0],
                    )
                )
                answer_bindings.setdefault(key, answer)
                answer_probabilities[key] = (
                    answer_probabilities.get(key, Fraction(0)) + world_probability
                )

        if not query_variables:
            return ProbabilisticEntailmentResult(
                goal, (), ground_probability, worlds_evaluated, steps
            )

        answers = tuple(
            ProbabilisticAnswer(answer_bindings[key], probability)
            for key, probability in sorted(answer_probabilities.items(), key=lambda item: item[0])
        )
        return ProbabilisticEntailmentResult(goal, answers, None, worlds_evaluated, steps)
