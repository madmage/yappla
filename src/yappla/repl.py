"""Interactive command-line REPL for YAPPLA planners."""

from __future__ import annotations

import argparse
import cmd
import os
import shlex
import subprocess
import sys
from pathlib import Path
from time import perf_counter
from typing import Any, Optional

import yaml

from .durative_action_spec import DurativeActionSpec
from .plan import PlannerOutcome
from .planning_domain import PlanningDomain
from .planner import Planner
from .probabilistic_planner import ProbabilisticPlanner
from .state import State
from .temporal_planner import TemporalPlanner


class YapplaRepl(cmd.Cmd):
    intro = "YAPPLA planning REPL. Type help or ? for commands."
    prompt = "yappla> "

    def __init__(self, use_color: Optional[bool] = None):
        super().__init__()
        self.domain: Optional[PlanningDomain] = None
        self.goal: Optional[str] = None
        self.goal_name: Optional[str] = None
        self.states: dict[str, dict] = {}
        self.goals: dict[str, str] = {}
        self.current_state_name: Optional[str] = None
        self.initial_state = None
        self.planner: Optional[Planner] = None
        self.domain_path: Optional[Path] = None
        self.domain_description: Optional[str] = None
        self.use_color = sys.stdout.isatty() if use_color is None else use_color

    def color(self, text: str, code: str) -> str:
        if not self.use_color:
            return text
        return f"\033[{code}m{text}\033[0m"

    def bold(self, text: str) -> str:
        return self.color(text, "1")

    def cyan(self, text: str) -> str:
        return self.color(text, "96")

    def green(self, text: str) -> str:
        return self.color(text, "92")

    def yellow(self, text: str) -> str:
        return self.color(text, "93")

    def red(self, text: str) -> str:
        return self.color(text, "91")

    def emptyline(self) -> bool:
        return False

    def default(self, line: str) -> bool:
        if not line.startswith("!") and " " not in line:
            self.write_error(f"Unknown command: {line}")
            self.write("Type 'help' to list commands.")
            return False
        if line.startswith("!"):
            self.shell(line[1:].strip())
        return False

    def write(self, text: str = "") -> None:
        print(text)

    def write_error(self, text: str = "") -> None:
        print(text, file=sys.stderr)

    def do_load_domain(self, arg: str) -> bool:
        """load_domain <yaml-file>: Load a YADD(L) or MAGDDL YAML domain."""
        path_text = arg.strip()
        if not path_text:
            self.write_error("Usage: load_domain <yaml-file>")
            return False

        path = Path(os.path.expandvars(os.path.expanduser(path_text))).resolve()
        if not path.is_file():
            self.write_error(f"Domain file not found: {path}")
            return False

        try:
            definition = yaml.safe_load(path.read_text())
            normalized = self._normalize_domain(definition)
            domain_definition = definition.get("domain", definition)
            description = domain_definition.get("description", definition.get("description"))
            if description is not None and not isinstance(description, str):
                raise ValueError("Domain 'description' must be a string")
            domain = PlanningDomain()
            domain.load_from_dict(normalized)
        except Exception as exc:
            self.write_error(f"Could not load domain: {exc}")
            return False

        self.domain = domain
        self.domain_path = path
        self.domain_description = description.strip() if description else None
        self.goal = None
        self.goal_name = None
        self.current_state_name = None
        self.initial_state = None
        self.states = self._normalize_states(definition)
        self.goals = self._normalize_goals(definition)

        has_probabilistic_outcomes = any(
            isinstance(effect, dict) and "%" in effect
            for action in domain.actions.values()
            for effect in (
                action.effects
                if hasattr(action, "effects")
                else [
                    effect
                    for effects in getattr(action, "_effects", {}).values()
                    for effect in (effects or [])
                ]
            )
        )
        if domain.contains_action_specs() and has_probabilistic_outcomes:
            self.write_error(
                "A domain cannot currently combine durative and probabilistic actions."
            )
            self.domain = None
            self.planner = None
            self.domain_path = None
            return False
        if domain.contains_action_specs():
            self.planner = TemporalPlanner()
            planner_name = "TemporalPlanner"
        elif has_probabilistic_outcomes:
            self.planner = ProbabilisticPlanner()
            planner_name = "ProbabilisticPlanner"
        else:
            self.planner = Planner()
            planner_name = "Planner"
        self.planner.set_domain(domain)

        problem = definition.get("problem", {}) if isinstance(definition, dict) else {}
        goals = problem.get("goals", []) if isinstance(problem, dict) else []
        if len(goals) == 1 and isinstance(goals[0], dict) and goals[0].get("goal"):
            self.goal = str(goals[0]["goal"]).strip()
            self.planner.set_goal(self.goal)

        self.write(
            self.green("Loaded domain ")
            + self.bold(path.name)
            + f" ({len(domain.variables)} variables, "
            + f"{len(domain.actions)} actions, {planner_name})"
        )
        return False

    def _normalize_domain(self, definition: Any) -> dict:
        if not isinstance(definition, dict):
            raise ValueError("YAML document must contain a mapping")

        domain = definition.get("domain", definition)
        if not isinstance(domain, dict):
            raise ValueError("The 'domain' entry must contain a mapping")

        actions = domain.get("actions", {}) or {}
        variables = domain.get("variables", {}) or {}
        if not isinstance(actions, dict) or not isinstance(variables, dict):
            raise ValueError("Domain 'actions' and 'variables' must be mappings")

        normalized_actions = {}
        for name, raw_action in actions.items():
            if not isinstance(raw_action, dict):
                raise ValueError(f"Action '{name}' must contain a mapping")
            action = dict(raw_action)

            if action.get("durative") is True:
                action["type"] = "durative"
                action.pop("durative", None)
            elif "conditions" in action or ("effects" in action and "preconditions" not in action):
                conditions = action.pop("conditions", {}) or {}
                effects = action.pop("effects", {}) or {}
                if isinstance(conditions, dict) and not any(str(key).startswith("to_") for key in conditions):
                    conditions = {"to_start": conditions.get("to_start", conditions.get("start", ""))}
                if isinstance(effects, dict) and not any(str(key).startswith("on_") for key in effects):
                    success = effects.get("on_success", effects.get("success", effects.get("end", {})))
                    finally_effect = effects.get("finally", {}) or {}
                    if finally_effect:
                        success = {**(success or {}), **finally_effect}
                    effects = {"on_success": success} if success else {}

                if action.get("durative") is False:
                    action.pop("durative", None)
                    action["preconditions"] = (
                        conditions.get("to_start", "") if isinstance(conditions, dict) else ""
                    )
                    action["effects"] = (
                        effects.get("on_success", {}) if isinstance(effects, dict) else {}
                    )
                else:
                    action["type"] = "durative"
                    action["conditions"] = conditions
                    action["effects"] = effects
            normalized_actions[name] = action

        normalized_variables = {}
        if variables and all(isinstance(value, dict) for value in variables.values()):
            all_grouped = all("initial_value" not in value and "possible_values" not in value and "values" not in value
                              for value in variables.values())
            if all_grouped:
                for group_name, group in variables.items():
                    if not isinstance(group, dict):
                        continue
                    for name, raw_variable in group.items():
                        normalized_variables.update(
                            {name: self._normalize_variable(raw_variable)}
                        )
            else:
                for name, raw_variable in variables.items():
                    normalized_variables[name] = self._normalize_variable(raw_variable)
        else:
            raise ValueError("Domain 'variables' must be a mapping")

        return {"domain": {"actions": normalized_actions, "variables": normalized_variables}}

    def _normalize_variable(self, raw_variable: Any) -> dict:
        if isinstance(raw_variable, dict):
            variable = dict(raw_variable)
            variable.pop("type", None)
            if "initial_value" not in variable and "initial" in variable:
                variable["initial_value"] = variable.pop("initial")
            if "values" in variable and "possible_values" not in variable:
                variable["possible_values"] = variable.pop("values")
            return variable
        if isinstance(raw_variable, list):
            return {"initial_value": "unknown", "possible_values": []}
        return {"initial_value": raw_variable, "possible_values": []}

    def _normalize_states(self, definition: Any) -> dict[str, dict]:
        raw_states = definition.get("states", {}) if isinstance(definition, dict) else {}
        if not isinstance(raw_states, dict):
            return {}
        return {
            str(name): dict(values)
            for name, values in raw_states.items()
            if isinstance(values, dict)
        }

    def _normalize_goals(self, definition: Any) -> dict[str, str]:
        raw_goals = definition.get("goals", {}) if isinstance(definition, dict) else {}
        if not isinstance(raw_goals, dict):
            return {}
        result = {}
        for name, value in raw_goals.items():
            if isinstance(value, str):
                result[str(name)] = value
            elif isinstance(value, dict):
                expression = value.get("expression", value.get("goal"))
                if expression:
                    result[str(name)] = str(expression)
        return result

    def do_set_goal(self, arg: str) -> bool:
        """set_goal <goal-expression>: Set the goal expression."""
        goal = arg.strip()
        if not goal:
            self.write_error("Usage: set_goal <goal-expression>")
            return False
        if self.planner is None:
            self.write_error("Load a domain first.")
            return False
        if goal in self.goals:
            self.goal_name = goal
            expression = self.goals[goal]
        else:
            self.goal_name = None
            expression = goal
        self.goal = expression
        self.planner.set_goal(expression)
        label = f"{goal}: " if self.goal_name else ""
        self.write(self.green("Goal: ") + self.cyan(label + expression))
        return False

    def do_set_state(self, arg: str) -> bool:
        """set_state <state-name>: Select a named starting state."""
        name = arg.strip()
        if not name:
            self.write_error("Usage: set_state <state-name>")
            return False
        if self.domain is None:
            self.write_error("Load a domain first.")
            return False
        if name not in self.states:
            available = ", ".join(sorted(self.states)) or "<none>"
            self.write_error(f"Unknown state '{name}'. Available states: {available}")
            return False

        base = dict(self.domain.get_initial_state())
        base.update(self.states[name])
        self.initial_state = State(base)
        self.current_state_name = name
        self.write(self.green("State: ") + self.cyan(name))
        return False

    def do_set(self, arg: str) -> bool:
        """set <variable> <value>: Set one variable in the current starting state."""
        try:
            parts = shlex.split(arg)
        except ValueError as exc:
            self.write_error(f"Invalid set command: {exc}")
            return False
        if len(parts) < 2:
            self.write_error('Usage: set <variable> <value> (quote values containing spaces)')
            return False
        if self.domain is None:
            self.write_error("Load a domain first.")
            return False

        variable_name, raw_value = parts[0], " ".join(parts[1:])
        variable = self.domain.variable(variable_name)
        if variable is None:
            self.write_error(f"Unknown variable '{variable_name}'.")
            return False

        current_state = self._current_state()
        try:
            value = self._parse_state_value(
                raw_value,
                current_state.get(variable_name),
                variable,
            )
        except (TypeError, ValueError, yaml.YAMLError) as exc:
            self.write_error(f"Invalid value for '{variable_name}': {exc}")
            return False
        possible_values = variable.possible_values or []
        if possible_values and value not in possible_values:
            allowed = ", ".join(repr(option) for option in possible_values)
            self.write_error(f"Invalid value for '{variable_name}'; expected one of: {allowed}")
            return False

        current_state[variable_name] = value
        self.initial_state = current_state
        self.current_state_name = None
        self.write(f"{self.green('Set ')}{self.cyan(variable_name)} = {value!r}")
        return False

    def _parse_state_value(self, raw_value: str, current_value: Any, variable: Any) -> Any:
        possible_values = variable.possible_values or []
        for option in possible_values:
            if raw_value == str(option):
                return option

        if isinstance(current_value, str):
            return raw_value
        if isinstance(current_value, bool):
            lowered = raw_value.lower()
            if lowered in ("true", "false"):
                return lowered == "true"
        if isinstance(current_value, int) and not isinstance(current_value, bool):
            try:
                return int(raw_value)
            except ValueError:
                pass
        if isinstance(current_value, float):
            try:
                return float(raw_value)
            except ValueError:
                pass

        value = yaml.safe_load(raw_value)
        if isinstance(value, (dict, list, tuple, set)):
            raise ValueError("state values must be scalar")
        return value

    def _current_state(self) -> State:
        if self.domain is None:
            raise RuntimeError("Load a domain first.")
        if self.initial_state is None:
            self.initial_state = State(self.domain.get_initial_state())
        return self.initial_state

    def do_show_state(self, arg: str) -> bool:
        """show_state: Show the current starting state and all variable values."""
        if self.domain is None:
            self.write_error("Load a domain first.")
            return False
        label = f" ({self.current_state_name})" if self.current_state_name else ""
        self.write(self.bold("Current state") + self.cyan(label))
        for name, value in sorted(self._current_state().items()):
            self.write(f"  {self.cyan(name)} = {value!r}")
        return False

    def do_show(self, arg: str) -> bool:
        """show: Show both the current state and goal."""
        self.do_show_state("")
        self.do_show_goal("")
        return False

    def do_show_states(self, arg: str) -> bool:
        """show_states: Show all named starting states."""
        if not self.states:
            self.write(self.yellow("No named states are defined."))
            return False
        self.write(self.bold("States"))
        for name, values in sorted(self.states.items()):
            marker = "*" if name == self.current_state_name else " "
            summary = ", ".join(f"{key}={value}" for key, value in sorted(values.items()))
            self.write(f"{marker} {self.cyan(name)}: {summary}")
        return False

    def do_show_goals(self, arg: str) -> bool:
        """show_goals: Show all named interesting goals."""
        if not self.goals:
            self.write(self.yellow("No named goals are defined."))
            return False
        self.write(self.bold("Goals"))
        for name, expression in sorted(self.goals.items()):
            marker = "*" if name == self.goal_name else " "
            self.write(f"{marker} {self.cyan(name)}: {expression}")
        return False

    def do_show_goal(self, arg: str) -> bool:
        """show_goal: Show the currently selected goal."""
        if self.goal is None:
            self.write(self.yellow("No goal is set."))
        else:
            label = f"{self.goal_name}: " if self.goal_name else ""
            self.write(self.bold("Goal ") + self.cyan(label + self.goal))
        return False

    def do_plan(self, arg: str) -> bool:
        """plan [options]: Compute a plan or probabilistic policy.

Options:
  --expanded                 Show durative lifecycle operators.
  --objective OBJECTIVE      Probabilistic objective: expected_cost,
                             max_probability, or max_probability_horizon.
  --horizon STEPS            Step limit for max_probability_horizon.
  --help                     Show this help.
"""
        if self.planner is None or self.domain is None:
            self.write_error("Load a domain first.")
            return False
        if self.goal is None:
            self.write_error("Set a goal first with set_goal.")
            return False
        parser = argparse.ArgumentParser(prog="plan", add_help=False)
        parser.add_argument("--expanded", action="store_true")
        parser.add_argument("--objective", choices=sorted(ProbabilisticPlanner.OBJECTIVES))
        parser.add_argument("--horizon", type=int)
        try:
            options = parser.parse_args(shlex.split(arg))
        except (argparse.ArgumentError, SystemExit, ValueError) as exc:
            if isinstance(exc, ValueError):
                self.write_error(f"Invalid plan options: {exc}")
            return False

        if options.objective is not None or options.horizon is not None:
            if not isinstance(self.planner, ProbabilisticPlanner):
                self.write_error("--objective and --horizon are only for probabilistic domains.")
                return False
            objective = options.objective or self.planner.objective
            if options.horizon is not None:
                horizon = options.horizon
            elif options.objective is None or objective == self.planner.objective:
                horizon = self.planner.horizon
            else:
                horizon = None
            try:
                configured_planner = ProbabilisticPlanner(
                    objective=objective,
                    horizon=horizon,
                )
                configured_planner.set_domain(self.domain)
                configured_planner.set_goal(self.goal)
            except ValueError as exc:
                self.write_error(f"Invalid probabilistic planner options: {exc}")
                return False
            self.planner = configured_planner

        expanded = options.expanded
        if expanded and isinstance(self.planner, ProbabilisticPlanner):
            self.write_error("--expanded is for TemporalPlanner lifecycle actions.")
            return False

        started_at = perf_counter()
        try:
            initial_state = State(self._current_state())
            result = self.planner.plan(initial_state, self.goal)
        except Exception as exc:
            elapsed_ms = (perf_counter() - started_at) * 1000
            self.write_error(f"Planning failed after {elapsed_ms:.3f} ms: {exc}")
            return False

        elapsed_ms = (perf_counter() - started_at) * 1000
        iterations = result.stats.get("iterations", 0)
        if result.outcome in (PlannerOutcome.SUCCESS, PlannerOutcome.ALREADY_AT_GOAL):
            if isinstance(self.planner, ProbabilisticPlanner):
                self._show_probabilistic_policy(result, iterations, elapsed_ms)
            elif expanded and isinstance(self.planner, TemporalPlanner):
                self._show_expanded_temporal_plan(result, iterations, elapsed_ms)
            else:
                self._show_compact_plan(result, iterations, elapsed_ms)
        elif result.outcome == PlannerOutcome.FAILURE:
            self.write(
                self.red(
                    f"No plan found; {iterations} iterations; elapsed {elapsed_ms:.3f} ms"
                )
            )
        else:
            self.write(
                self.yellow(
                    f"Planner outcome: {result.outcome.name}; "
                    f"{iterations} iterations; elapsed {elapsed_ms:.3f} ms"
                )
            )
        return False

    def _show_probabilistic_policy(
        self, result: Any, iterations: int, elapsed_ms: float
    ) -> None:
        initial_state = self._current_state()
        self._show_plan_state("Initial state", initial_state)
        goal_label = f"{self.goal_name}: " if self.goal_name else ""
        self.write(f"Goal: {self.cyan(goal_label + (self.goal or ''))}")
        self.write(self.green(
            f"POLICY ({self.planner.objective}; "
            f"goal probability {result.success_probability:.3f}, "
            f"expected cost {result.expected_cost:g}; "
            f"{iterations} iterations; elapsed {elapsed_ms:.3f} ms)"
        ))

        for index, entry in enumerate(result.policy.values(), start=1):
            action_name = entry["action"]
            if action_name is None:
                continue
            state_text = ", ".join(
                f"{name}={value!r}"
                for name, value in sorted(entry["state"].items())
            )
            self.write(f"{index:2}. If {state_text}: {self.cyan(action_name)}")
            for outcome in entry["outcomes"]:
                probability = outcome["probability"]
                state_text = ", ".join(
                    f"{name}={value!r}"
                    for name, value in sorted(outcome["state"].items())
                )
                self.write(f"    {probability:.3f}: {state_text}")

    def _show_compact_plan(self, result: Any, iterations: int, elapsed_ms: float) -> None:
        if result.plan is None:
            self.write(
                self.yellow(
                    f"No plan; {iterations} iterations; elapsed {elapsed_ms:.3f} ms"
                )
            )
            return

        initial_state = result.plan[0][0]
        self._show_plan_state("Initial state", initial_state)
        goal_label = f"{self.goal_name}: " if self.goal_name else ""
        self.write(f"Goal: {self.cyan(goal_label + (self.goal or ''))}")

        makespan = result.stats.get("makespan")
        header = "PLAN"
        if makespan is not None:
            header += f" (makespan {float(makespan):g})"
        header += f" ({iterations} iterations; elapsed {elapsed_ms:.3f} ms)"
        self.write(self.green(header))

        for index, (state, action) in enumerate(result.plan[:-1]):
            if not action:
                continue
            next_state = result.plan[index + 1][0]
            if isinstance(action, dict):
                name = action.get("name", "<action>")
                start = action.get("time")
                duration = action.get("duration")
                suffix = ""
                if start is not None:
                    suffix = f" @ {float(start):g}"
                if duration is not None:
                    suffix += f" [{float(duration):g}]"
            else:
                name = getattr(action, "name", str(action))
                suffix = ""

            self.write(f"{index + 1:2}. {self.cyan(name)}{suffix}")
            self._show_state_changes(state, next_state)

        self._show_plan_state("Final state", result.plan[-1][0])

    def _show_expanded_temporal_plan(
        self, result: Any, iterations: int, elapsed_ms: float
    ) -> None:
        if result.plan is None:
            self.write(
                self.yellow(
                    f"No plan; {iterations} iterations; elapsed {elapsed_ms:.3f} ms"
                )
            )
            return

        self._show_plan_state("Initial state", result.plan[0][0])
        goal_label = f"{self.goal_name}: " if self.goal_name else ""
        self.write(f"Goal: {self.cyan(goal_label + (self.goal or ''))}")

        makespan = result.stats.get("makespan")
        header = "PLAN (expanded actions)"
        if makespan is not None:
            header += f" (makespan {float(makespan):g})"
        header += f" ({iterations} iterations; elapsed {elapsed_ms:.3f} ms)"
        self.write(self.green(header))

        compiled_actions = self.planner.domain.actions
        events = []
        final_state = result.plan[-1][0]
        for index, (before, scheduled_action) in enumerate(result.plan[:-1]):
            if not isinstance(scheduled_action, dict):
                if scheduled_action:
                    name = getattr(scheduled_action, "name", str(scheduled_action))
                    events.append({
                        "time": 0.0,
                        "phase": 1,
                        "index": index,
                        "kind": "primitive",
                        "name": name,
                        "action": self.planner.domain.actions.get(name),
                        "start": 0.0,
                        "duration": 0.0,
                        "target": result.plan[index + 1][0],
                    })
                continue

            name = scheduled_action.get("name", "")
            start_action = compiled_actions.get(f"start__{name}")
            success_action = compiled_actions.get(f"success__{name}")
            if start_action is None or success_action is None:
                start_time = float(scheduled_action.get("time", 0.0))
                duration = float(scheduled_action.get("duration", 0.0))
                events.append({
                    "time": start_time + duration,
                    "phase": 1,
                    "index": index,
                    "kind": "primitive",
                    "name": name or "<action>",
                    "action": compiled_actions.get(name),
                    "start": start_time,
                    "duration": duration,
                    "target": result.plan[index + 1][0],
                })
                continue

            start_time = float(scheduled_action.get("time", 0.0))
            duration = float(scheduled_action.get("duration", 0.0))
            end_time = start_time + duration
            events.append(
                {
                    "time": start_time,
                    "phase": 0,
                    "index": index,
                    "kind": "lifecycle",
                    "name": start_action.name,
                    "action": start_action,
                }
            )
            events.append(
                {
                    "time": end_time,
                    "phase": 1,
                    "index": index,
                    "kind": "lifecycle",
                    "name": success_action.name,
                    "action": success_action,
                }
            )

        current_state = State(result.plan[0][0])
        for step_number, event in enumerate(
            sorted(events, key=lambda item: (item["time"], item["phase"], item["index"])),
            start=1,
        ):
            event_time = event["time"]
            name = event["name"]
            action = event["action"]
            if event["kind"] == "primitive":
                self.write(
                    f"{step_number:2}. {self.cyan(name)}"
                    f" @ {event['start']:g} [{event['duration']:g}]"
                )
                if action is None:
                    next_state = State(event["target"])
                else:
                    next_state = self._best_action_outcome(action, current_state, final_state)
                self._show_state_changes(current_state, next_state)
                current_state = next_state
                continue

            next_state = self._best_action_outcome(action, current_state, final_state)
            self.write(f"{step_number:2}. {self.cyan(name)} @ {event_time:g}")
            self._show_state_changes(current_state, next_state)
            current_state = next_state

        self._show_plan_state("Final state", final_state)

    def _show_scheduled_action(
        self,
        index: int,
        before: Any,
        after: Any,
        scheduled_action: dict,
    ) -> None:
        name = scheduled_action.get("name", "<action>")
        start = float(scheduled_action.get("time", 0.0))
        duration = float(scheduled_action.get("duration", 0.0))
        self.write(f"{index + 1:2}. {self.cyan(name)} @ {start:g} [{duration:g}]")
        self._show_state_changes(before, after)

    @staticmethod
    def _best_action_outcome(action: Any, state: Any, target: Any) -> State:
        outcomes = action.possible_outcomes(state)
        if not outcomes:
            return State(state)

        changed_keys = {
            key
            for effect in action.effects
            if isinstance(effect, dict)
            for key in effect
        }
        return max(
            outcomes,
            key=lambda outcome: sum(
                outcome.get(key) == target.get(key)
                for key in changed_keys
            ),
        )

    def _show_plan_state(self, label: str, state: Any) -> None:
        self.write(self.bold(label))
        for name, value in sorted(state.items()):
            self.write(f"  {self.cyan(name)} = {value!r}")

    def _show_state_changes(self, before: Any, after: Any) -> None:
        missing = object()
        changes = []
        for name in sorted(set(before) | set(after)):
            old_value = before.get(name, missing)
            new_value = after.get(name, missing)
            if old_value == new_value:
                continue
            old = "<unset>" if old_value is missing else repr(old_value)
            new = "<unset>" if new_value is missing else repr(new_value)
            changes.append(f"{self.cyan(name)}: {old} -> {new}")
        if changes:
            self.write(f"    {', '.join(changes)}")
        else:
            self.write(f"    {self.yellow('no state changes')}")

    def do_show_domain(self, arg: str) -> bool:
        """show_domain: Show the loaded domain summary."""
        if self.domain is None:
            self.write_error("Load a domain first.")
            return False
        self.write(self.bold("Domain ") + (self.domain_path.name if self.domain_path else "<memory>"))
        if self.domain_description:
            self.write(
                self.cyan("Description: ") + self.yellow(self.domain_description)
            )
        self.show_variables()
        self.show_actions()
        self.do_show_states("")
        self.do_show_goals("")
        self.do_show_state("")
        return False

    def do_show_variables(self, arg: str) -> bool:
        """show_variables: Show domain state variables."""
        return self.show_variables() or False

    def show_variables(self) -> bool:
        if self.domain is None:
            self.write_error("Load a domain first.")
            return False
        self.write(self.bold("Variables"))
        for name, variable in sorted(self.domain.variables.items()):
            values = ", ".join(str(value) for value in (variable.possible_values or []))
            details = f" = {variable.initial_value}" + (f" [{values}]" if values else "")
            self.write(f"  {self.cyan(name)}{details}")
        return False

    def do_show_vars(self, arg: str) -> bool:
        """show_vars: Alias for show_variables."""
        return self.show_variables()

    def do_show_actions(self, arg: str) -> bool:
        """show_actions: Show domain actions."""
        return self.show_actions() or False

    def show_actions(self) -> bool:
        if self.domain is None:
            self.write_error("Load a domain first.")
            return False
        self.write(self.bold("Actions"))
        for name, action in sorted(self.domain.actions.items()):
            if isinstance(action, DurativeActionSpec):
                conditions = action._conditions
                effects = action._effects
                self.write(
                    f"  {self.yellow(name)}"
                    f" {self.cyan('[durative]')} duration={action.duration}"
                )
                if conditions:
                    self.write(f"    conditions: {self._compact_mapping(conditions)}")
                if effects:
                    self.write(f"    effects: {self._compact_mapping(effects)}")
            else:
                duration = getattr(action, "duration", 0.0)
                suffix = f" duration={duration:g}" if duration else ""
                self.write(
                    f"  {self.yellow(name)}"
                    f" cost={action.cost}{suffix}"
                )
                self.write(f"    pre: {action.preconditions}")
                self.write(f"    effects: {self._compact_mapping(action.effects)}")
        return False

    def _compact_mapping(self, value: Any) -> str:
        if isinstance(value, dict):
            return ", ".join(f"{key}={item}" for key, item in value.items())
        if isinstance(value, (list, tuple)):
            parts = []
            for item in value:
                if isinstance(item, dict):
                    parts.append(", ".join(f"{key}={val}" for key, val in item.items()))
                else:
                    parts.append(str(item))
            return "{" + "; ".join(parts) + "}"
        return str(value)

    def do_shell(self, arg: str) -> bool:
        """shell <command> or !<command>: Execute a console command."""
        return self.shell(arg)

    def shell(self, command: str) -> bool:
        if not command:
            self.write_error("Usage: !<console-command>")
            return False
        try:
            subprocess.run(command, shell=True)
        except KeyboardInterrupt:
            self.write("^C")
        except Exception as exc:
            self.write_error(f"Could not execute command: {exc}")
        return False

    def do_bang(self, arg: str) -> bool:
        """bang <command>: Alias for shell/!."""
        return self.shell(arg)

    def do_exit(self, arg: str) -> bool:
        """exit: Exit the REPL."""
        return True

    def do_quit(self, arg: str) -> bool:
        """quit: Exit the REPL."""
        return True

    def do_EOF(self, arg: str) -> bool:
        """Exit the REPL when EOF is received."""
        self.write()
        return True

    def onecmd(self, line: str) -> bool:
        if line.startswith("!"):
            return self.shell(line[1:].strip())
        try:
            words = shlex.split(line)
        except ValueError:
            words = []
        if len(words) > 1 and "--help" in words[1:]:
            command = words[0]
            method = getattr(self, f"do_{command}", None)
            if method is None:
                self.write_error(f"Unknown command: {command}")
                return False
            help_text = getattr(method, "__doc__", None)
            if help_text:
                self.write(help_text.strip())
            else:
                self.write(f"No additional help is available for {command}.")
            return False
        return super().onecmd(line)


def main() -> None:
    YapplaRepl().cmdloop()


if __name__ == "__main__":
    main()
