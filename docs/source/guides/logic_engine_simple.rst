==========================
Simple Entailment Engine
==========================

The ``simple`` engine is the baseline positive Horn-clause reasoner in
``yappla.experiments.logic_engine``. It determines whether a goal follows from
facts and rules and returns bindings for query variables.

Algorithm
=========

The engine uses **depth-first SLD resolution** (Selective Linear Definite
clause resolution), a standard proof procedure for Horn clauses:

1. Select the leftmost pending goal.
2. Find KB clauses whose head has the same predicate and arity.
3. Standardize a candidate clause's variables apart, then unify its head with
   the selected goal.
4. On successful unification, replace the selected goal with the clause body
   and continue recursively. A fact has an empty body, so it simply removes
   the matching goal.
5. When no goals remain, return the resulting bindings. Backtrack through
   alternative clauses to find further answers.

Unification includes an occurs check, preventing cyclic bindings such as
``X = f(X)``. Answers are deduplicated by the bindings of the query variables.
The search is depth-first and bounded by ``max_depth``; the REPL uses 100 by
default. ``max_answers`` caps returned answers. A result's ``truncated`` flag
indicates that a bound was reached, so absence of further returned answers
does not establish that no more solutions exist.

This is a small positive Horn-clause implementation, not a complete Prolog
system. It has no negation, arithmetic evaluation, cuts, tabling, or list
syntactic sugar.

Algorithm references
--------------------

* `SLD resolution <https://en.wikipedia.org/wiki/SLD_resolution>`_
* `Unification <https://en.wikipedia.org/wiki/Unification_(computer_science)>`_
* `Horn clause <https://en.wikipedia.org/wiki/Horn_clause>`_

Future work
===========

Possible extensions, not currently implemented:

* Add tabling/memoization to avoid repeatedly proving the same subgoals and to
  support useful classes of left-recursive rules.
* Make goal selection configurable, or add indexing beyond the current
  predicate-and-arity lookup.
* Improve query explanations by recording proof trees and failed alternatives.
* Add explicit resource limits for total resolution steps, elapsed time, and
  memory, in addition to the depth and answer limits.
* Expand the language in deliberate stages, with semantics and tests for
  negation-as-failure, arithmetic, and list syntax.

See also
========

The :doc:`LOGIC` guide covers the REPL, query syntax, supported engines, and
the independent finite-domain search API.
