import time
from pathlib import Path

import yappla
import pytest
import yaml
from yappla.planning.plan import PlannerOutcome

from .perf import perf_line


DOMAIN_PATH = (
    Path(__file__).parents[2]
    / "examples"
    / "planning"
    / "network-troubleshooting-probabilistic.yaddl.yaml"
)


def load_probabilistic_domain():
    definition = yaml.safe_load(DOMAIN_PATH.read_text())
    domain = yappla.PlanningDomain()
    domain.load_from_dict(definition)
    initial_state = domain.get_initial_state()
    initial_state.update(definition["states"]["internet-outage"])
    goal = definition["goals"]["restore-internet"]["expression"]
    return domain, initial_state, goal


def test_probabilistic_network_troubleshooting_expected_cost_policy():
    domain, initial_state, goal = load_probabilistic_domain()
    planner = yappla.ProbabilisticPlanner()
    planner.set_domain(domain)
    started = time.perf_counter()
    result = planner.plan(initial_state, goal)
    elapsed = time.perf_counter() - started
    perf_line(
        "probabilistic_expected_cost",
        elapsed,
        states=result.stats.get("states"),
        iterations=result.stats.get("iterations"),
        outcome=result.outcome.name,
    )

    assert result.outcome == PlannerOutcome.SUCCESS
    assert result.success_probability == 1
    assert result.expected_cost == pytest.approx(5 / 0.6)
    initial_key = planner._state_key(initial_state)
    assert result.policy[initial_key]["action"] == "restart_router"
    assert len(result.plan) >= 1


def test_probabilistic_max_probability_with_finite_horizon():
    domain, initial_state, goal = load_probabilistic_domain()
    planner = yappla.ProbabilisticPlanner(
        objective="max_probability_horizon",
        horizon=1,
    )
    planner.set_domain(domain)
    started = time.perf_counter()
    result = planner.plan(initial_state, goal)
    elapsed = time.perf_counter() - started
    perf_line(
        "probabilistic_max_probability_horizon",
        elapsed,
        states=result.stats.get("states"),
        iterations=result.stats.get("iterations"),
        outcome=result.outcome.name,
    )

    assert result.outcome == PlannerOutcome.SUCCESS
    assert result.success_probability == pytest.approx(0.95)
    assert result.expected_cost == pytest.approx(100)
    initial_key = (planner._state_key(initial_state), 1)
    assert result.policy[initial_key]["action"] == "buy_new_router"


def test_probabilistic_max_eventual_probability_and_expected_cost():
    domain, initial_state, goal = load_probabilistic_domain()
    planner = yappla.ProbabilisticPlanner(objective="max_probability")
    planner.set_domain(domain)
    started = time.perf_counter()
    result = planner.plan(initial_state, goal)
    elapsed = time.perf_counter() - started
    perf_line(
        "probabilistic_max_probability",
        elapsed,
        states=result.stats.get("states"),
        iterations=result.stats.get("iterations"),
        outcome=result.outcome.name,
    )

    assert result.success_probability == pytest.approx(1)
    assert result.expected_cost == pytest.approx(5 / 0.6)


def test_probabilistic_max_probability_with_explicit_failure_outcome():
    domain = yappla.PlanningDomain()
    domain.add_variable(yappla.StateVariable("network", ["down", "working", "failed"], "down"))
    domain.add_action(yappla.Action(
        "repair_network",
        preconditions="network == 'down'",
        effects=[
            {"%": 0.6, "network": "working"},
            {"%": 0.4, "network": "failed"},
        ],
        cost=3,
    ))
    planner = yappla.ProbabilisticPlanner(objective="max_probability")
    planner.set_domain(domain)

    result = planner.plan(domain.get_initial_state(), "network == 'working'")

    assert result.success_probability == pytest.approx(0.6)
    assert result.expected_cost == pytest.approx(3)


def test_probabilistic_planner_rejects_probability_mass_over_one():
    domain = yappla.PlanningDomain()
    domain.add_variable(yappla.StateVariable("network", ["down", "working"], "down"))
    domain.add_action(yappla.Action(
        "invalid_repair",
        effects=[
            {"%": 0.8, "network": "working"},
            {"%": 0.3, "network": "down"},
        ],
        cost=1,
    ))
    planner = yappla.ProbabilisticPlanner()
    planner.set_domain(domain)

    with pytest.raises(ValueError, match="greater than 1"):
        planner.plan(domain.get_initial_state(), "network == 'working'")
