"""Finite-state probabilistic planning with policy-based results."""

from __future__ import annotations

import math
import time
from collections import deque
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from .action import Action
from .durative_action_spec import DurativeActionSpec
from .plan import PlannerOutcome, PlannerResult
from .planner import Planner
from .state import State
from .utils import CompiledExpression


StateKey = Tuple[Tuple[str, object], ...]


@dataclass(frozen=True)
class _Transition:
    action: Action
    outcomes: Tuple[Tuple[int, float], ...]


class ProbabilisticPlanner(Planner):
    """Plan over stochastic actions and return an observation-based policy.

    Objectives:
        ``expected_cost``: minimize expected action cost while requiring the
            goal to be reached with probability 1.
        ``max_probability``: maximize eventual goal probability, then minimize
            expected cost among proper policies with that probability.
        ``max_probability_horizon``: maximize goal probability within ``horizon``
            steps, then minimize expected cost among ties.

    Each outcome effect may include a ``%`` probability in [0, 1]. Any remaining
    probability mass is treated as an unchanged state. An action with one effect
    and no probability marker is deterministic; multiple unweighted effects are
    rejected because their probabilities are ambiguous.
    """

    OBJECTIVES = {
        "expected_cost",
        "max_probability",
        "max_probability_horizon",
    }

    def __init__(
        self,
        objective: str = "expected_cost",
        horizon: Optional[int] = None,
        logger=None,
        tolerance: float = 1e-10,
        max_states: int = 50000,
    ):
        super().__init__(logger=logger)
        if objective not in self.OBJECTIVES:
            raise ValueError(
                f"Unknown objective {objective!r}; choose one of "
                f"{', '.join(sorted(self.OBJECTIVES))}."
            )
        if objective == "max_probability_horizon":
            if not isinstance(horizon, int) or isinstance(horizon, bool) or horizon <= 0:
                raise ValueError("max_probability_horizon requires a positive integer horizon.")
        elif horizon is not None:
            raise ValueError("horizon is only valid for objective='max_probability_horizon'.")
        if tolerance <= 0:
            raise ValueError("tolerance must be positive.")
        if max_states <= 0:
            raise ValueError("max_states must be positive.")

        self.objective = objective
        self.horizon = horizon
        self.tolerance = tolerance
        self.max_states = max_states

    def set_domain(self, domain) -> None:
        if any(isinstance(action, DurativeActionSpec) for action in domain.actions.values()):
            raise ValueError("ProbabilisticPlanner currently supports instantaneous actions only.")
        if any(float(getattr(action, "duration", 0.0)) > 0 for action in domain.actions.values()):
            raise ValueError("ProbabilisticPlanner currently supports instantaneous actions only.")
        self._domain = domain

    def plan(self, initial_state: State, goal=None) -> PlannerResult:
        if self._domain is None:
            raise ValueError("ProbabilisticPlanner has no domain set. Call set_domain(domain) first.")
        if goal is not None:
            self.set_goal(goal)
        if self._cur_goal is None:
            raise ValueError("No goal set. Pass a goal to plan() or call set_goal() first.")

        started = time.thread_time()
        initial = State({**self._domain.get_initial_state(), **initial_state})
        states, graph, keys = self._build_graph(initial)
        goal_expr = CompiledExpression(self._compute_cur_goal(initial))
        goal_states = {
            index for index, state in enumerate(states)
            if goal_expr.eval_in_state(state)
        }
        initial_index = keys[self._state_key(initial)]

        if self.objective == "expected_cost":
            result = self._plan_expected_cost(
                states, graph, goal_states, initial_index
            )
        elif self.objective == "max_probability":
            result = self._plan_max_probability(
                states, graph, goal_states, initial_index
            )
        else:
            result = self._plan_finite_horizon(
                states, graph, goal_states, initial_index, self.horizon
            )

        result.stats["time"] = time.thread_time() - started
        result.stats["states"] = len(states)
        return result

    @staticmethod
    def _state_key(state: State) -> StateKey:
        try:
            return tuple(sorted(state.items()))
        except TypeError as exc:
            raise ValueError("Probabilistic planning requires scalar, hashable state values.") from exc

    def _build_graph(self, initial: State):
        states = [State(initial)]
        keys = {self._state_key(initial): 0}
        graph: List[List[_Transition]] = []
        pending = deque([0])

        while pending:
            state_index = pending.popleft()
            state = states[state_index]
            transitions = []
            for action in self._domain.actions.values():
                if not action.applicable(state):
                    continue
                if (
                    not isinstance(action.cost, (int, float))
                    or isinstance(action.cost, bool)
                    or not math.isfinite(float(action.cost))
                    or action.cost < 0
                ):
                    raise ValueError(
                        f"Action '{action.name}' must have a finite, non-negative numeric cost."
                    )
                outcomes = []
                for outcome_state, probability in self._outcome_distribution(action, state):
                    key = self._state_key(outcome_state)
                    if key not in keys:
                        if len(states) >= self.max_states:
                            raise RuntimeError(
                                f"Reachable state space exceeded max_states={self.max_states}."
                            )
                        keys[key] = len(states)
                        states.append(outcome_state)
                        pending.append(keys[key])
                    outcomes.append((keys[key], probability))
                transitions.append(_Transition(action, tuple(outcomes)))
            graph.append(transitions)

        return states, graph, keys

    def _outcome_distribution(self, action: Action, state: State):
        effects = action.effects
        if not effects:
            return [(State(state), 1.0)]

        if any(not isinstance(effect, dict) for effect in effects):
            raise ValueError(f"Action '{action.name}' has a non-mapping effect outcome.")

        has_probability = ["%" in effect for effect in effects]
        if any(has_probability) and not all(has_probability):
            raise ValueError(
                f"Action '{action.name}' mixes weighted and unweighted outcomes."
            )
        if not any(has_probability) and len(effects) != 1:
            raise ValueError(
                f"Action '{action.name}' has multiple outcomes without probabilities."
            )

        distribution = []
        total_probability = 0.0
        for effect in effects:
            if "%" in effect:
                probability = effect["%"]
                if (
                    not isinstance(probability, (int, float))
                    or isinstance(probability, bool)
                    or not math.isfinite(float(probability))
                    or not 0 <= probability <= 1
                ):
                    raise ValueError(
                        f"Action '{action.name}' has an invalid outcome probability {probability!r}."
                    )
                probability = float(probability)
            else:
                probability = 1.0

            if probability == 0:
                continue
            total_probability += probability
            effects_without_probability = {
                name: value for name, value in effect.items() if name != "%"
            }
            distribution.append(
                (State({**state, **effects_without_probability}), probability)
            )

        if total_probability > 1 + self.tolerance:
            raise ValueError(
                f"Action '{action.name}' outcome probabilities sum to "
                f"{total_probability:g}, greater than 1."
            )
        if total_probability > 1:
            distribution = [
                (outcome_state, probability / total_probability)
                for outcome_state, probability in distribution
            ]
            total_probability = 1.0
        residual = max(0.0, 1.0 - total_probability)
        if residual > self.tolerance:
            distribution.append((State(state), residual))

        merged: Dict[StateKey, Tuple[State, float]] = {}
        for outcome_state, probability in distribution:
            key = self._state_key(outcome_state)
            if key in merged:
                prior_state, prior_probability = merged[key]
                merged[key] = (prior_state, prior_probability + probability)
            else:
                merged[key] = (outcome_state, probability)
        return list(merged.values())

    def _plan_expected_cost(self, states, graph, goals, initial_index):
        winning = self._almost_sure_reachability(graph, goals)
        if initial_index not in winning:
            probability = self._max_reachability_probability(graph, goals)[initial_index]
            return self._result(
                states,
                graph,
                initial_index,
                {},
                probability,
                math.inf,
                outcome=PlannerOutcome.FAILURE,
            )

        policy = self._rank_policy(graph, goals, winning)
        costs = self._improve_policy(
            states, graph, goals, winning, policy
        )
        probability = 1.0
        return self._result(
            states,
            graph,
            initial_index,
            policy,
            probability,
            costs[initial_index],
            outcome=(
                PlannerOutcome.ALREADY_AT_GOAL
                if initial_index in goals
                else PlannerOutcome.SUCCESS
            ),
            terminal_states=goals,
        )

    def _almost_sure_reachability(self, graph, goals):
        universe = set(range(len(graph)))
        winning = set(universe)
        while True:
            attracted = set(goals) & winning
            while True:
                additions = set()
                for state in winning - attracted:
                    for transition in graph[state]:
                        successors = {successor for successor, _ in transition.outcomes}
                        if successors <= winning and successors & attracted:
                            additions.add(state)
                            break
                if not additions:
                    break
                attracted.update(additions)
            if attracted == winning:
                return winning
            winning = attracted

    def _rank_policy(self, graph, goals, winning, allowed_actions=None):
        policy = {}
        reached = set(goals) & set(winning)
        while reached != set(winning):
            additions = {}
            for state in set(winning) - reached:
                candidates = []
                for transition in graph[state]:
                    if allowed_actions is not None and transition.action.name not in allowed_actions.get(state, set()):
                        continue
                    successors = {successor for successor, _ in transition.outcomes}
                    if successors <= winning and successors & reached:
                        candidates.append(transition)
                if candidates:
                    additions[state] = min(
                        candidates,
                        key=lambda candidate: (candidate.action.cost, candidate.action.name),
                    )
            if not additions:
                break
            policy.update(additions)
            reached.update(additions)
        return policy

    def _evaluate_policy(self, states, graph, terminals, policy):
        active = [index for index in policy if index not in terminals]
        positions = {state: pos for pos, state in enumerate(active)}
        size = len(active)
        matrix = [[0.0] * (size + 1) for _ in range(size)]
        for state in active:
            row = positions[state]
            matrix[row][row] = 1.0
            transition = policy[state]
            matrix[row][-1] = float(transition.action.cost)
            for successor, probability in transition.outcomes:
                if successor in positions:
                    matrix[row][positions[successor]] -= probability

        for column in range(size):
            pivot = max(range(column, size), key=lambda row: abs(matrix[row][column]))
            if abs(matrix[pivot][column]) <= self.tolerance:
                return None
            matrix[column], matrix[pivot] = matrix[pivot], matrix[column]
            divisor = matrix[column][column]
            for item in range(column, size + 1):
                matrix[column][item] /= divisor
            for row in range(size):
                if row == column:
                    continue
                factor = matrix[row][column]
                if factor:
                    for item in range(column, size + 1):
                        matrix[row][item] -= factor * matrix[column][item]

        values = {state: 0.0 for state in terminals}
        values.update({state: matrix[pos][-1] for state, pos in positions.items()})
        return values

    def _improve_policy(
        self,
        states,
        graph,
        terminals,
        winning,
        policy,
        allowed_actions=None,
    ):
        values = self._evaluate_policy(states, graph, terminals, policy)
        if values is None:
            raise RuntimeError("Could not evaluate a proper probabilistic policy.")

        for _ in range(self.max_iterations):
            improved = False
            for state in sorted(set(policy) - terminals):
                best = policy[state]
                best_value = values[state]
                for transition in graph[state]:
                    successors = {successor for successor, _ in transition.outcomes}
                    admissible = set(policy) | terminals
                    if not successors <= admissible:
                        continue
                    if (
                        allowed_actions is not None
                        and transition.action.name not in allowed_actions.get(state, set())
                    ):
                        continue
                    candidate_value = float(transition.action.cost) + sum(
                        probability * values[successor]
                        for successor, probability in transition.outcomes
                    )
                    if candidate_value < best_value - self.tolerance:
                        best = transition
                        best_value = candidate_value
                if best is not policy[state]:
                    prior = policy[state]
                    policy[state] = best
                    candidate_values = self._evaluate_policy(states, graph, terminals, policy)
                    if candidate_values is None:
                        policy[state] = prior
                    else:
                        values = candidate_values
                        improved = True
            if not improved:
                return values
        raise RuntimeError("Expected-cost policy improvement did not converge.")

    def _max_reachability_probability(self, graph, goals):
        values = [1.0 if state in goals else 0.0 for state in range(len(graph))]
        for _ in range(self.max_iterations):
            updated = values[:]
            delta = 0.0
            for state, transitions in enumerate(graph):
                if state in goals:
                    continue
                updated[state] = max(
                    (
                        sum(probability * values[successor] for successor, probability in t.outcomes)
                        for t in transitions
                    ),
                    default=0.0,
                )
                delta = max(delta, abs(updated[state] - values[state]))
            values = updated
            if delta <= self.tolerance:
                return values
        raise RuntimeError("Maximum reachability probability iteration did not converge.")

    def _plan_max_probability(self, states, graph, goals, initial_index):
        probabilities = self._max_reachability_probability(graph, goals)
        positive = {
            state for state, probability in enumerate(probabilities)
            if probability > self.tolerance
        }
        terminals = set(goals) | {
            state for state, probability in enumerate(probabilities)
            if probability <= self.tolerance
        }
        optimal_actions = {}
        for state, transitions in enumerate(graph):
            optimal_actions[state] = {
                transition.action.name
                for transition in transitions
                if abs(
                    sum(p * probabilities[next_state] for next_state, p in transition.outcomes)
                    - probabilities[state]
                ) <= self.tolerance * 10
            }

        candidate = set(range(len(graph)))
        while True:
            ranked_policy = self._rank_policy(
                graph, terminals, candidate, optimal_actions
            )
            attracted = set(terminals) | set(ranked_policy)
            if attracted == candidate:
                break
            candidate = attracted

        policy = {
            state: action
            for state, action in ranked_policy.items()
            if state in positive
        }
        costs = (
            self._improve_policy(
                states,
                graph,
                terminals,
                set(policy),
                policy,
                allowed_actions=optimal_actions,
            )
            if initial_index in policy or initial_index in goals
            else None
        )
        expected_cost = costs.get(initial_index, math.inf) if costs is not None else math.inf
        for state in positive - set(policy):
            optimal = [
                transition
                for transition in graph[state]
                if transition.action.name in optimal_actions.get(state, set())
            ]
            if optimal:
                policy[state] = min(
                    optimal,
                    key=lambda transition: (transition.action.cost, transition.action.name),
                )

        return self._result(
            states,
            graph,
            initial_index,
            policy,
            probabilities[initial_index],
            expected_cost,
            outcome=(
                PlannerOutcome.ALREADY_AT_GOAL
                if initial_index in goals
                else PlannerOutcome.SUCCESS
                if probabilities[initial_index] > self.tolerance
                else PlannerOutcome.FAILURE
            ),
            terminal_states=terminals,
        )

    def _plan_finite_horizon(self, states, graph, goals, initial_index, horizon):
        count = len(states)
        probabilities = [
            [1.0 if state in goals else 0.0 for state in range(count)]
        ]
        costs = [[0.0] * count]
        policy = {}
        for remaining in range(1, horizon + 1):
            prior_probabilities = probabilities[-1]
            prior_costs = costs[-1]
            current_probabilities = prior_probabilities[:]
            current_costs = prior_costs[:]
            for state, transitions in enumerate(graph):
                if state in goals:
                    continue
                best_transition = None
                best_probability = 0.0
                best_cost = math.inf
                for transition in transitions:
                    probability = sum(
                        chance * prior_probabilities[successor]
                        for successor, chance in transition.outcomes
                    )
                    if probability <= self.tolerance and best_transition is None:
                        continue
                    expected_cost = float(transition.action.cost) + sum(
                        chance * prior_costs[successor]
                        for successor, chance in transition.outcomes
                    )
                    if (
                        probability > best_probability + self.tolerance
                        or (
                            abs(probability - best_probability) <= self.tolerance
                            and expected_cost < best_cost - self.tolerance
                        )
                    ):
                        best_transition = transition
                        best_probability = probability
                        best_cost = expected_cost
                if best_transition is not None:
                    policy[(state, remaining)] = best_transition
                    current_probabilities[state] = best_probability
                    current_costs[state] = best_cost
            probabilities.append(current_probabilities)
            costs.append(current_costs)

        initial_probability = probabilities[horizon][initial_index]
        initial_cost = costs[horizon][initial_index]
        outcome = (
            PlannerOutcome.ALREADY_AT_GOAL
            if initial_index in goals
            else PlannerOutcome.SUCCESS
            if initial_probability > self.tolerance
            else PlannerOutcome.FAILURE
        )
        return self._result(
            states,
            graph,
            initial_index,
            policy,
            initial_probability,
            initial_cost,
            outcome=outcome,
            horizon=horizon,
            terminal_states=goals,
        )

    def _result(
        self,
        states,
        graph,
        initial_index,
        policy,
        probability,
        expected_cost,
        outcome,
        terminal_states=None,
        horizon=None,
    ):
        result = PlannerResult(self)
        result.outcome = outcome
        result.success_probability = probability
        result.expected_cost = expected_cost
        result.policy = {}
        result.plan = []
        terminal_states = terminal_states or set()

        if outcome != PlannerOutcome.FAILURE:
            queue = deque([(initial_index, horizon)])
            visited = set()
            while queue:
                state_index, remaining = queue.popleft()
                visit_key = (state_index, remaining) if horizon is not None else state_index
                if visit_key in visited:
                    continue
                visited.add(visit_key)
                state = states[state_index]
                if horizon is None:
                    transition = policy.get(state_index)
                    policy_key = self._state_key(state)
                else:
                    transition = policy.get((state_index, remaining)) if remaining else None
                    policy_key = (self._state_key(state), remaining)

                entry = {
                    "state": State(state),
                    "action": transition.action.name if transition else None,
                    "outcomes": [],
                    "remaining_steps": remaining,
                }
                if transition is not None:
                    for successor, chance in transition.outcomes:
                        entry["outcomes"].append({
                            "probability": chance,
                            "state": State(states[successor]),
                        })
                        if successor not in terminal_states and (
                            horizon is None or remaining > 1
                        ):
                            queue.append((
                                successor,
                                None if horizon is None else remaining - 1,
                            ))
                result.policy[policy_key] = entry
                action_view = None
                if transition is not None:
                    action_view = {
                        "name": transition.action.name,
                        "outcomes": entry["outcomes"],
                    }
                result.plan.append((State(state), action_view))

        result.stats = {
            "iterations": len(result.policy),
            "success_probability": probability,
            "expected_cost": expected_cost,
        }
        return result
