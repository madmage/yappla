"""Small multi-reasoner facade with explicit sub-engine registration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple


@dataclass(frozen=True)
class EngineCharacteristics:
    name: str
    supports: Tuple[str, ...]
    description: str


class ReasoningMultiEngine:
    """Route requests to registered reasoning sub-engines.

    Engines are explicitly registered by the caller and expose one or more
    capability-specific methods such as ``query``, ``induce``, or ``abduce``.
    """

    def __init__(self, engines: Optional[Iterable[object]] = None):
        self._engines: Dict[str, object] = {}
        for engine in engines or ():
            self.register(engine)

    def register(self, engine: object, name: Optional[str] = None) -> None:
        engine_name = name or getattr(engine, "name", None)
        if (
            not isinstance(engine_name, str)
            or not engine_name
            or not any(
                callable(getattr(engine, method, None)) for method in ("query", "induce", "abduce")
            )
        ):
            raise TypeError("A reasoning engine must have a name and a capability method.")
        self._engines[engine_name] = engine

    @property
    def available_engines(self) -> List[str]:
        return sorted(self._engines)

    def engines_for(self, capability: str) -> List[str]:
        return sorted(
            name
            for name, engine in self._engines.items()
            if capability in getattr(engine, "supports", ())
        )

    def engine_characteristics(self, name: str) -> EngineCharacteristics:
        try:
            engine = self._engines[name]
        except KeyError as exc:
            raise ValueError(f"Reasoning engine {name!r} is not registered.") from exc
        return EngineCharacteristics(
            name, tuple(getattr(engine, "supports", ())), getattr(engine, "description", "")
        )

    def query(self, goal: str, *, engine: str = "simple", **options):
        if engine == "entailment" and "simple" in self._engines:
            engine = "simple"
        try:
            selected = self._engines[engine]
        except KeyError as exc:
            names = ", ".join(self.available_engines) or "<none>"
            raise ValueError(
                f"Reasoning engine {engine!r} is not available. Registered: {names}."
            ) from exc
        query = getattr(selected, "query", None)
        if not callable(query):
            raise ValueError(f"Reasoning engine {engine!r} does not support entailment queries.")
        return query(goal, **options)

    def induce(self, target: str, *, engine: str, **options: Any):
        try:
            selected = self._engines[engine]
        except KeyError as exc:
            names = ", ".join(self.engines_for("induction")) or "<none>"
            raise ValueError(
                f"Induction engine {engine!r} is not available. Registered: {names}."
            ) from exc
        induce = getattr(selected, "induce", None)
        if not callable(induce) or "induction" not in getattr(selected, "supports", ()):
            raise ValueError(f"Reasoning engine {engine!r} does not support induction.")
        return induce(target, **options)

    def abduce(self, observations, *, engine: str = "abduction", **options: Any):
        try:
            selected = self._engines[engine]
        except KeyError as exc:
            names = ", ".join(self.engines_for("abduction")) or "<none>"
            raise ValueError(
                f"Abduction engine {engine!r} is not available. Registered: {names}."
            ) from exc
        abduce = getattr(selected, "abduce", None)
        if not callable(abduce) or "abduction" not in getattr(selected, "supports", ()):
            raise ValueError(f"Reasoning engine {engine!r} does not support abduction.")
        return abduce(observations, **options)
