"""Parser for simple Prolog-style terms, facts, rules, and queries."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Dict, List, Optional, Tuple, Union

from .constraints import Constraint, DomainConstraint, NotEqualConstraint
from .terms import Atom, Compound, Number, Term, Variable


_TOKEN = re.compile(
    r"\s*(?:(::)|(:-)|(!=)|(\.\.)|(-?\d+(?:\.\d+)?)|([(),.{}@=/+?-])|"
    r"('(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\")|"
    r"([A-Za-z_][A-Za-z0-9_]*))"
)


class LogicSyntaxError(ValueError):
    """Raised when a logic expression cannot be parsed."""


@dataclass(frozen=True)
class Clause:
    head: Compound
    body: Tuple["Goal", ...] = ()
    probability: Optional[Decimal] = None


@dataclass(frozen=True)
class MetadataDirective:
    name: str
    arguments: Tuple[Term, ...]


Goal = Union[Compound, Constraint]


def _tokens(text: str) -> List[str]:
    result = []
    position = 0
    while position < len(text):
        if text[position:].strip() == "":
            break
        match = _TOKEN.match(text, position)
        if not match:
            raise LogicSyntaxError(f"Unexpected input near {text[position:position + 20]!r}")
        result.append(next(group for group in match.groups() if group is not None))
        position = match.end()
    return result


class _Parser:
    def __init__(self, tokens: List[str]):
        self.tokens = tokens
        self.index = 0
        self.variables: Dict[str, Variable] = {}

    def peek(self) -> Optional[str]:
        return self.tokens[self.index] if self.index < len(self.tokens) else None

    def take(self, expected: Optional[str] = None) -> str:
        token = self.peek()
        if token is None:
            raise LogicSyntaxError(f"Expected {expected or 'a term'}, reached end of input")
        if expected is not None and token != expected:
            raise LogicSyntaxError(f"Expected {expected!r}, got {token!r}")
        self.index += 1
        return token

    def parse_term(self) -> Term:
        token = self.take()
        if token[0] in ("'", '"'):
            value = bytes(token[1:-1], "utf-8").decode("unicode_escape")
            return Atom(value)
        if re.fullmatch(r"-?\d+(?:\.\d+)?", token):
            return Number(float(token) if "." in token else int(token))
        if token[0].isupper() or token.startswith("_"):
            if token == "_":
                return Variable.create("_")
            if token not in self.variables:
                self.variables[token] = Variable.create(token)
            return self.variables[token]
        if self.peek() == "(":
            self.take("(")
            arguments = []
            if self.peek() != ")":
                arguments.append(self.parse_term())
                while self.peek() == ",":
                    self.take(",")
                    arguments.append(self.parse_term())
            self.take(")")
            return Compound(token, tuple(arguments))
        return Atom(token)

    def parse_call(self) -> Compound:
        term = self.parse_term()
        if isinstance(term, Atom):
            return Compound(term.value, ())
        if isinstance(term, Compound):
            return term
        raise LogicSyntaxError("A goal must be a predicate call.")

    def parse_goal(self) -> Goal:
        term = self.parse_term()
        if self.peek() == "in":
            self.take("in")
            values = set()
            if self.peek() == "{":
                self.take("{")
                if self.peek() != "}":
                    values.add(self.parse_term())
                    while self.peek() == ",":
                        self.take(",")
                        values.add(self.parse_term())
                self.take("}")
            else:
                start = self.parse_term()
                if self.peek() != ".." or not isinstance(start, Number):
                    raise LogicSyntaxError("Expected a finite set or numeric range after 'in'.")
                self.take("..")
                end = self.parse_term()
                if (
                    not isinstance(end, Number)
                    or not isinstance(start.value, int)
                    or not isinstance(end.value, int)
                ):
                    raise LogicSyntaxError("Range bounds must be integers.")
                if end.value < start.value:
                    raise LogicSyntaxError("Range end must be greater than or equal to its start.")
                values.update(Number(value) for value in range(start.value, end.value + 1))
            if not isinstance(term, Variable):
                raise LogicSyntaxError("The left side of a domain constraint must be a variable.")
            if any(isinstance(value, (Variable, Compound)) for value in values):
                raise LogicSyntaxError("Domain values must be ground atoms or numbers.")
            return DomainConstraint(term, frozenset(values))
        if self.peek() == "!=":
            self.take("!=")
            right = self.parse_term()
            return NotEqualConstraint(term, right)
        if isinstance(term, Compound):
            return term
        if isinstance(term, Atom):
            return Compound(term.value, ())
        raise LogicSyntaxError("A goal must be a predicate call or constraint.")


def parse_clause(text: str) -> Clause:
    statement = parse_statement(text)
    if not isinstance(statement, Clause):
        raise LogicSyntaxError("Metadata declarations are not logic clauses.")
    return statement


def parse_statement(text: str) -> Union[Clause, MetadataDirective]:
    parser = _Parser(_tokens(text.strip().rstrip(".")))
    if parser.peek() == "@":
        return _parse_metadata_directive(parser)
    clause = _parse_logic_clause(parser)
    return _legacy_metadata_directive(clause)


def _parse_logic_clause(parser: _Parser) -> Clause:
    probability = None
    if len(parser.tokens) > 1 and parser.tokens[1] == "::":
        raw_probability = parser.take()
        parser.take("::")
        try:
            probability = Decimal(raw_probability)
        except InvalidOperation as exc:
            raise LogicSyntaxError("Clause probability must be a decimal number.") from exc
        if not probability.is_finite() or not Decimal(0) <= probability <= Decimal(1):
            raise LogicSyntaxError("Clause probability must be between 0 and 1.")
    head = parser.parse_call()
    body = []
    if parser.peek() == ":-":
        parser.take(":-")
        body.append(parser.parse_goal())
        while parser.peek() == ",":
            parser.take(",")
            body.append(parser.parse_goal())
    if parser.peek() is not None:
        raise LogicSyntaxError(f"Unexpected token {parser.peek()!r}")
    return Clause(head, tuple(body), probability)


def _legacy_metadata_directive(clause: Clause) -> Union[Clause, MetadataDirective]:
    name = {
        "abducible": "abducible",
        "positive_example": "positive",
        "negative_example": "negative",
        "mode": "mode",
        "integrity_constraint": "integrity_constraint",
    }.get(clause.head.name)
    if name is None:
        return clause
    if clause.body or clause.probability is not None:
        raise LogicSyntaxError("Metadata declarations must be unweighted facts.")
    arguments = clause.head.arguments
    if name in ("positive", "negative") and len(arguments) == 1:
        arguments = (arguments[0],)
    return MetadataDirective(name, arguments)


def _parse_metadata_directive(parser: _Parser) -> MetadataDirective:
    parser.take("@")
    directive = parser.take()
    if directive == "abducible":
        predicate = parser.take()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", predicate):
            raise LogicSyntaxError("Abducible declarations require a predicate name.")
        parser.take("/")
        arity = parser.parse_term()
        parser.take("cost")
        parser.take("=")
        cost = parser.parse_term()
        if not isinstance(arity, Number) or not isinstance(cost, Number):
            raise LogicSyntaxError("Abducible arity and cost must be numbers.")
        arguments = (Atom(predicate), arity, cost)
    elif directive in ("positive", "negative"):
        target = parser.parse_call()
        arguments = (target,)
    elif directive == "mode":
        predicate = parser.take()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", predicate):
            raise LogicSyntaxError("Mode declarations require a predicate name.")
        parser.take("(")
        modes = []
        if parser.peek() != ")":
            while True:
                mode = parser.take()
                if mode not in ("+", "-", "?"):
                    raise LogicSyntaxError("Mode arguments must be '+', '-', or '?'.")
                modes.append(mode)
                if parser.peek() != ",":
                    break
                parser.take(",")
        parser.take(")")
        if not modes:
            raise LogicSyntaxError("Mode declarations require at least one argument mode.")
        mode_code = "".join({"+": "i", "-": "o", "?": "?"}[mode] for mode in modes)
        arguments = (Atom(predicate), Atom(mode_code))
    elif directive == "integrity_constraint":
        arguments = (parser.parse_call(),)
    else:
        raise LogicSyntaxError(f"Unknown metadata directive @{directive}.")
    if parser.peek() is not None:
        raise LogicSyntaxError(f"Unexpected token {parser.peek()!r}")
    return MetadataDirective(directive, arguments)


def parse_goals(text: str) -> Tuple[Goal, ...]:
    parser = _Parser(_tokens(text.strip().rstrip(".")))
    goals = [parser.parse_goal()]
    while parser.peek() == ",":
        parser.take(",")
        goals.append(parser.parse_goal())
    if parser.peek() is not None:
        raise LogicSyntaxError(f"Unexpected token {parser.peek()!r}")
    return tuple(goals)


def variables_in(goals: Tuple[Goal, ...]) -> Tuple[Variable, ...]:
    found = {}

    def visit(term: Term) -> None:
        if isinstance(term, Variable) and term.name != "_":
            found.setdefault(term, None)
        elif isinstance(term, Compound):
            for argument in term.arguments:
                visit(argument)
        elif isinstance(term, DomainConstraint):
            visit(term.variable)
        elif isinstance(term, NotEqualConstraint):
            visit(term.left)
            visit(term.right)

    for goal in goals:
        visit(goal)
    return tuple(found)
