from pathlib import Path

import pytest

from yappla.experiments.logic_engine.entailment import EntailmentEngine
from yappla.experiments.logic_engine.constrained_entailment import ConstrainedEntailmentEngine
from yappla.experiments.logic_engine.constraints import NotEqualConstraint
from yappla.experiments.logic_engine.knowledge_base import KnowledgeBase
from yappla.experiments.logic_engine.multi_engine import ReasoningMultiEngine
from yappla.experiments.logic_engine.parser import (
    LogicSyntaxError,
    MetadataDirective,
    parse_clause,
    parse_goals,
    parse_statement,
)
from yappla.experiments.logic_engine.repl import LogicEngineREPL
from yappla.experiments.logic_engine.search import FiniteDomainSearch
from yappla.experiments.logic_engine.terms import Atom, Compound, Variable, render, unify


KBS = Path(__file__).parents[2] / "src" / "yappla" / "experiments" / "logic_engine" / "kbs"


def _engine(kb="family.logic.txt"):
    knowledge_base = KnowledgeBase.from_file(KBS / kb)
    return EntailmentEngine(knowledge_base)


def test_family_domain_answers_recursive_query():
    result = _engine().query("ancestor(alice, X)")

    assert {render(answer["X"]) for answer in result.answers} == {"bob", "carol", "dana", "eric"}
    assert result.entailed


def test_entailment_supports_conjunction_and_nested_terms():
    knowledge_base = KnowledgeBase.from_text(
        "parent(alice, bob).\n"
        "parent(bob, carol).\n"
        "ancestor(X, Y) :- parent(X, Z), parent(Z, Y).\n"
        "wrapped(f(alice)).\n"
    )
    engine = EntailmentEngine(knowledge_base)

    result = engine.query("parent(alice, X), parent(X, carol)")
    nested = engine.query("wrapped(f(alice))")

    assert len(result.answers) == 1
    assert render(result.answers[0]["X"]) == "bob"
    assert nested.entailed


def test_entailment_checks_arity_and_reports_unprovable_goal():
    result = _engine().query("parent(alice)")

    assert not result.entailed
    assert result.answers == ()


def test_query_parser_gives_each_anonymous_variable_its_own_identity():
    goals = parse_goals("pair(_, _)")

    assert goals[0].arguments[0] != goals[0].arguments[1]


def test_unification_rejects_recursive_bindings():
    variable = Variable.create("X")
    recursive_term = Compound("f", (variable,))

    assert unify(variable, recursive_term, {}) is None


def test_recursive_clauses_are_standardized_apart_per_use():
    knowledge_base = KnowledgeBase.from_text(
        "edge(a, b).\n"
        "edge(b, c).\n"
        "path(X, Y) :- edge(X, Y).\n"
        "path(X, Y) :- edge(X, Z), path(Z, Y).\n"
    )
    result = EntailmentEngine(knowledge_base).query("path(a, Y)")

    assert {render(answer["Y"]) for answer in result.answers} == {"b", "c"}


def test_parser_rejects_malformed_clause():
    with pytest.raises(LogicSyntaxError):
        parse_clause("parent(alice, ).")


def test_metadata_directives_are_separate_from_logic_clauses():
    knowledge_base = KnowledgeBase.from_text(
        "@abducible sick/1 cost=2.0.\n"
        "@positive father(arthur, beth).\n"
        "@negative father(diana, erin).\n"
        "@mode parent(+,-).\n"
        "@mode relative(+,?).\n"
        "mode(parent, io).\n"
    )

    assert len(knowledge_base) == 0
    assert knowledge_base.clauses_for("abducible", 3) == ()
    assert knowledge_base.clauses_for("positive_example", 1) == ()
    assert knowledge_base.clauses_for("mode", 2) == ()
    assert [item.name for item in knowledge_base.metadata] == [
        "abducible",
        "positive",
        "negative",
        "mode",
        "mode",
        "mode",
    ]
    assert knowledge_base.metadata_for("abducible")[0].arguments[2].value == 2.0
    assert not EntailmentEngine(knowledge_base).query("abducible(sick, 1, 2.0)").entailed
    assert isinstance(parse_statement("@positive father(arthur, beth)."), MetadataDirective)
    with pytest.raises(LogicSyntaxError, match="Metadata declarations"):
        parse_clause("@positive father(arthur, beth).")


def test_answer_limit_marks_result_as_truncated():
    result = _engine().query("ancestor(alice, X)", max_answers=1)

    assert len(result.answers) == 1
    assert result.truncated


def test_max_depth_is_validated_and_bounds_recursive_search():
    with pytest.raises(ValueError, match="must be positive"):
        _engine().query("ancestor(alice, X)", max_depth=0)

    result = _engine().query("ancestor(alice, X)", max_depth=1)
    assert result.truncated


def test_multi_engine_dispatches_only_registered_subengines():
    engine = ReasoningMultiEngine([_engine()])

    assert engine.available_engines == ["simple"]
    assert engine.engines_for("entailment") == ["simple"]
    assert engine.query("parent(alice, bob)", engine="simple").entailed
    assert engine.query("parent(alice, bob)", engine="entailment").entailed
    with pytest.raises(ValueError, match="not available"):
        engine.query("parent(alice, bob)", engine="abduction")


def test_constrained_entailment_branches_finite_domains_and_checks_inequality():
    knowledge_base = KnowledgeBase.from_text(
        "different(X, Y) :- X in {red, blue}, Y in {red, blue}, X != Y.\n"
        "number(N) :- N in 1..3.\n"
    )
    engine = ConstrainedEntailmentEngine(knowledge_base)

    pairs = engine.query("different(X, Y)")
    numbers = engine.query("number(N)")

    assert {(render(answer["X"]), render(answer["Y"])) for answer in pairs.answers} == {
        ("red", "blue"),
        ("blue", "red"),
    }
    assert {render(answer["N"]) for answer in numbers.answers} == {"1", "2", "3"}
    assert issubclass(ConstrainedEntailmentEngine, EntailmentEngine)


def test_simple_entailment_explicitly_rejects_constraint_syntax():
    with pytest.raises(ValueError, match="does not support finite-domain constraints"):
        _engine().query("X in {red, blue}")


def test_search_api_works_independently_for_finite_domain_labeling():
    first = Variable.create("A")
    second = Variable.create("B")
    search = FiniteDomainSearch()

    solutions = search.search(
        {first: {Atom("red"), Atom("blue")}, second: {Atom("red"), Atom("blue")}},
        [NotEqualConstraint(first, second)],
    )

    assert len(solutions) == 2
    assert all(solution["A"] != solution["B"] for solution in solutions)


def test_search_api_optimizes_objective_over_propagated_solutions():
    first = Variable.create("A")
    second = Variable.create("B")
    search = FiniteDomainSearch()

    solutions = search.search(
        {first: {Atom("red"), Atom("blue")}, second: {Atom("red"), Atom("blue")}},
        [NotEqualConstraint(first, second)],
        objective=lambda assignment: int(assignment["A"] == Atom("red")),
    )

    assert len(solutions) == 1
    assert solutions[0]["A"] == Atom("red")


def test_logic_repl_loads_kb_and_entails_goal(capsys):
    repl = LogicEngineREPL(use_color=False)

    repl.do_load_kb(str(KBS / "family.logic.txt"))
    repl.do_entail("ancestor(alice, X)")

    output = capsys.readouterr().out
    assert "Loaded family.logic.txt" in output
    assert "X = bob" in output
    assert "X = eric" in output
    assert "resolution steps" in output


@pytest.mark.parametrize(
    ("kb_name", "doc_fragment", "query", "expected_answers"),
    [
        ("family.logic.txt", "Family relationships", "ancestor(alice, X)", 4),
        ("clinic.logic.txt", "Toy symptoms", "needs_review(Patient)", 1),
        ("robotics.logic.txt", "Workshop connectivity", "can_reach(robot_1, Place)", 4),
        ("university.logic.txt", "Students, completed courses", "can_take(mira, Course)", 1),
    ],
)
def test_bundled_kbs_have_docs_and_example_queries(
    capsys, kb_name, doc_fragment, query, expected_answers
):
    repl = LogicEngineREPL(use_color=False)

    repl.do_load_kb(str(KBS / kb_name))
    repl.do_entail(query)

    output = capsys.readouterr().out
    assert doc_fragment in output
    assert len(_engine(kb_name).query(query).answers) == expected_answers


def test_color_constraints_test_kb_runs_through_constrained_engine():
    kb = KnowledgeBase.from_file(KBS / "test-constraints-coloring.logic.txt")
    engine = ConstrainedEntailmentEngine(kb)

    pairs = engine.query("valid_pair(A, B)")
    colorings = engine.query("valid_coloring(A, B, C)")

    assert len(pairs.answers) == 6
    assert len(colorings.answers) == 6


def test_numeric_constraints_test_kb_runs_through_constrained_engine():
    kb = KnowledgeBase.from_file(KBS / "test-constraints-scheduling.logic.txt")
    engine = ConstrainedEntailmentEngine(kb)

    result = engine.query("schedule(PersonA, SlotA, PersonB, SlotB)")

    assert len(result.answers) == 12
    assert all(answer["PersonA"] != answer["PersonB"] for answer in result.answers)
    assert all(answer["SlotA"] != answer["SlotB"] for answer in result.answers)


def test_logic_repl_lists_available_and_candidate_engines(capsys):
    repl = LogicEngineREPL(use_color=False)
    repl.do_load_kb(str(KBS / "family.logic.txt"))
    repl.do_list_engines("")

    output = capsys.readouterr().out
    assert "entail uses entailment (selected: simple)" in output
    assert "  * simple: Positive Horn-clause entailment" in output
    assert "constrained:" in output
    assert "finite-domain-constraints" in output
    assert "Switch with: set_engine entailment <name|auto>" in output
    assert "induce uses induction (selected: top_down)" in output
    assert "  * top_down:" in output
    assert "inverse_entailment:" in output
    assert "abduce uses abduction (selected: abduction)" in output


def test_logic_repl_entail_command(capsys):
    repl = LogicEngineREPL(use_color=False)
    repl.do_load_kb(str(KBS / "family.logic.txt"))

    assert repl.prompt == "yappla-logic> "
    repl.onecmd("entail parent(alice, X)")

    output = capsys.readouterr().out
    assert "X = bob" in output
    assert "resolution steps; elapsed " in output
    assert " ms" in output
    assert not hasattr(repl, "do_query")


def test_simple_entailment_retrieves_nested_term_with_variables(capsys):
    repl = LogicEngineREPL(use_color=False)
    repl.do_kb("something(some(a), n).")

    repl.do_entail("something(X, Y)")

    output = capsys.readouterr().out
    assert "X = some(a), Y = n" in output
    assert "does not support finite-domain constraints" not in output


def test_logic_repl_colors_command_and_engine_names(capsys):
    repl = LogicEngineREPL(use_color=True)
    repl.do_list_engines("")

    output = capsys.readouterr().out
    assert "\033[96mentail\033[0m uses entailment" in output
    assert "\033[96minduce\033[0m" in output
    assert "\033[96mabduce\033[0m" in output
    assert "  * \033[93msimple\033[0m:" in output
    assert "(selected: \033[93msimple\033[0m)" in output


def test_engines_alias_is_not_registered():
    repl = LogicEngineREPL(use_color=False)

    assert not hasattr(repl, "do_engines")


def test_induction_strategies_are_registered_and_top_down_runs_in_repl(capsys):
    repl = LogicEngineREPL(use_color=False)
    repl.do_load_kb(str(KBS / "induction-father.logic.txt"))
    repl.do_set_engine("induction top_down")
    repl.do_induce("father")

    output = capsys.readouterr().out
    assert "induction engine: top_down" in output
    assert "father(X0, X1) :-" in output
    assert "male(X0)" in output
    assert "parent(X0, " in output
    assert "Induction: " in output
    assert "elapsed " in output
    assert " ms" in output
    assert set(repl.engine.engines_for("induction")) == {
        "top_down",
        "bottom_up",
        "inverse_entailment",
    }


def test_father_induction_rule_covers_positive_and_excludes_negative_examples():
    from yappla.experiments.induction.induction11 import CoverageComputer
    from yappla.experiments.logic_engine.induction import InductionStrategyEngine

    kb = KnowledgeBase.from_file(KBS / "induction-father.logic.txt")
    engine = InductionStrategyEngine(kb, "top_down")
    positives, negatives, _ = engine._read_induction_data("father")
    background = engine._background_knowledge_base()
    rules = engine.induce("father")
    coverage = CoverageComputer()

    covered_positives = set().union(
        *(coverage.compute_coverage(rule, positives, background) for rule in rules)
    )
    covered_negatives = set().union(
        *(coverage.compute_coverage(rule, negatives, background) for rule in rules)
    )

    assert covered_positives == set(positives)
    assert not covered_negatives


@pytest.mark.parametrize(
    "strategy", ["top_down", "bottom_up", "inverse_entailment"]
)
def test_all_induction_strategies_accept_labeled_kb_data(strategy):
    from yappla.experiments.logic_engine.induction import InductionStrategyEngine

    kb = KnowledgeBase.from_file(KBS / "induction-father.logic.txt")
    engine = InductionStrategyEngine(kb, strategy)

    rules = engine.induce("father", max_bottom_depth=1)

    assert isinstance(rules, list)


def test_logic_repl_reports_kb_syntax_errors(capsys, tmp_path):
    malformed = tmp_path / "broken.logic.txt"
    malformed.write_text("parent(alice, bob)\n", encoding="utf-8")
    repl = LogicEngineREPL(use_color=False)

    repl.do_load_kb(str(malformed))

    assert "must end with a period" in capsys.readouterr().err


def test_logic_repl_adds_single_clause_and_shows_kb(capsys):
    repl = LogicEngineREPL(use_color=False)

    repl.do_kb("parent(alice, bob).")
    repl.do_show_kb("")
    repl.do_entail("parent(alice, X)")

    output = capsys.readouterr().out
    assert "Added clause: parent(alice, bob)." in output
    assert "parent(alice, bob)." in output
    assert "X = bob" in output


def test_show_kb_displays_colored_documentation(capsys):
    repl = LogicEngineREPL(use_color=True)
    repl.knowledge_base = KnowledgeBase.from_text(
        "%! Description: A family knowledge base.\n"
        "parent(alice, bob).\n"
        "@abducible cause/1 cost=1.5.\n"
        "@positive father(alice, bob).\n"
        "@mode parent(+,-).\n"
    )

    repl.do_show_kb("")

    output = capsys.readouterr().out
    assert "\033[96mKB description:\033[0m" in output
    assert "\033[93m  Description: A family knowledge base.\033[0m" in output
    assert "\033[96mMetadata:\033[0m" in output
    assert "@abducible cause/1 cost=1.5." in output
    assert "@positive father(alice, bob)." in output
    assert "@mode parent(+,-)." in output
    assert "abducible(" not in output
    assert "positive_example(" not in output
    assert "parent(alice, bob)." in output


def test_logic_repl_collects_multiple_clauses_until_end_kb(capsys):
    repl = LogicEngineREPL(use_color=False)

    repl.onecmd("begin_kb")
    repl.onecmd("parent(alice, bob).")
    repl.onecmd("parent(bob, carol).")
    repl.onecmd("ancestor(X, Y) :- parent(X, Y).")
    repl.onecmd("@abducible cause/1 cost=1.0.")
    repl.onecmd("end_kb")
    repl.do_entail("ancestor(alice, X)")

    output = capsys.readouterr().out
    assert "Added 3 clause(s) and 1 metadata declaration(s)." in output
    assert len(repl.knowledge_base) == 3
    assert len(repl.knowledge_base.metadata) == 1
    assert "X = bob" in output


def test_logic_repl_loads_cli_kb_option(capsys, monkeypatch):
    from yappla.experiments.logic_engine.repl import main

    repl_inputs = []
    monkeypatch.setattr(
        LogicEngineREPL, "cmdloop", lambda self: repl_inputs.append(self.onecmd("exit"))
    )
    main(["--load-kb", str(KBS / "family.logic.txt")])

    assert "Loaded family.logic.txt" in capsys.readouterr().out
    assert repl_inputs == [True]


def test_logic_repl_does_not_partially_add_invalid_batch(capsys):
    repl = LogicEngineREPL(use_color=False)

    repl.do_begin_kb("")
    repl.onecmd("parent(alice, bob).")
    repl.onecmd("parent(bob, ).")
    repl.do_end_kb("")
    repl.do_show_kb("")

    output = capsys.readouterr()
    assert "Could not add collected KB" in output.err
    assert "Knowledge base is empty." in output.out


def test_logic_repl_batch_accepts_clause_matching_a_command_name():
    repl = LogicEngineREPL(use_color=False)

    repl.onecmd("begin_kb")
    repl.onecmd("entail(knowledge).")
    repl.onecmd("end_kb")

    assert len(repl.knowledge_base) == 1


def test_logic_repl_selects_constrained_entailment_engine(capsys):
    repl = LogicEngineREPL(use_color=False)
    repl.onecmd("begin_kb")
    repl.onecmd("different(X, Y) :- X in {red, blue}, Y in {red, blue}, X != Y.")
    repl.onecmd("end_kb")
    repl.onecmd("set_engine entailment constrained")
    repl.onecmd("entail different(X, Y)")

    assert repl.active_engine == "constrained"
    output = capsys.readouterr().out
    assert "entailment engine: constrained" in output
    assert "X = blue, Y = red" in output
    assert "X = red, Y = blue" in output


def test_set_engine_allows_preselecting_defaults_before_loading_a_kb(capsys):
    repl = LogicEngineREPL(use_color=False)

    repl.do_set_engine("entailment constrained")
    repl.do_set_engine("induction inverse_entailment")
    repl.do_set_engine("abduction abduction")
    repl.do_load_kb(str(KBS / "family.logic.txt"))

    assert repl.active_engine == "constrained"
    assert repl.active_induction_engine == "inverse_entailment"
    assert repl.active_abduction_engine == "abduction"
    assert "Loaded family.logic.txt" in capsys.readouterr().out


def test_set_engine_auto_requires_a_loaded_kb(capsys):
    repl = LogicEngineREPL(use_color=False)

    repl.do_set_engine("entailment auto")

    assert "Load or create a KB" in capsys.readouterr().err


def test_set_engine_auto_selects_by_kb_features(capsys):
    repl = LogicEngineREPL(use_color=False)
    repl.do_kb("different(X, Y) :- X in {red, blue}, Y in {red, blue}, X != Y.")
    repl.do_set_engine("entailment auto")

    assert repl.active_engine == "constrained"
    assert "entailment engine: constrained" in capsys.readouterr().out


def test_set_engine_auto_rejects_incompatible_kb_features(capsys):
    repl = LogicEngineREPL(use_color=False)
    repl.do_kb("0.5::rain(X) :- X in {red, blue}.")

    repl.do_set_engine("entailment auto")

    assert "no registered engine supports" in capsys.readouterr().err.lower()


def test_kb_loading_does_not_auto_select_without_explicit_auto(capsys):
    repl = LogicEngineREPL(use_color=False)
    repl.do_kb("0.5::rain.")

    assert repl.active_engine == "simple"
    assert "Added clause" in capsys.readouterr().out


def test_logic_repl_rejects_unavailable_engine_for_capability(capsys):
    repl = LogicEngineREPL(use_color=False)
    repl.do_load_kb(str(KBS / "family.logic.txt"))

    repl.do_set_engine("entailment abduction")

    assert "Unknown engine 'abduction' for entailment" in capsys.readouterr().err
