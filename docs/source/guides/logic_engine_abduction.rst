================================
Experimental Abductive Reasoning
================================

The logic engine registers an ``abduction`` capability adapter for the
prototype in ``yappla.experiments.abduction.abduction03``. Given background
rules, explicitly declared abducible predicates, and ground observations, it
searches for hypotheses that explain those observations at low cost.

Try a bundled example from the repository root:

.. code-block:: console

    PYTHONPATH=src python -m yappla.experiments.logic_engine.repl \
      --load-kb src/yappla/experiments/logic_engine/kbs/abduction-medical.logic.txt

.. code-block:: text

    yappla-logic> list_engines
    yappla-logic> set_engine abduction abduction
    yappla-logic> abduce not_working(alice), irritable(alice)

The bundled medical example finds ``tired(alice)`` as a low-cost explanation
for both observations. The other sample KBs cover technical support and animal
classification.

KB format and REPL usage
========================

Background facts and rules use the ordinary ``.logic.txt`` syntax. Declare
which predicate instances may be hypothesized with
``@abducible predicate/arity cost=number.``:

.. code-block:: prolog

    no_display(X) :- power_issue(X).
    no_boot(X) :- power_issue(X).
    @abducible power_issue/1 cost=2.0.

``cost`` is a non-negative number; lower values make a hypothesis preferable.
Predicates not declared abducible are not introduced as hypotheses.
Optionally, integrity constraints may be declared with
``@integrity_constraint forbidden(...).`` A candidate explanation is rejected
if the wrapped goal is provable after adding its hypotheses. Metadata
declarations are stored separately from ordinary facts and rules.

The REPL command accepts comma-separated ground observations:

.. code-block:: text

    yappla-logic> load_kb src/yappla/experiments/logic_engine/kbs/abduction-technical-support.logic.txt
    yappla-logic> abduce no_display(laptop1), no_boot(laptop1)
    Explanation 1: hypotheses: {power_issue(laptop1)}; coverage: 2; cost: 2; ...

Select one of the prototype strategies with ``--strategy``:

.. code-block:: text

    yappla-logic> abduce --strategy greedy_coverage --max-size 5 no_display(laptop1), no_boot(laptop1)
    yappla-logic> abduce --strategy branch_and_bound no_display(laptop1)
    yappla-logic> abduce --strategy beam_search --beam-width 3 no_display(laptop1)

``branch_and_bound`` is the default. ``--max-size`` limits the search and
``--beam-width`` controls beam search. These options pass through to the
prototype; ``max_size`` is interpreted inconsistently by the legacy
strategies, so treat it as an experimental search bound rather than a strict
maximum number of hypotheses.

Algorithms
==========

``greedy_coverage``
    Repeatedly selects an abducible that explains remaining observations,
    prioritizing coverage relative to hypothesis cost. This is fast, but does
    not guarantee a globally minimal explanation.

``branch_and_bound``
    Builds a relevance map by backward-chaining from observations, then
    explores combinations in a priority queue with cost lower-bound pruning.
    In the prototype this is generally the strongest choice for the bundled
    examples.

``beam_search``
    Expands partial explanations and keeps a fixed-width set of candidates at
    each depth. It can return suboptimal explanations because candidate
    generation and ranking are heuristic; the experiment's Markdown notes
    this known limitation.

The implementation also includes a small SLD-style entailment checker,
candidate grounding, explanation coverage, caching, and integrity checks.
Hypotheses are represented as ground atoms and ranked by summed declared
cost.

References
----------

* `Abductive reasoning <https://en.wikipedia.org/wiki/Abductive_reasoning>`_
* `Logic programming <https://en.wikipedia.org/wiki/Logic_programming>`_
* `Branch and bound <https://en.wikipedia.org/wiki/Branch_and_bound>`_
* `Beam search <https://en.wikipedia.org/wiki/Beam_search>`_

Current limitations
===================

This is an experimental adapter to a legacy string-term prototype, not a
complete abductive logic programming system. The adapter supports flat
lowercase constants and numbers; nested terms and constrained rule bodies are
rejected. Abduction observations must be ground. Negation-as-failure does not
have complete abductive semantics: the prototype's tests and analysis files
document cases where negative observations are treated vacuously or remain
unexplained. Beam search may be suboptimal. The prototype's test suite passes,
but a passing suite does not remove these documented algorithmic limitations.

Future work
===========

* Use the logic engine's shared term and constraint representations rather
  than translating to string-based legacy terms.
* Define and implement explicit semantics for negative observations and
  negation-as-failure during explanation search.
* Make search limits consistent across strategies and report when a limit
  truncates exploration.
* Improve beam candidate ordering and add optimality/quality comparisons
  across strategies.
* Add evaluation metrics, explanation provenance, and examples with
  integrity constraints.
