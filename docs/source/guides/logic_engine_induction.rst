===========================
Experimental Rule Induction
===========================

The logic engine exposes the existing induction prototype in
``yappla.experiments.induction.induction11`` through three registered
``induction`` capability engines. Induction is distinct from entailment:
``query`` asks whether a goal follows from a KB, while ``induce`` searches for
rules that explain labeled examples given background knowledge.

Try the examples from a source checkout:

.. code-block:: console

    yappla-logic-repl --load-kb src/yappla/experiments/logic_engine/kbs/induction-father.logic.txt

.. code-block:: text

    yappla-logic> list_engines
    yappla-logic> set_engine induction top_down
    yappla-logic> induce father

Bundled datasets are
``induction-father.logic.txt`` and ``induction-grandparent.logic.txt`` in the
logic engine's ``kbs`` directory. The father example is the introductory
working example. The grandparent KB is a harder multi-step experiment; the
prototype may return incomplete rules for it, so check the output against the
labeled examples rather than assuming it learned the intended relation.

KB format
=========

Add background facts/rules alongside these three metadata declarations:

``@positive target(...).``
    A positive labeled example of the target predicate.

``@negative target(...).``
    A negative labeled example of the target predicate.

``@mode predicate(+,-,?).``
    Declares how literals for a background predicate may be generated.
    ``+`` means use an existing variable, ``-`` creates a new variable, and
    ``?`` permits either. For example, ``@mode parent(+,-).`` allows an
    existing first argument and a fresh second argument.

These declarations are KB metadata, not ordinary predicates. ``show_kb``
lists them separately from background facts and rules.

Example:

.. code-block:: prolog

    parent(arthur, beth).
    male(arthur).
    @positive father(arthur, beth).
    @negative father(diana, beth).
    @mode parent(+,-).
    @mode male(+).

Use ``induce father`` to induce rules for that target. The target name filters
the example wrappers; the prototype derives its arity from those examples.
``--max-body-length`` limits top-down refinement (default 5), and
``--max-bottom-depth`` limits construction of the inverse-entailment bottom
clause (default 2). The active induction strategy is independent of the
selected entailment engine.

Algorithms
==========

``top_down``
    A FOIL-style greedy covering strategy. It starts with a general target
    rule, adds body literals selected from mode declarations, and favors
    refinements that cover positive examples while excluding negative ones.
    This is the most useful starting point for the bundled examples.

``bottom_up``
    A GOLEM-style least-general-generalization experiment. The current
    implementation builds a candidate body from facts related to an example,
    then checks its coverage. The legacy prototype's README notes that it
    commonly returns no rules; treat an empty result as an experimental
    limitation, not proof that no hypothesis exists.

``inverse_entailment``
    A Progol-style prototype that constructs a bottom clause and searches
    generalizations with a bounded beam. It can be computationally expensive
    as the connected background grows. Lowering ``--max-bottom-depth`` may
    help, but does not guarantee fast execution.

References
----------

* `Inductive logic programming <https://en.wikipedia.org/wiki/Inductive_logic_programming>`_
* `FOIL (inductive logic programming) <https://en.wikipedia.org/wiki/Inductive_logic_programming#FOIL>`_
* `Beam search <https://en.wikipedia.org/wiki/Beam_search>`_

Current limitations
===================

This is an experimental adapter, not a production ILP system. The underlying
prototype uses its own string-based atom representation. The adapter rejects
nested background terms and constrained rules rather than silently converting
them; constants must be lowercase atoms or numbers. Mode handling is
incomplete, the legacy entailment checker has a small fixed proof-depth limit,
and results should be checked against the examples and domain before use.

Future work
===========

* Replace string-based legacy terms with the logic engine's shared term model.
* Add validation for mode arities and explicit diagnostics for unsupported KB
  constructs.
* Bound inverse-entailment work by candidate count/time and improve its
  bottom-clause construction.
* Implement proper least-general-generalization across multiple examples and
  improve bottom-up coverage.
* Add independent evaluation metrics, rule provenance, and held-out examples.
