"""Tests for generic classical and temporal planning domains in YAML."""

from pathlib import Path

import pytest
import yaml

from yappla import PlanningDomain, Planner, TemporalPlanner
from yappla.planning.plan import PlannerOutcome


DOMAINS = Path(__file__).parents[2] / "examples" / "planning"


def load_domain(filename):
    definition = yaml.safe_load((DOMAINS / filename).read_text())
    domain = PlanningDomain()
    domain.load_from_dict(definition)
    states = definition.get("states", {})
    goals = {
        name: value.get("expression", value.get("goal"))
        if isinstance(value, dict)
        else value
        for name, value in definition.get("goals", {}).items()
    }
    return domain, states, goals


@pytest.mark.parametrize(
    ("filename", "state_name", "goal_name"),
    [
        (
            "logistics-classical.yaddl.yaml",
            "depot-start",
            "deliver-package",
        ),
        (
            "fantasy-quest-classical.yaddl.yaml",
            "village-start",
            "slay-dragon",
        ),
        (
            "blocks-world-classical.yaddl.yaml",
            "initial-stack",
            "stack-a-and-b-on-c",
        ),
    ],
)
def test_classical_yaml_domains(filename, state_name, goal_name):
    domain, states, goals = load_domain(filename)
    initial_state = domain.get_initial_state()
    initial_state.update(states[state_name])
    goal = goals[goal_name]
    planner = Planner()
    planner.set_domain(domain)

    result = planner.plan(initial_state, goal)

    assert result.outcome == PlannerOutcome.SUCCESS
    assert result.plan is not None
    assert len(result.plan) >= 2


def test_robotics_temporal_yaml_domain_loads_durative_actions():
    domain, _, _ = load_domain("robotics-mission-temporal.yaddl.yaml")

    assert domain.contains_action_specs()
    assert len(domain.actions) == 2
    assert all(
        action.duration > 0
        for action in domain.actions.values()
    )


def test_robotics_temporal_yaml_domain_plan():
    domain, states, goals = load_domain("robotics-mission-temporal.yaddl.yaml")
    initial_state = domain.get_initial_state()
    initial_state.update(states["dock-low-battery"])
    planner = TemporalPlanner()
    planner.set_domain(domain)

    result = planner.plan(
        initial_state,
        goals["collect-at-dock"],
    )

    assert result.outcome == PlannerOutcome.SUCCESS
    assert result.plan is not None
    assert result.stats["makespan"] >= 8.9


def _named_actions(result):
    return {
        step["name"]: step
        for _, step in result.plan
        if isinstance(step, dict)
    }


def test_clinic_diagnostics_parallel_temporal_domain():
    domain, states, goals = load_domain("clinic-diagnostics-parallel.yaddl.yaml")
    initial_state = domain.get_initial_state()
    initial_state.update(states["clinic-closed"])
    planner = TemporalPlanner()
    planner.set_domain(domain)

    result = planner.plan(initial_state, goals["diagnostic-services-ready"])

    assert result.outcome == PlannerOutcome.SUCCESS
    actions = _named_actions(result)
    assert actions["calibrate_blood_analyzer"]["time"] == 0
    assert actions["load_test_backup_generator"]["time"] == 0
    assert result.stats["makespan"] == 6


def test_field_clinic_deployment_parallelizes_independent_work():
    domain, states, goals = load_domain("field-clinic-deployment-temporal.yaddl.yaml")
    initial_state = domain.get_initial_state()
    initial_state.update(states["disaster-site"])
    planner = TemporalPlanner()
    planner.set_domain(domain)

    result = planner.plan(initial_state, goals["field-clinic-operational"])

    assert result.outcome == PlannerOutcome.SUCCESS
    actions = _named_actions(result)
    assert actions["clear_access_route"]["time"] == 0
    assert actions["stage_medical_supplies"]["time"] == 0
    assert actions["erect_treatment_tents"]["time"] >= (
        actions["clear_access_route"]["time"] + 5
    )
    tents_start = actions["erect_treatment_tents"]["time"]
    tents_end = tents_start + actions["erect_treatment_tents"]["duration"]
    generator_start = actions["test_backup_generator"]["time"]
    generator_end = generator_start + actions["test_backup_generator"]["duration"]
    assert tents_start < generator_end and generator_start < tents_end
    assert actions["install_medical_equipment"]["time"] >= max(
        tents_end,
        generator_end,
    )
    assert actions["open_field_clinic"]["time"] >= (
        actions["install_medical_equipment"]["time"] + 4
    )
    assert result.stats["makespan"] == 16
    assert result.plan[-1][0]["clinic"] == "open"
