"""Interactive REPL for the experimental multi-reasoning engine."""

from __future__ import annotations

import argparse
import cmd
import shlex
import subprocess
import sys
from pathlib import Path
from time import perf_counter
from typing import Optional

from .abduction import AbductionReasoningEngine, render_explanation
from .constrained_entailment import ConstrainedEntailmentEngine
from .constraints import DomainConstraint, NotEqualConstraint
from .entailment import EntailmentEngine
from .induction import InductionStrategyEngine, render_induced_rule
from .knowledge_base import KnowledgeBase
from .multi_engine import ReasoningMultiEngine
from .parser import LogicSyntaxError, MetadataDirective, parse_statement
from .probabilistic_entailment import ProbabilisticEntailmentEngine, ProbabilisticEntailmentResult
from .terms import Atom, render


class LogicEngineREPL(cmd.Cmd):
    intro = "YAPPLA Logic Engine. Type help or ? for commands."
    prompt = "yappla-logic> "

    def __init__(self, use_color: Optional[bool] = None):
        super().__init__()
        self.knowledge_base: Optional[KnowledgeBase] = None
        self.engine: Optional[ReasoningMultiEngine] = None
        self.kb_path: Optional[Path] = None
        self._kb_buffer: Optional[list[str]] = None
        self.active_engine = "simple"
        self.active_induction_engine = "top_down"
        self.active_abduction_engine = "abduction"
        self.use_color = sys.stdout.isatty() if use_color is None else use_color

    def _color(self, text: str, code: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.use_color else text

    def _set_knowledge_base(self, knowledge_base: KnowledgeBase) -> None:
        self.knowledge_base = knowledge_base
        self.engine = self._engine_registry_for(knowledge_base)

    @staticmethod
    def _engine_registry_for(knowledge_base: KnowledgeBase) -> ReasoningMultiEngine:
        return ReasoningMultiEngine(
            [
                EntailmentEngine(knowledge_base),
                ConstrainedEntailmentEngine(knowledge_base),
                ProbabilisticEntailmentEngine(knowledge_base),
                *[
                    InductionStrategyEngine(knowledge_base, name)
                    for name in ("top_down", "bottom_up", "inverse_entailment")
                ],
                AbductionReasoningEngine(knowledge_base),
            ]
        )

    def do_load_kb(self, arg: str) -> bool:
        """load_kb <file.logic.txt>: Replace the current knowledge base from a file."""
        if self._kb_buffer is not None:
            self._error("Cannot load a KB while collecting clauses; use end_kb first.")
            return False
        try:
            parts = shlex.split(arg)
        except ValueError as exc:
            self._error(f"Invalid path: {exc}")
            return False
        if len(parts) != 1:
            self._error("Usage: load_kb <file.logic.txt>")
            return False
        path = Path(parts[0]).expanduser().resolve()
        try:
            knowledge_base = KnowledgeBase.from_file(path)
        except (OSError, LogicSyntaxError) as exc:
            self._error(f"Could not load KB: {exc}")
            return False
        self._set_knowledge_base(knowledge_base)
        self.kb_path = path
        metadata_count = len(knowledge_base.metadata)
        statement_count = f"{len(knowledge_base)} clauses"
        if metadata_count:
            statement_count += f", {metadata_count} metadata declarations"
        print(
            self._color("Loaded ", "92")
            + f"{path.name}: {statement_count}; "
            + f"entailment engines: {', '.join(self.engine.engines_for('entailment'))}"
        )
        self._show_kb_documentation()
        return False

    def do_kb(self, arg: str) -> bool:
        """kb <fact-or-rule.>: Add one fact or rule to the current knowledge base."""
        source = arg.strip()
        if not source:
            self._error("Usage: kb <fact-or-rule.>")
            return False
        if self._kb_buffer is not None:
            self._error("Cannot add a single clause while collecting a KB; use end_kb first.")
            return False
        try:
            entry = parse_statement(source)
        except LogicSyntaxError as exc:
            self._error(f"Could not add clause: {exc}")
            return False
        if self.knowledge_base is None:
            self._set_knowledge_base(KnowledgeBase())
        self.knowledge_base.add(entry)
        if isinstance(entry, MetadataDirective):
            print(f"Added metadata: {self._render_metadata(entry)}")
        else:
            print(f"Added clause: {self._render_clause(entry)}")
        return False

    def do_begin_kb(self, arg: str) -> bool:
        """begin_kb: Start collecting clauses until end_kb."""
        if self._kb_buffer is not None:
            self._error("Already collecting a KB; use end_kb first.")
            return False
        self._kb_buffer = []
        if self.knowledge_base is None:
            self._set_knowledge_base(KnowledgeBase())
        print("Enter one fact or rule per line; use end_kb to finish.")
        return False

    def do_end_kb(self, arg: str) -> bool:
        """end_kb: Parse and add the clauses collected since begin_kb."""
        if self._kb_buffer is None:
            self._error("No KB collection is active; use begin_kb first.")
            return False
        source = "\n".join(self._kb_buffer)
        self._kb_buffer = None
        try:
            additions = KnowledgeBase.from_text(source)
        except LogicSyntaxError as exc:
            self._error(f"Could not add collected KB: {exc}")
            return False
        for entry in additions.iter_statements():
            self.knowledge_base.add(entry)
        summary = f"Added {len(additions)} clause(s)"
        if additions.metadata:
            summary += f" and {len(additions.metadata)} metadata declaration(s)"
        print(summary + ".")
        return False

    def onecmd(self, line: str) -> bool:
        if self._kb_buffer is not None:
            if line.strip() == "end_kb":
                return self.do_end_kb("")
            if line.strip():
                self._kb_buffer.append(line)
            return False
        if line.startswith("!"):
            return self.do_shell(line[1:].strip())
        if "--help" in line.split():
            command = line.split()[0]
            method = getattr(self, f"do_{command}", None)
            help_text = getattr(method, "__doc__", None) if method else None
            print(help_text.strip() if help_text else f"No help available for {command}.")
            return False
        return super().onecmd(line)

    @staticmethod
    def _render_clause(clause) -> str:
        head = render(clause.head)
        if clause.body:
            body = ", ".join(LogicEngineREPL._render_goal(goal) for goal in clause.body)
            clause_text = f"{head} :- {body}."
        else:
            clause_text = f"{head}."
        if clause.probability is not None:
            clause_text = f"{format(clause.probability, 'f')}::{clause_text}"
        return clause_text

    @staticmethod
    def _render_goal(goal) -> str:
        if isinstance(goal, DomainConstraint):
            values = ", ".join(sorted(render(value) for value in goal.values))
            return f"{render(goal.variable)} in {{{values}}}"
        if isinstance(goal, NotEqualConstraint):
            return f"{render(goal.left)} != {render(goal.right)}"
        return render(goal)

    def do_show_kb(self, arg: str) -> bool:
        """show_kb: Display all facts and rules in the current knowledge base."""
        if self.knowledge_base is None:
            print("Knowledge base is empty.")
            return False
        self._show_kb_documentation()
        if not len(self.knowledge_base) and not self.knowledge_base.metadata:
            print("Knowledge base is empty.")
            return False
        if self.knowledge_base.metadata:
            print(self._color("Metadata:", "96"))
            for directive in self.knowledge_base.metadata:
                print(self._color(f"  {self._render_metadata(directive)}", "93"))
        if len(self.knowledge_base):
            print(self._color("Clauses:", "96"))
        for clause in self.knowledge_base:
            print(self._render_clause(clause))
        return False

    def _show_kb_documentation(self) -> None:
        if self.knowledge_base is None or not self.knowledge_base.documentation:
            return
        print(self._color("KB description:", "96"))
        for line in self.knowledge_base.documentation:
            print(self._color(f"  {line}", "93"))

    @staticmethod
    def _render_metadata(directive: MetadataDirective) -> str:
        arguments = directive.arguments
        if directive.name == "abducible" and len(arguments) == 3:
            predicate, arity, cost = arguments
            return f"@abducible {render(predicate)}/{render(arity)} cost={render(cost)}."
        if directive.name in ("positive", "negative") and len(arguments) == 1:
            return f"@{directive.name} {render(arguments[0])}."
        if directive.name == "mode" and len(arguments) == 2:
            predicate, mode = arguments
            if isinstance(mode, Atom):
                mode_symbols = "".join(
                    {"i": "+", "o": "-", "?": "?"}.get(character, character)
                    for character in mode.value
                )
                return f"@mode {render(predicate)}({','.join(mode_symbols)})."
        if directive.name == "integrity_constraint" and len(arguments) == 1:
            return f"@integrity_constraint {render(arguments[0])}."
        return f"@{directive.name}({', '.join(render(argument) for argument in arguments)})."

    def do_list_engines(self, arg: str) -> bool:
        """list_engines: Show the selected engine and alternatives for each command."""
        engine_registry = self.engine or self._engine_registry_for(KnowledgeBase())
        for command, capability, selected in (
            ("entail", "entailment", self.active_engine),
            ("induce", "induction", self.active_induction_engine),
            ("abduce", "abduction", self.active_abduction_engine),
        ):
            command_label = self._color(command, "96")
            selected_label = self._color(selected, "93")
            print(f"{command_label} uses {capability} (selected: {selected_label}):")
            for name in engine_registry.engines_for(capability):
                details = engine_registry.engine_characteristics(name)
                marker = "*" if name == selected else " "
                print(f"  {marker} {self._color(name, '93')}: {details.description}")
                print(f"      supports: {', '.join(details.supports)}")
            print(f"  Switch with: set_engine {capability} <name|auto>")
        return False

    def do_set_engine(self, arg: str) -> bool:
        """set_engine <capability> <name|auto>: Select a default or auto-detect from the KB."""
        try:
            parts = shlex.split(arg)
        except ValueError as exc:
            self._error(f"Invalid engine selection: {exc}")
            return False
        if len(parts) != 2:
            self._error("Usage: set_engine <capability> <name>")
            return False
        capability, name = parts
        if capability not in ("entailment", "induction", "abduction"):
            self._error("Supported capabilities are entailment, induction, and abduction.")
            return False
        if name == "auto":
            try:
                name = self._auto_engine_name(capability)
            except ValueError as exc:
                self._error(str(exc))
                return False
        engine_registry = self.engine or self._engine_registry_for(KnowledgeBase())
        available = engine_registry.engines_for(capability)
        if not available:
            self._error(f"No registered engines support {capability!r}.")
            return False
        if name not in available:
            self._error(
                f"Unknown engine {name!r} for {capability}. Available: {', '.join(available)}"
            )
            return False
        if capability == "entailment":
            self.active_engine = name
        elif capability == "induction":
            self.active_induction_engine = name
        else:
            self.active_abduction_engine = name
        print(self._color(f"{capability} engine: {name}", "96"))
        return False

    def _auto_engine_name(self, capability: str) -> str:
        if self.knowledge_base is None:
            raise ValueError("Load or create a KB before selecting an engine with 'auto'.")
        if capability == "induction":
            return "top_down"
        if capability == "abduction":
            return "abduction"

        has_constraints = any(
            isinstance(goal, (DomainConstraint, NotEqualConstraint))
            for clause in self.knowledge_base
            for goal in clause.body
        )
        has_probabilistic_clauses = self.knowledge_base.has_probabilistic_clauses
        if has_constraints and has_probabilistic_clauses:
            raise ValueError(
                "Cannot auto-select an entailment engine: this KB combines probabilistic "
                "clauses and finite-domain constraints, which no registered engine supports."
            )
        if has_probabilistic_clauses:
            return "probabilistic"
        if has_constraints:
            return "constrained"
        return "simple"

    def do_engine(self, arg: str) -> bool:
        """engine <name>: Select an entailment engine (legacy shorthand)."""
        name = arg.strip()
        return self.do_set_engine(f"entailment {name}")

    def do_entail(self, arg: str) -> bool:
        """entail [--max-depth N] [--max-answers N] [--max-worlds N] <predicate-goal>."""
        if self.engine is None:
            self._error("Load or create a KB first.")
            return False
        parser = argparse.ArgumentParser(prog="entail", add_help=False)
        parser.add_argument("--max-depth", type=int, default=100)
        parser.add_argument("--max-answers", type=int, default=100)
        parser.add_argument(
            "--max-worlds", type=int, default=ProbabilisticEntailmentEngine.DEFAULT_MAX_WORLDS
        )
        parser.add_argument("--help", action="store_true")
        try:
            options, query_parts = parser.parse_known_args(shlex.split(arg))
        except (ValueError, SystemExit) as exc:
            self._error(f"Invalid entail options: {exc}")
            return False
        if options.help:
            print("entail [--max-depth N] [--max-answers N] [--max-worlds N] " "<predicate-goal>")
            print("Example: entail ancestor(alice, X)")
            return False
        goal = " ".join(query_parts).strip()
        if not goal:
            self._error("Usage: entail [options] <predicate-goal>")
            return False
        started_at = perf_counter()
        try:
            result = self.engine.query(
                goal,
                engine=self.active_engine,
                max_depth=options.max_depth,
                max_answers=options.max_answers,
                **(
                    {"max_worlds": options.max_worlds}
                    if self.active_engine == "probabilistic"
                    else {}
                ),
            )
        except (ValueError, LogicSyntaxError) as exc:
            elapsed_ms = (perf_counter() - started_at) * 1000
            self._error(f"Entailment query failed after {elapsed_ms:.3f} ms: {exc}")
            return False
        elapsed_ms = (perf_counter() - started_at) * 1000
        if isinstance(result, ProbabilisticEntailmentResult):
            if result.probability is not None:
                print(f"P({goal}) = {float(result.probability):.6g}")
            elif not result.answers:
                print("No answers with positive probability.")
            else:
                for answer in result.answers:
                    bindings = ", ".join(
                        f"{name} = {render(value)}" for name, value in answer.bindings.items()
                    )
                    print(f"P = {float(answer.probability):.6g}: {bindings}")
            print(
                f"Evaluated {result.worlds_evaluated} possible worlds; "
                f"{result.steps} resolution steps; elapsed {elapsed_ms:.3f} ms"
            )
            return False
        if not result.answers:
            print(self._color("false.", "91"))
        else:
            for answer in result.answers:
                if not answer:
                    print(self._color("true.", "92"))
                else:
                    bindings = ", ".join(
                        f"{name} = {render(value)}" for name, value in answer.items()
                    )
                    print(self._color(bindings, "92"))
        print(
            f"{result.steps} resolution steps"
            + (" (depth/answer limit reached)" if result.truncated else "")
            + f"; elapsed {elapsed_ms:.3f} ms"
        )
        if result.residual_constraints:
            print("Residual constraints: " + ", ".join(result.residual_constraints))
        return False

    def do_induce(self, arg: str) -> bool:
        """induce [options] <predicate>: Induce rules from positive/negative KB examples."""
        if self.engine is None:
            self._error("Load or create a KB first.")
            return False
        parser = argparse.ArgumentParser(prog="induce", add_help=False)
        parser.add_argument("--max-body-length", type=int, default=5)
        parser.add_argument("--max-bottom-depth", type=int, default=2)
        parser.add_argument("--help", action="store_true")
        try:
            options, target_parts = parser.parse_known_args(shlex.split(arg))
        except (ValueError, SystemExit) as exc:
            self._error(f"Invalid induction options: {exc}")
            return False
        if options.help:
            print("induce [--max-body-length N] [--max-bottom-depth N] <predicate>")
            print("Example: induce grandparent")
            return False
        if len(target_parts) != 1:
            self._error("Usage: induce [options] <predicate>")
            return False
        target = target_parts[0]
        started_at = perf_counter()
        try:
            rules = self.engine.induce(
                target,
                engine=self.active_induction_engine,
                max_body_length=options.max_body_length,
                max_bottom_depth=options.max_bottom_depth,
            )
        except (ValueError, LogicSyntaxError) as exc:
            elapsed_ms = (perf_counter() - started_at) * 1000
            self._error(f"Induction failed after {elapsed_ms:.3f} ms: {exc}")
            return False
        elapsed_ms = (perf_counter() - started_at) * 1000
        print(f"Induction: {len(rules)} rule(s); elapsed {elapsed_ms:.3f} ms")
        if not rules:
            print("No rules induced.")
        else:
            for rule in rules:
                print(render_induced_rule(rule))
        return False

    def do_abduce(self, arg: str) -> bool:
        """abduce [options] <observation>[, <observation> ...]: Find explanations."""
        if self.engine is None:
            self._error("Load or create a KB first.")
            return False
        parser = argparse.ArgumentParser(prog="abduce", add_help=False)
        parser.add_argument(
            "--strategy",
            choices=("greedy_coverage", "branch_and_bound", "beam_search"),
            default="branch_and_bound",
        )
        parser.add_argument("--max-size", type=int, default=10)
        parser.add_argument("--beam-width", type=int, default=5)
        parser.add_argument("--help", action="store_true")
        try:
            options, observation_parts = parser.parse_known_args(shlex.split(arg))
        except (ValueError, SystemExit) as exc:
            self._error(f"Invalid abduction options: {exc}")
            return False
        if options.help:
            print(
                "abduce [--strategy greedy_coverage|branch_and_bound|beam_search] "
                "[--max-size N] [--beam-width N] <observation>[, ...]"
            )
            print("Example: abduce no_display(laptop1), no_boot(laptop1)")
            return False
        observation_text = " ".join(observation_parts).strip()
        if not observation_text:
            self._error("Usage: abduce [options] <observation>[, ...]")
            return False
        started_at = perf_counter()
        try:
            explanations = self.engine.abduce(
                observation_text,
                engine=self.active_abduction_engine,
                strategy=options.strategy,
                max_size=options.max_size,
                beam_width=options.beam_width,
            )
        except (ValueError, LogicSyntaxError) as exc:
            elapsed_ms = (perf_counter() - started_at) * 1000
            self._error(f"Abduction failed after {elapsed_ms:.3f} ms: {exc}")
            return False
        elapsed_ms = (perf_counter() - started_at) * 1000
        print(f"Abduction: {len(explanations)} explanation(s); elapsed {elapsed_ms:.3f} ms")
        if not explanations:
            print("No explanation found.")
        else:
            for index, explanation in enumerate(explanations, start=1):
                print(f"Explanation {index}: {render_explanation(explanation)}")
        return False

    def do_shell(self, arg: str) -> bool:
        """shell <command> or !<command>: Run a console command."""
        if not arg.strip():
            self._error("Usage: !<command>")
            return False
        try:
            subprocess.run(arg, shell=True, check=False)
        except OSError as exc:
            self._error(f"Could not run command: {exc}")
        return False

    def _error(self, text: str) -> None:
        print(text, file=sys.stderr)

    def do_exit(self, arg: str) -> bool:
        """Exit the REPL."""
        return True

    def do_quit(self, arg: str) -> bool:
        """Exit the REPL."""
        return True

    def do_EOF(self, arg: str) -> bool:
        """Exit the REPL on end-of-file."""
        print()
        return True


MultiReasoningREPL = LogicEngineREPL


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(
        prog="yappla-logic-repl",
        description="Interactive REPL for the experimental multi-reasoning engine.",
    )
    parser.add_argument("--load-kb", metavar="FILE", help="load a .logic.txt file at startup")
    args = parser.parse_args(argv)
    repl = LogicEngineREPL()
    if args.load_kb:
        repl.do_load_kb(args.load_kb)
        if repl.knowledge_base is None:
            return
    repl.cmdloop()


if __name__ == "__main__":
    main()
