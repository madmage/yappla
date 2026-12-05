=========================
Probabilistic Entailment
=========================

The ``probabilistic`` entailment engine computes query probabilities by exact
possible-world enumeration. A weighted fact or rule is an independent switch:
it is either present or absent in each possible world. Unweighted clauses are
present in every world.

Syntax and example
==================

Prefix a fact or rule with a probability between zero and one, followed by
``::``:

.. code-block:: prolog

    0.8::rain.
    0.7::wet(X) :- rain.

Use the logic REPL to load these clauses and calculate a probability:

.. code-block:: text

    yappla-logic> begin_kb
    yappla-logic> 0.8::rain.
    yappla-logic> 0.7::wet(X) :- rain.
    yappla-logic> end_kb
    Added 2 clause(s).
    yappla-logic> entail wet(alice)
    P(wet(alice)) = 0.56
    Evaluated 4 possible worlds; 3 resolution steps

Use ``set_engine entailment auto`` to select ``probabilistic`` when the current
KB contains weighted clauses. Otherwise the REPL uses its selected default
engine, which can be set before loading a KB with
``set_engine entailment <name>``. Use ``list_engines`` to inspect available
engines and the selected one.

Semantics
=========

Each weighted clause has one independent Bernoulli choice per possible world.
For a probabilistic rule, this choice applies to the whole clause, across all
its variable bindings. For example:

.. code-block:: prolog

    edge(a, b).
    edge(c, d).
    0.5::parent(X, Y) :- edge(X, Y).

Both ``parent(a, b)`` and ``parent(c, d)`` have probability ``0.5``. Their
joint query also has probability ``0.5``, because both answers depend on the
same rule switch. This deliberately differs from semantics that give each
grounded rule instance an independent switch.

For each world, the engine runs the deterministic positive Horn-clause
entailment engine. It sums the probabilities of worlds where a ground query is
proved. For a query with variables, it reports each answer with the summed
probability of worlds in which that binding is proved. Multiple proofs in one
world count once, so overlapping proofs are not double-counted.

The implementation uses exact rational arithmetic for the decimal
probabilities and world weights. Probabilities ``0`` and ``1`` are handled as
always-absent and always-present clauses; they do not add worlds.

Limits
======

Exact enumeration evaluates ``2**N`` worlds for ``N`` clauses with
probabilities strictly between zero and one. The default limit is 65,536 worlds.
Set ``--max-worlds N`` on ``entail`` to change the limit. The limit prevents a
large KB from starting an unexpectedly expensive exact query.

The engine also accepts ``--max-depth`` and ``--max-answers``. If the
deterministic entailment run is truncated in any world, the probabilistic
engine raises an error instead of returning incomplete probabilities.

This version supports predicate goals and positive Horn-clause bodies. It does
not support finite-domain constraints, negation, disjunction, or conditional
probability queries. The other entailment, induction, and abduction engines
reject KBs containing weighted clauses rather than treating those clauses as
certain.

Design choices
==============

This prototype makes the following choices:

* Probabilities use the ``p::clause.`` prefix for both facts and rules.
* Each weighted clause is an independent switch; unweighted clauses are
  deterministic.
* One probabilistic rule switch is shared across every grounding of that rule.
* Inference uses exact possible-world enumeration, not sampling.
* A separate ``probabilistic`` engine reuses the existing parser, KB, and
  deterministic entailment engine. The deterministic resolver keeps its
  existing behavior.

Possible future directions
==========================

These are options for later work, not current behavior:

* **Per-grounding rule switches**: Give each variable substitution its own
  random choice. This changes correlations between answers and better matches
  some probabilistic logic languages.
* **Sampling**: Estimate probabilities from sampled worlds. This can scale to
  larger KBs, but needs confidence intervals, sample limits, and a stopping
  rule.
* **Faster exact inference**: Use binary decision diagrams, variable
  elimination, or knowledge compilation to avoid enumerating every world.
* **Richer probabilistic clauses**: Add mutually exclusive weighted
  alternatives, such as annotated disjunctions, with explicit sum-to-one rules.
* **More reasoning features**: Define semantics for finite-domain constraints,
  negation, and disjunction in probabilistic worlds.
* **Conditional queries**: Add evidence and compute probabilities such as
  ``P(query | evidence)``.
* **Other capabilities**: Decide whether induction and abduction should use
  probabilistic background knowledge, and define their objectives first.
