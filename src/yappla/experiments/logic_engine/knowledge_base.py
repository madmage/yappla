"""Knowledge-base storage and file loading."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import DefaultDict, Iterable, Iterator, List, Tuple, Union

from .parser import Clause, LogicSyntaxError, MetadataDirective, parse_statement


_LEGACY_METADATA_PREDICATES = {
    "abducible",
    "positive_example",
    "negative_example",
    "mode",
    "integrity_constraint",
}
KnowledgeBaseEntry = Union[Clause, MetadataDirective]


class KnowledgeBase:
    def __init__(self, entries: Iterable[KnowledgeBaseEntry] = ()):
        self._clauses: DefaultDict[Tuple[str, int], List[Clause]] = defaultdict(list)
        self._metadata: List[MetadataDirective] = []
        self.documentation: Tuple[str, ...] = ()
        for entry in entries:
            self.add(entry)

    @classmethod
    def from_text(cls, text: str) -> "KnowledgeBase":
        knowledge_base = cls()
        documentation = []
        for line_number, raw_line in enumerate(text.splitlines(), start=1):
            comment = raw_line.lstrip()
            if comment.startswith("%!"):
                documentation.append(comment[2:].strip())
                continue
            source = raw_line.split("%", 1)[0].strip()
            if not source:
                continue
            if not source.endswith("."):
                raise LogicSyntaxError(f"Line {line_number}: clauses must end with a period.")
            try:
                knowledge_base.add(parse_statement(source))
            except LogicSyntaxError as exc:
                raise LogicSyntaxError(f"Line {line_number}: {exc}") from exc
        knowledge_base.documentation = tuple(documentation)
        return knowledge_base

    @classmethod
    def from_file(cls, path) -> "KnowledgeBase":
        return cls.from_text(Path(path).read_text(encoding="utf-8"))

    def add(self, entry: KnowledgeBaseEntry) -> None:
        if isinstance(entry, MetadataDirective):
            self._metadata.append(entry)
            return
        if entry.head.name in _LEGACY_METADATA_PREDICATES:
            raise ValueError(f"{entry.head.name!r} is reserved for metadata declarations.")
        key = (entry.head.name, len(entry.head.arguments))
        self._clauses[key].append(entry)

    @property
    def metadata(self) -> Tuple[MetadataDirective, ...]:
        return tuple(self._metadata)

    def metadata_for(self, name: str) -> Tuple[MetadataDirective, ...]:
        return tuple(directive for directive in self._metadata if directive.name == name)

    def iter_statements(self) -> Iterator[KnowledgeBaseEntry]:
        yield from self
        yield from self._metadata

    def clauses_for(self, name: str, arity: int) -> Tuple[Clause, ...]:
        return tuple(self._clauses.get((name, arity), ()))

    def __len__(self) -> int:
        return sum(len(clauses) for clauses in self._clauses.values())

    @property
    def has_probabilistic_clauses(self) -> bool:
        return any(clause.probability is not None for clause in self)

    def __iter__(self):
        for clauses in self._clauses.values():
            yield from clauses
