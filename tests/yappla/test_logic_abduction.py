from pathlib import Path

import pytest

from yappla.experiments.abduction.abduction03 import (
    AbductiveReasoner,
    KnowledgeBase as AbductionKnowledgeBase,
)
from yappla.experiments.logic_engine.abduction import AbductionReasoningEngine, parse_observations
from yappla.experiments.logic_engine.knowledge_base import KnowledgeBase
from yappla.experiments.logic_engine.multi_engine import ReasoningMultiEngine
from yappla.experiments.logic_engine.repl import LogicEngineREPL


KBS = Path(__file__).parents[2] / "src" / "yappla" / "experiments" / "logic_engine" / "kbs"


@pytest.mark.parametrize(
    ("kb_name", "observations", "expected_hypotheses", "expected_cost", "coverage"),
    [
        (
            "abduction-medical.logic.txt",
            "not_working(alice), irritable(alice)",
            {"tired(alice)"},
            1.0,
            2,
        ),
        (
            "abduction-technical-support.logic.txt",
            "no_display(laptop1), no_boot(laptop1), slow_performance(laptop1)",
            {"power_issue(laptop1)", "malware(laptop1)"},
            3.0,
            3,
        ),
        (
            "abduction-animal.logic.txt",
            "has_feathers(tweety), flies(tweety)",
            {"bird(tweety)"},
            1.0,
            2,
        ),
    ],
)
def test_bundled_abduction_kbs_find_expected_explanations(
    kb_name, observations, expected_hypotheses, expected_cost, coverage
):
    kb = KnowledgeBase.from_file(KBS / kb_name)

    explanations = AbductionReasoningEngine(kb).abduce(observations)

    assert explanations
    best = explanations[0]
    assert {str(hypothesis) for hypothesis in best.hypotheses} == expected_hypotheses
    assert best.cost == expected_cost
    assert len(best.covered_observations) == coverage


@pytest.mark.parametrize(
    ("strategy", "expected_tired"),
    [("greedy_coverage", True), ("branch_and_bound", True), ("beam_search", False)],
)
def test_abduction_dispatcher_runs_each_prototype_strategy(strategy, expected_tired):
    kb = KnowledgeBase.from_file(KBS / "abduction-medical.logic.txt")
    engine = ReasoningMultiEngine([AbductionReasoningEngine(kb)])

    explanations = engine.abduce(
        "not_working(alice), irritable(alice)", engine="abduction", strategy=strategy, beam_width=3
    )

    assert explanations
    hypotheses = {str(hypothesis) for hypothesis in explanations[0].hypotheses}
    if expected_tired:
        assert hypotheses == {"tired(alice)"}
    else:
        assert hypotheses <= {"tired(alice)", "sick(alice)", "stressed(alice)", "injured(alice)"}


def test_abduction_repl_lists_selects_and_runs_abduction_engine(capsys):
    repl = LogicEngineREPL(use_color=False)
    repl.do_load_kb(str(KBS / "abduction-technical-support.logic.txt"))
    repl.do_list_engines("")
    repl.do_set_engine("abduction abduction")
    repl.do_abduce("no_display(laptop1), no_boot(laptop1), slow_performance(laptop1)")

    output = capsys.readouterr().out
    assert "abduce uses abduction (selected: abduction)" in output
    assert "abduction: Cost-ranked explanations" in output
    assert "abduction engine: abduction" in output
    assert "power_issue(laptop1)" in output
    assert "malware(laptop1)" in output
    assert "cost: 3" in output
    assert "Abduction: " in output
    assert "elapsed " in output
    assert " ms" in output


def test_abduction_observation_parser_accepts_ground_negated_observations():
    observations = parse_observations("has_feathers(tweety), not flies(tweety)")

    assert [str(observation) for observation in observations] == [
        "has_feathers(tweety)",
        "not flies(tweety)",
    ]


def test_abduction_rejects_non_ground_and_nested_observations():
    kb = KnowledgeBase.from_file(KBS / "abduction-animal.logic.txt")
    engine = AbductionReasoningEngine(kb)

    with pytest.raises(ValueError, match="flat terms"):
        engine.abduce("has_feathers(f(tweety))")
    with pytest.raises(ValueError, match="ground"):
        engine.abduce("has_feathers(X)")


def test_abduction_validates_strategy_and_search_bounds():
    kb = KnowledgeBase.from_file(KBS / "abduction-medical.logic.txt")
    engine = AbductionReasoningEngine(kb)

    with pytest.raises(ValueError, match="Unknown abduction strategy"):
        engine.abduce("not_working(alice)", strategy="unsupported")
    with pytest.raises(ValueError, match="max_size must be positive"):
        engine.abduce("not_working(alice)", max_size=0)


@pytest.mark.parametrize(
    "constraint",
    ["@integrity_constraint cause(alice).", "integrity_constraint(cause(alice))."],
)
def test_abduction_respects_integrity_constraints(constraint):
    kb = KnowledgeBase.from_text(
        "symptom(alice) :- cause(alice).\n"
        "abducible(cause, 1, 1.0).\n"
        f"{constraint}\n"
    )

    explanations = AbductionReasoningEngine(kb).abduce("symptom(alice)")

    assert explanations == []
    assert kb.clauses_for("integrity_constraint", 1) == ()
    assert len(kb.metadata_for("integrity_constraint")) == 1


def test_abduction_accepts_directive_syntax_and_decimal_cost():
    kb = KnowledgeBase.from_text(
        "symptom(alice) :- cause(alice).\n"
        "@abducible cause/1 cost=1.5.\n"
    )

    explanations = AbductionReasoningEngine(kb).abduce("symptom(alice)")

    assert explanations
    assert {str(hypothesis) for hypothesis in explanations[0].hypotheses} == {"cause(alice)"}
    assert explanations[0].cost == 1.5


def test_abduction_kb_metadata_is_not_loaded_as_background_facts():
    kb = KnowledgeBase.from_file(KBS / "abduction-medical.logic.txt")
    engine = AbductionReasoningEngine(kb)
    abductive_kb = AbductionKnowledgeBase()
    abducer = AbductiveReasoner(abductive_kb)
    engine._populate(abductive_kb, abducer)

    assert all(fact.predicate != "abducible" for fact in abductive_kb.facts)
    assert ("tired", 1) in abducer.abducibles
