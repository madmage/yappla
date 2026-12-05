"""Adapters exposing the abduction03 prototype to logic-engine KBs."""

from __future__ import annotations

import math
from typing import List, Sequence, Tuple, Union

from yappla.experiments.abduction.abduction03 import (
    AbductiveReasoner,
    Atom as AbductionAtom,
    EntailmentEngine as AbductionEntailmentEngine,
    Explanation,
    KnowledgeBase as AbductionKnowledgeBase,
    Rule as AbductionRule,
    Term as AbductionTerm,
)

from .knowledge_base import KnowledgeBase
from .parser import Clause, LogicSyntaxError, MetadataDirective, parse_goals
from .terms import Atom, Compound, Number, Term, Variable


_STRATEGIES = {"greedy_coverage", "branch_and_bound", "beam_search"}


def _legacy_term(term: Term) -> AbductionTerm:
    if isinstance(term, Variable):
        return AbductionTerm(term.name)
    if isinstance(term, Atom):
        if not term.value or term.value[0].isupper() or term.value.startswith("_"):
            raise ValueError(f"Abduction prototype cannot represent constant {term.value!r}.")
        return AbductionTerm(term.value)
    if isinstance(term, Number):
        return AbductionTerm(str(term.value))
    raise ValueError("Abduction prototype supports flat terms only; nested terms are unsupported.")


def _legacy_atom(atom: Compound, *, negated: bool = False) -> AbductionAtom:
    return AbductionAtom(
        atom.name, tuple(_legacy_term(argument) for argument in atom.arguments), negated
    )


def _convert_clause(clause: Clause) -> Union[AbductionAtom, AbductionRule]:
    head = _legacy_atom(clause.head)
    if not clause.body:
        if not head.is_ground():
            raise ValueError(f"Abduction background facts must be ground: {head}.")
        return head
    if any(not isinstance(goal, Compound) for goal in clause.body):
        raise ValueError("Abduction prototype does not support constrained rule bodies.")
    body = [_legacy_atom(goal) for goal in clause.body]
    return AbductionRule(head, body)


def _split_observations(text: str) -> List[str]:
    observations = []
    start = 0
    depth = 0
    quote = None
    escaped = False
    for index, character in enumerate(text):
        if quote:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == quote:
                quote = None
            continue
        if character in ("'", '"'):
            quote = character
        elif character == "(":
            depth += 1
        elif character == ")":
            depth -= 1
            if depth < 0:
                raise LogicSyntaxError("Unexpected closing parenthesis in observations.")
        elif character == "," and depth == 0:
            observations.append(text[start:index].strip())
            start = index + 1
    if quote:
        raise LogicSyntaxError("Unterminated quoted value in observations.")
    if depth:
        raise LogicSyntaxError("Unclosed parenthesis in observations.")
    observations.append(text[start:].strip())
    if any(not observation for observation in observations):
        raise LogicSyntaxError("Each observation must be a predicate call.")
    return observations


def parse_observations(text: str) -> Tuple[AbductionAtom, ...]:
    """Parse comma-separated ground observations, including ``not goal``."""
    parsed = []
    for source in _split_observations(text):
        negated = source.startswith("not ")
        if negated:
            source = source[4:].strip()
        goals = parse_goals(source)
        if len(goals) != 1 or not isinstance(goals[0], Compound):
            raise LogicSyntaxError("Observations must be predicate calls.")
        atom = goals[0]
        if any(isinstance(argument, Variable) for argument in atom.arguments):
            raise LogicSyntaxError("Abduction observations must be ground.")
        parsed.append(_legacy_atom(atom, negated=negated))
    return tuple(parsed)


class AbductionReasoningEngine:
    """Adapt abduction03's cost-based strategies to the multi-engine facade."""

    name = "abduction"
    supports = ("abduction",)
    description = (
        "Cost-ranked explanations using greedy coverage, branch-and-bound, " "or beam search."
    )

    def __init__(self, knowledge_base: KnowledgeBase):
        self.knowledge_base = knowledge_base

    def abduce(
        self,
        observations: Union[Sequence[AbductionAtom], str],
        *,
        strategy: str = "branch_and_bound",
        max_size: int = 10,
        beam_width: int = 5,
    ) -> List[Explanation]:
        if self.knowledge_base.has_probabilistic_clauses:
            raise ValueError("Abduction does not support probabilistic clauses.")
        if strategy not in _STRATEGIES:
            raise ValueError(
                f"Unknown abduction strategy {strategy!r}. "
                f"Choose from: {', '.join(sorted(_STRATEGIES))}."
            )
        if max_size < 1:
            raise ValueError("max_size must be positive.")
        if beam_width < 1:
            raise ValueError("beam_width must be positive.")
        parsed_observations = (
            parse_observations(observations)
            if isinstance(observations, str)
            else tuple(observations)
        )
        if not parsed_observations:
            raise ValueError("At least one observation is required.")

        abductive_kb = AbductionKnowledgeBase()
        abducer = AbductiveReasoner(abductive_kb, AbductionEntailmentEngine())
        self._populate(abductive_kb, abducer)
        return abducer.abduce(
            list(parsed_observations), strategy=strategy, max_size=max_size, beam_width=beam_width
        )

    def _populate(self, abductive_kb: AbductionKnowledgeBase, abducer: AbductiveReasoner) -> None:
        for directive in self.knowledge_base.metadata_for("abducible"):
            self._declare_abducible(directive, abducer)
        for directive in self.knowledge_base.metadata_for("integrity_constraint"):
            self._add_integrity_constraint(directive, abductive_kb)
        for clause in self.knowledge_base:
            converted = _convert_clause(clause)
            if isinstance(converted, AbductionAtom):
                abductive_kb.add_fact(converted)
            else:
                abductive_kb.add_rule(converted)

    @staticmethod
    def _declare_abducible(directive: MetadataDirective, abducer: AbductiveReasoner) -> None:
        if len(directive.arguments) != 3:
            raise ValueError("Abducible declarations use @abducible predicate/arity cost=number.")
        predicate, arity, cost = directive.arguments
        if (
            not isinstance(predicate, Atom)
            or not isinstance(arity, Number)
            or not isinstance(cost, Number)
        ):
            raise ValueError(
                "Abducible declarations require an atom name and numeric arity and cost."
            )
        if not isinstance(arity.value, int) or arity.value < 0:
            raise ValueError("Abducible arity must be a non-negative integer.")
        if not math.isfinite(cost.value) or cost.value < 0:
            raise ValueError("Abducible cost must be finite and non-negative.")
        abducer.declare_abducible(predicate.value, arity.value, float(cost.value))

    @staticmethod
    def _add_integrity_constraint(
        directive: MetadataDirective, abductive_kb: AbductionKnowledgeBase
    ) -> None:
        if len(directive.arguments) != 1:
            raise ValueError("Integrity constraints use @integrity_constraint predicate(...).")
        goal = directive.arguments[0]
        if not isinstance(goal, Compound):
            raise ValueError("Integrity constraints must wrap a predicate call.")
        abductive_kb.add_constraint(_legacy_atom(goal))


def render_explanation(explanation: Explanation) -> str:
    """Format an abductive explanation for display in the logic REPL."""
    hypotheses = ", ".join(sorted(map(str, explanation.hypotheses))) or "<none>"
    covered = ", ".join(sorted(map(str, explanation.covered_observations))) or "<none>"
    return (
        f"hypotheses: {{{hypotheses}}}; "
        f"coverage: {len(explanation.covered_observations)}; "
        f"cost: {explanation.cost:g}; "
        f"explains: {covered}"
    )
