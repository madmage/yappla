=================================
Constrained Entailment Engine
=================================

The ``constrained`` engine extends the simple entailment engine with finite
domain goals and disequality constraints. It supports finite-set membership
(``X in {red, blue}``), inclusive integer ranges (``N in 1..4``), and
inequality (``X != Y``).

Algorithm
=========

Predicate goals use the same depth-first SLD resolution and unification as
the :doc:`logic_engine_simple` engine. When resolution selects a
``DomainConstraint``, the engine tries each allowed value in turn, unifying it
with the constrained variable and recursively continuing. This is
depth-first enumeration of a finite domain.

Disequality goals are accumulated as residual constraints while the remaining
goals are proved. At the end of a proof, a solution is rejected if the two
sides have become equal. If either side remains an unbound variable, the
disequality is returned in ``EntailmentResult.residual_constraints``. This
means the engine does **not** implement full domain propagation for
disequalities during entailment; ordering constraints after predicates can
allow bindings to resolve before the final check.

The related :class:`FiniteDomainSearch
<yappla.experiments.logic_engine.search.FiniteDomainSearch>` API solves finite
constraint-satisfaction problems independently of logical entailment. It
combines depth-first backtracking with basic propagation: explicit domains
are intersected, and a singleton value is removed from the other variable in
a disequality. It can enumerate assignments or retain assignments optimizing
an objective. An optional bound function enables branch-and-bound pruning.
This propagation is intentionally simple; it is not a general-purpose
constraint solver.

Algorithm references
--------------------

* `Constraint satisfaction problem
  <https://en.wikipedia.org/wiki/Constraint_satisfaction_problem>`_
* `Backtracking
  <https://en.wikipedia.org/wiki/Backtracking>`_
* `Branch and bound
  <https://en.wikipedia.org/wiki/Branch_and_bound>`_ (for optional objective
  pruning in ``FiniteDomainSearch``)

Future work
===========

Possible extensions, not currently implemented:

* Propagate disequalities during entailment as soon as bindings are available,
  rather than checking them only after the remaining goals.
* Represent residual constraints structurally in answers, and expose narrowed
  domains rather than formatting residual constraints as strings.
* Add useful variable/value ordering heuristics, such as minimum remaining
  values and least-constraining value, to reduce branching.
* Add stronger propagation (for example, arc consistency for supported
  constraint types) and measure its effect on representative KBs.
* Extend supported constraints carefully—e.g. equality and arithmetic
  relations—while preserving clear finite-domain semantics.
* Improve optimization with tested objective-bound contracts, search
  statistics, and explicit limits for large or unbounded inputs.

See also
========

Use :doc:`LOGIC` for REPL commands and examples. The :doc:`logic_engine_simple`
page describes the base entailment procedure this engine inherits from.
