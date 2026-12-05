from decimal import Decimal
from fractions import Fraction

import pytest

from yappla.experiments.logic_engine.abduction import AbductionReasoningEngine
from yappla.experiments.logic_engine.constrained_entailment import ConstrainedEntailmentEngine
from yappla.experiments.logic_engine.entailment import EntailmentEngine
from yappla.experiments.logic_engine.induction import InductionStrategyEngine
from yappla.experiments.logic_engine.knowledge_base import KnowledgeBase
from yappla.experiments.logic_engine.parser import LogicSyntaxError, parse_clause
from yappla.experiments.logic_engine.probabilistic_entailment import ProbabilisticEntailmentEngine
from yappla.experiments.logic_engine.repl import LogicEngineREPL
from yappla.experiments.logic_engine.terms import render


def test_parser_reads_probabilities_on_facts_and_rules():
    fact = parse_clause("0.80::rain.")
    rule = parse_clause("0.7::wet(X) :- rain, outside(X).")

    assert fact.probability == Decimal("0.80")
    assert fact.body == ()
    assert rule.probability == Decimal("0.7")
    assert len(rule.body) == 2


@pytest.mark.parametrize("source", ["-0.1::rain.", "1.1::rain.", "1.2::wet(X) :- rain."])
def test_parser_rejects_probabilities_outside_zero_to_one(source):
    with pytest.raises(LogicSyntaxError, match="between 0 and 1"):
        parse_clause(source)


def test_possible_worlds_combine_overlapping_proofs_without_double_counting():
    knowledge_base = KnowledgeBase.from_text(
        "0.5::rain.\n" "0.2::sprinkler.\n" "wet :- rain.\n" "wet :- sprinkler.\n"
    )

    result = ProbabilisticEntailmentEngine(knowledge_base).query("wet")

    assert result.probability == Fraction(3, 5)
    assert result.worlds_evaluated == 4
    assert result.entailed


def test_probabilistic_rule_switch_is_shared_across_groundings():
    knowledge_base = KnowledgeBase.from_text(
        "edge(a, b).\n" "edge(c, d).\n" "0.5::parent(X, Y) :- edge(X, Y).\n"
    )
    engine = ProbabilisticEntailmentEngine(knowledge_base)

    answers = engine.query("parent(X, Y)").answers
    joint = engine.query("parent(a, b), parent(c, d)")

    assert {
        (render(answer.bindings["X"]), render(answer.bindings["Y"])): answer.probability
        for answer in answers
    } == {("a", "b"): Fraction(1, 2), ("c", "d"): Fraction(1, 2)}
    assert joint.probability == Fraction(1, 2)


def test_variable_query_reports_probability_for_each_binding():
    knowledge_base = KnowledgeBase.from_text("0.25::color(red).\n" "0.5::color(blue).\n")

    answers = ProbabilisticEntailmentEngine(knowledge_base).query("color(Color)").answers

    assert {render(answer.bindings["Color"]): answer.probability for answer in answers} == {
        "blue": Fraction(1, 2),
        "red": Fraction(1, 4),
    }


def test_unbound_answer_bindings_merge_across_possible_worlds():
    knowledge_base = KnowledgeBase.from_text(
        "base.\n" "item(X) :- base.\n" "0.5::noise(a).\n" "0.5::noise(b).\n"
    )

    answers = ProbabilisticEntailmentEngine(knowledge_base).query("item(Y)").answers

    assert len(answers) == 1
    assert render(answers[0].bindings["Y"]) == "X"
    assert answers[0].probability == 1


def test_probability_zero_and_one_clauses_do_not_create_extra_worlds():
    knowledge_base = KnowledgeBase.from_text("0::never.\n" "1::always.\n" "0.25::sometimes.\n")
    engine = ProbabilisticEntailmentEngine(knowledge_base)

    never = engine.query("never")
    always = engine.query("always")
    sometimes = engine.query("sometimes")

    assert never.probability == 0
    assert always.probability == 1
    assert sometimes.probability == Fraction(1, 4)
    assert never.worlds_evaluated == 2


def test_exact_engine_enforces_world_limit():
    knowledge_base = KnowledgeBase.from_text("0.5::a.\n0.5::b.\n0.5::c.\n")

    with pytest.raises(ValueError, match="8 possible worlds"):
        ProbabilisticEntailmentEngine(knowledge_base).query("a", max_worlds=4)


def test_exact_engine_rejects_truncated_world_results():
    knowledge_base = KnowledgeBase.from_text("item(a).\nitem(b).\n0.5::switch.\n")

    with pytest.raises(ValueError, match="increase max_depth or max_answers"):
        ProbabilisticEntailmentEngine(knowledge_base).query("item(X)", max_answers=1)


def test_deterministic_entailment_rejects_probabilistic_clauses():
    knowledge_base = KnowledgeBase.from_text("0.5::rain.\n")

    with pytest.raises(ValueError, match="select the 'probabilistic' engine"):
        EntailmentEngine(knowledge_base).query("rain")
    with pytest.raises(ValueError, match="select the 'probabilistic' engine"):
        ConstrainedEntailmentEngine(knowledge_base).query("rain")


def test_induction_and_abduction_reject_probabilistic_clauses():
    knowledge_base = KnowledgeBase.from_text("0.5::rain.\n")

    with pytest.raises(ValueError, match="does not support probabilistic clauses"):
        InductionStrategyEngine(knowledge_base, "top_down").induce("target")
    with pytest.raises(ValueError, match="does not support probabilistic clauses"):
        AbductionReasoningEngine(knowledge_base).abduce("rain")


def test_repl_auto_selects_and_displays_probabilistic_entailment(capsys):
    repl = LogicEngineREPL(use_color=False)
    repl.do_begin_kb("")
    repl.onecmd("0.8::rain.")
    repl.do_end_kb("")
    repl.do_set_engine("entailment auto")
    repl.do_show_kb("")
    repl.do_entail("rain")

    output = capsys.readouterr().out
    assert repl.active_engine == "probabilistic"
    assert "0.8::rain()." in output
    assert "P(rain) = 0.8" in output
    assert "Evaluated 2 possible worlds" in output
    assert "resolution steps; elapsed " in output
    assert " ms" in output
