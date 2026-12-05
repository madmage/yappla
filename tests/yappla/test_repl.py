"""Tests for the interactive YAPPLA REPL."""

from pathlib import Path

from yappla.planning.repl import YapplaRepl


DOMAINS = Path(__file__).parents[2] / "examples" / "planning"


def test_load_and_show_classical_domain(capsys):
    repl = YapplaRepl(use_color=False)

    repl.do_load_domain(str(DOMAINS / "fantasy-quest-classical.yaddl.yaml"))
    repl.do_show_domain("")

    output = capsys.readouterr().out
    assert "Loaded domain fantasy-quest-classical.yaddl.yaml" in output
    assert (
        "Description: Guide a hero from the village to the castle, find a sword, "
        "and defeat the dragon."
    ) in output
    assert "Variables" in output
    assert "Actions" in output
    assert "defeat_dragon" in output
    assert "States" in output
    assert "village-start" in output
    assert "Goals" in output
    assert "slay-dragon" in output


def test_show_domain_colors_description(capsys):
    repl = YapplaRepl(use_color=True)
    repl.do_load_domain(str(DOMAINS / "fantasy-quest-classical.yaddl.yaml"))
    capsys.readouterr()

    repl.do_show_domain("")

    assert (
        "\033[96mDescription: \033[0m"
        "\033[93mGuide a hero from the village to the castle, find a sword, "
        "and defeat the dragon.\033[0m"
    ) in capsys.readouterr().out


def test_set_goal_show_goal_and_plan(capsys):
    repl = YapplaRepl(use_color=False)
    repl.do_load_domain(str(DOMAINS / "fantasy-quest-classical.yaddl.yaml"))
    repl.do_set_state("village-start")
    repl.do_set_goal("slay-dragon")
    repl.do_show_goal("")
    repl.do_plan("")

    output = capsys.readouterr().out
    assert "Goal slay-dragon: dragon_alive == 'false'" in output
    assert "PLAN" in output
    lines = output.splitlines()
    initial_index = lines.index("Initial state")
    goal_index = next(
        i for i, line in enumerate(lines[initial_index + 1:], initial_index + 1)
        if line.startswith("Goal: slay-dragon:")
    )
    plan_index = next(
        i
        for i, line in enumerate(lines[goal_index + 1:], goal_index + 1)
        if line.startswith("PLAN")
    )
    final_index = next(i for i, line in enumerate(lines[plan_index + 1:], plan_index + 1) if line == "Final state")
    assert initial_index < goal_index < plan_index < final_index
    assert lines[initial_index + 1].startswith("  ")
    assert lines[final_index + 1].startswith("  ")
    assert "travel_forest" in output
    assert "hero_location: 'village' -> 'forest'" in output
    assert "defeat_dragon" in output
    assert "dragon_alive: 'true' -> 'false'" in output
    assert "iterations; elapsed " in output
    assert " ms)" in output


def test_set_one_variable_and_show_current_state_and_goal(capsys):
    repl = YapplaRepl(use_color=False)
    repl.do_load_domain(str(DOMAINS / "fantasy-quest-classical.yaddl.yaml"))
    repl.do_set_state("village-start")
    repl.do_set_goal("slay-dragon")
    repl.do_set("hero_location castle")
    repl.do_show("")

    output = capsys.readouterr().out
    assert "Set hero_location = 'castle'" in output
    assert "Current state" in output
    assert "hero_location = 'castle'" in output
    assert "has_sword = 'false'" in output
    assert "Goal slay-dragon: dragon_alive == 'false'" in output


def test_temporal_plan_displays_initial_final_state_and_action_effects(capsys):
    repl = YapplaRepl(use_color=False)
    repl.do_load_domain(str(DOMAINS / "robotics-mission-temporal.yaddl.yaml"))
    repl.do_set_state("dock-low-battery")
    repl.do_set_goal("collect-at-dock")
    repl.do_plan("")

    output = capsys.readouterr().out
    assert "Initial state" in output
    assert "battery = 30" in output
    assert "charge_robot" in output
    assert "battery: 30 -> 100" in output
    assert "collect_sample" in output
    assert "sample_collected: 'false' -> 'true'" in output
    assert "Final state" in output
    assert "iterations; elapsed " in output
    assert " ms)" in output


def test_temporal_plan_expanded_shows_compiled_lifecycle_actions(capsys):
    repl = YapplaRepl(use_color=False)
    repl.do_load_domain(str(DOMAINS / "robotics-mission-temporal.yaddl.yaml"))
    repl.do_set_state("dock-low-battery")
    repl.do_set_goal("collect-at-dock")
    repl.do_plan("--expanded")

    output = capsys.readouterr().out
    assert "PLAN (expanded actions)" in output
    assert "start__charge_robot @ 0" in output
    assert "success__charge_robot @ 4" in output
    assert "robot_busy: 'false' -> 'true'" in output
    assert "battery: 30 -> 100" in output
    assert "start__collect_sample @ 4" in output
    assert "success__collect_sample @ 9" in output
    assert "sample_collected: 'false' -> 'true'" in output
    assert "Final state" in output
    assert "iterations; elapsed " in output
    assert " ms)" in output


def test_expanded_temporal_plan_orders_parallel_lifecycle_events(capsys):
    repl = YapplaRepl(use_color=False)
    repl.do_load_domain(str(DOMAINS / "clinic-diagnostics-parallel.yaddl.yaml"))
    repl.do_set_state("clinic-closed")
    repl.do_set_goal("diagnostic-services-ready")
    repl.do_plan("--expanded")

    output = capsys.readouterr().out
    event_lines = [
        line.strip()
        for line in output.splitlines()
        if line.strip().startswith(("1.", "2.", "3.", "4."))
    ]
    assert [line.split(" @")[0].split(". ", 1)[1] for line in event_lines] == [
        "start__load_test_backup_generator",
        "start__calibrate_blood_analyzer",
        "success__load_test_backup_generator",
        "success__calibrate_blood_analyzer",
    ]
    assert "blood_analyzer = 'ready'" in output
    assert "backup_generator = 'ready'" in output


def test_set_rejects_unknown_variable(capsys):
    repl = YapplaRepl(use_color=False)
    repl.do_load_domain(str(DOMAINS / "fantasy-quest-classical.yaddl.yaml"))

    repl.do_set("not_a_variable value")

    assert "Unknown variable 'not_a_variable'." in capsys.readouterr().err


def test_load_temporal_domain(capsys):
    repl = YapplaRepl(use_color=False)

    repl.do_load_domain(str(DOMAINS / "robotics-mission-temporal.yaddl.yaml"))
    repl.do_show_actions("")

    output = capsys.readouterr().out
    assert "[durative]" in output
    assert "charge_robot" in output
    assert repl.planner.__class__.__name__ == "TemporalPlanner"


def test_load_probabilistic_domain_selects_probabilistic_planner(capsys):
    repl = YapplaRepl(use_color=False)
    domain_path = DOMAINS / "network-troubleshooting-probabilistic.yaddl.yaml"

    repl.do_load_domain(str(domain_path))
    repl.do_set_state("internet-outage")
    repl.do_set_goal("restore-internet")
    repl.do_plan("")

    output = capsys.readouterr().out
    assert "ProbabilisticPlanner" in output
    assert "POLICY (expected_cost; goal probability 1.000" in output
    assert "iterations; elapsed " in output
    assert " ms)" in output
    assert "restart_router" in output


def test_plan_selects_probabilistic_objective_and_horizon(capsys):
    repl = YapplaRepl(use_color=False)
    repl.do_load_domain(str(DOMAINS / "network-troubleshooting-probabilistic.yaddl.yaml"))
    repl.do_set_state("internet-outage")
    repl.do_set_goal("restore-internet")

    repl.do_plan("--objective max_probability_horizon --horizon 1")

    output = capsys.readouterr().out
    assert "POLICY (max_probability_horizon; goal probability 0.950" in output
    assert "buy_new_router" in output
    assert repl.planner.objective == "max_probability_horizon"
    assert repl.planner.horizon == 1


def test_command_help_shows_plan_options_and_works_for_other_commands(capsys):
    repl = YapplaRepl(use_color=False)

    repl.onecmd("plan --help")
    repl.onecmd("show_domain --help")

    output = capsys.readouterr().out
    assert "--objective OBJECTIVE" in output
    assert "--horizon STEPS" in output
    assert "Show the loaded domain summary" in output


def test_probabilistic_policy_shows_decisions_for_multiple_states(capsys):
    repl = YapplaRepl(use_color=False)
    repl.do_load_domain(
        str(DOMAINS / "emergency-power-repair-probabilistic.yaddl.yaml")
    )
    repl.do_set_state("storm-damaged-substation")
    repl.do_set_goal("restore-emergency-power")
    repl.do_plan("")

    output = capsys.readouterr().out
    decisions = [line for line in output.splitlines() if "If " in line]
    assert len(decisions) >= 4, output
    assert "assess_generator_damage" in output
    assert "patch_generator" in output
    assert "repair_generator" in output
    assert "replace_generator" in output
    assert "0.600" in output
    assert "0.400" in output
    assert "0.700" in output
    assert "0.300" in output


def test_remote_support_state_selects_call_isp(capsys):
    repl = YapplaRepl(use_color=False)
    repl.do_load_domain(
        str(DOMAINS / "network-troubleshooting-probabilistic.yaddl.yaml")
    )
    repl.do_set_state("remote-support-required")
    repl.do_set_goal("restore-internet")
    repl.do_plan("")

    output = capsys.readouterr().out
    assert "call_isp" in output
    assert "restart_router" not in output
    assert "buy_new_router" not in output
