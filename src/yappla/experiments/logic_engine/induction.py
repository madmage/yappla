"""Adapters that expose the experimental induction algorithms to logic-engine KBs."""

from __future__ import annotations

from typing import Dict, List, Tuple, Type, Union

from yappla.experiments.induction.induction11 import (
    Atom as InductionAtom,
    BaseInducer,
    BottomUpInducer,
    InverseEntailmentInducer,
    KnowledgeBase as InductionKnowledgeBase,
    ModeDeclaration,
    RuleTemplate,
    TopDownInducer,
)

from .knowledge_base import KnowledgeBase
from .parser import Clause
from .terms import Atom, Compound, Number, Term, Variable


_STRATEGIES: Dict[str, Type[BaseInducer]] = {
    "top_down": TopDownInducer,
    "bottom_up": BottomUpInducer,
    "inverse_entailment": InverseEntailmentInducer,
}


def _legacy_term(term: Term) -> str:
    if isinstance(term, Variable):
        return term.name
    if isinstance(term, Atom):
        if not term.value or not term.value[0].islower():
            raise ValueError(f"Induction prototype requires lowercase constant atoms: {term!r}")
        return term.value
    if isinstance(term, Number):
        return str(term.value)
    raise ValueError("Induction prototype supports flat terms only; nested terms are unsupported.")


def _legacy_atom(atom: Compound) -> InductionAtom:
    return InductionAtom(atom.name, [_legacy_term(argument) for argument in atom.arguments])


def _convert_clause(clause: Clause) -> Union[InductionAtom, RuleTemplate]:
    head = _legacy_atom(clause.head)
    if not clause.body:
        return head
    if any(not isinstance(goal, Compound) for goal in clause.body):
        raise ValueError("Induction prototype does not support constrained background rules.")
    body = [_legacy_atom(goal) for goal in clause.body]
    return RuleTemplate(head, body)


class InductionStrategyEngine:
    """Adapt one induction11 strategy to the multi-engine capability interface."""

    supports = ("induction",)

    def __init__(self, knowledge_base: KnowledgeBase, name: str):
        if name not in _STRATEGIES:
            raise ValueError(f"Unknown induction strategy {name!r}.")
        self.knowledge_base = knowledge_base
        self.name = name
        self.description = {
            "top_down": "FOIL-style greedy top-down rule refinement.",
            "bottom_up": "GOLEM-style example generalization prototype.",
            "inverse_entailment": "Progol-style bottom-clause construction and beam generalization.",
        }[name]

    def induce(
        self, target: str, *, max_body_length: int = 5, max_bottom_depth: int = 2
    ) -> List[RuleTemplate]:
        if self.knowledge_base.has_probabilistic_clauses:
            raise ValueError("Induction does not support probabilistic clauses.")
        if self.name == "top_down" and max_body_length < 1:
            raise ValueError("max_body_length must be positive.")
        if self.name == "inverse_entailment" and max_bottom_depth < 1:
            raise ValueError("max_bottom_depth must be positive.")
        positives, negatives, modes = self._read_induction_data(target)
        background = self._background_knowledge_base()
        if self.name == "top_down":
            inducer = TopDownInducer(background, modes, max_body_length=max_body_length)
        elif self.name == "inverse_entailment":
            inducer = InverseEntailmentInducer(background, modes, max_bottom_depth=max_bottom_depth)
        else:
            inducer = BottomUpInducer(background, modes)
        return inducer.induce(positives, negatives)

    def _read_induction_data(
        self, target: str
    ) -> Tuple[List[InductionAtom], List[InductionAtom], Dict[str, ModeDeclaration]]:
        positives = self._examples("positive", target)
        negatives = self._examples("negative", target)
        if not positives:
            raise ValueError(f"No @positive examples found for target {target!r}.")
        modes: Dict[str, ModeDeclaration] = {}
        for directive in self.knowledge_base.metadata_for("mode"):
            if len(directive.arguments) != 2:
                raise ValueError("@mode declarations require a predicate and argument modes.")
            predicate, mode = directive.arguments
            if not isinstance(predicate, Atom) or not isinstance(mode, Atom):
                raise ValueError("@mode declarations require a predicate and argument modes.")
            mode_code = mode.value.lower()
            if not mode_code or any(letter not in "io?" for letter in mode_code):
                raise ValueError(
                    f"Invalid @mode value {mode.value!r}; use + (input), - (output), or ?."
                )
            modes[predicate.value] = ModeDeclaration(
                predicate.value,
                ["+" if letter == "i" else "-" if letter == "o" else "?" for letter in mode_code],
            )
        return positives, negatives, modes

    def _examples(self, directive_name: str, target: str) -> List[InductionAtom]:
        examples = []
        declaration = f"@{directive_name}"
        for directive in self.knowledge_base.metadata_for(directive_name):
            if len(directive.arguments) != 1:
                raise ValueError(f"{declaration} examples must contain a target atom.")
            target_atom = directive.arguments[0]
            if not isinstance(target_atom, Compound):
                raise ValueError(f"{declaration} examples must contain a target atom.")
            if any(isinstance(argument, Variable) for argument in target_atom.arguments):
                raise ValueError(f"{declaration} examples must contain ground target atoms.")
            example = _legacy_atom(target_atom)
            if example.predicate == target:
                examples.append(example)
        return examples

    def _background_knowledge_base(self) -> InductionKnowledgeBase:
        background = InductionKnowledgeBase()
        for clause in self.knowledge_base:
            converted = _convert_clause(clause)
            if isinstance(converted, InductionAtom):
                background.add_fact(converted)
            else:
                background.add_rule(converted)
        return background


def render_induced_rule(rule: RuleTemplate) -> str:
    """Render an induction11 rule using the logic KB's ``:-`` syntax."""
    head = f"{rule.head.predicate}({', '.join(rule.head.args)})"
    if not rule.body:
        return head + "."
    body = ", ".join(f"{atom.predicate}({', '.join(atom.args)})" for atom in rule.body)
    return f"{head} :- {body}."
