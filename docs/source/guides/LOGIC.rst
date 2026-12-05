=========================
Experimental Logic Engine
=========================

This guide describes the experimental logic REPL and its multi-reasoning
dispatcher. Its entailment engines are separate from YAPPLA's action-based
planners.

The Logic Engine
================

The package lives in ``yappla.experiments.logic_engine`` and currently
integrates three engines that support entailment:

``simple``
    Positive Horn-clause entailment using depth-first SLD resolution.

``constrained``
    Subclasses the simple engine and adds finite-domain restrictions and
    disequality constraints.

``probabilistic``
    Computes exact query probabilities by enumerating possible worlds for
    independent weighted facts and rules.

The experimental induction adapters expose three strategies through a separate
``induction`` capability: ``top_down``, ``bottom_up``, and
``inverse_entailment``. They learn candidate rules from labeled examples in a
KB; they do not replace the entailment engines.

The abduction adapter exposes the ``abduction`` capability and searches for
cost-ranked hypotheses that explain observations. Its strategies are
``greedy_coverage``, ``branch_and_bound``, and ``beam_search``.

For algorithm details, references, and possible extensions, see the dedicated
pages for the :doc:`simple <logic_engine_simple>`,
:doc:`constrained <logic_engine_constrained>`, and
:doc:`probabilistic <logic_engine_probabilistic>` engines, and the
:doc:`induction <logic_engine_induction>` and
:doc:`abduction <logic_engine_abduction>` guides.

.. toctree::
   :maxdepth: 1

   logic_engine_simple
   logic_engine_constrained
   logic_engine_probabilistic
   logic_engine_induction
   logic_engine_abduction

The multi-engine facade routes queries to registered engines by name and
capability. Entailment engines provide ``query()``, induction engines provide
``induce()``, and abductive engines provide ``abduce()``. It does not
automatically load every experiment in the repository; other experiments such
as experimental constraint solvers remain unregistered.

Starting the REPL
=================

From a source checkout, start with a bundled knowledge base:

.. code-block:: console

    PYTHONPATH=src python -m yappla.experiments.logic_engine.repl \
      --load-kb src/yappla/experiments/logic_engine/kbs/family.logic.txt

After installing YAPPLA, the console script is also available:

.. code-block:: console

    yappla-logic-repl --load-kb /path/to/family.logic.txt

The ``--load-kb`` option is optional. Without it, start the REPL and load a
knowledge base with ``load_kb``:

.. code-block:: text

    yappla-logic> load_kb src/yappla/experiments/logic_engine/kbs/robotics.logic.txt
    Loaded robotics.logic.txt: 12 clauses; entailment engines: constrained, probabilistic, simple

The REPL reads one command per prompt. Use ``help`` or ``?`` for command
help, ``exit`` or ``quit`` to leave, and ``!<command>`` to run a shell
command. Shell commands execute on the local machine with the current user's
permissions.

REPL Commands
=============

``load_kb <file.logic.txt>``
    Load a line-oriented knowledge base from a file. Loading a new KB replaces
    the active knowledge base. The selected engine resets to ``simple``, or
    ``probabilistic`` if the KB contains weighted clauses.

``kb <statement.>``
    Add one fact, rule, or metadata declaration to the active KB. If no KB has
    been loaded or created, this starts an empty KB first.

``begin_kb`` / ``end_kb``
    Collect several clauses and metadata declarations interactively and add
    them together when ``end_kb`` is entered. Enter one statement per line
    between these commands. The batch is validated before any statements are
    added.

``show_kb``
    Print metadata declarations separately from facts and rules, using ``@``
    syntax for metadata.

``entail [--max-depth N] [--max-answers N] [--max-worlds N] <goal>``
    Run a goal using the selected entailment engine. The default maximum
    resolution depth is 100. A goal may include multiple comma-separated
    predicates. ``--max-worlds`` applies to the ``probabilistic`` engine.

``list_engines``
    List registered engines, their descriptions, and supported capabilities.

``set_engine <capability> <name|auto>``
    Select a registered engine as the default for a capability. Concrete
    engine choices may be made before loading a KB and remain selected across
    KB loads. ``auto`` requires a loaded KB and chooses an engine from its
    features: probabilistic clauses select ``probabilistic``, finite-domain
    constraints select ``constrained``, otherwise entailment selects
    ``simple``. A KB combining probabilistic clauses and constraints has no
    compatible automatic selection. For induction and abduction, ``auto``
    selects their default engines. For example,
    ``set_engine entailment constrained`` selects the constraint-aware
    entailment engine, ``set_engine entailment probabilistic`` selects the
    probabilistic engine, and ``set_engine induction top_down`` selects the
    top-down induction strategy. Use ``list_engines`` to see the available
    names.

``induce [options] <predicate>``
    Learn candidate rules for a target predicate from ``@positive`` and
    ``@negative`` examples, using ``@mode`` declarations. The
    ``--max-body-length`` option controls top-down refinement; the
    ``--max-bottom-depth`` option controls inverse-entailment construction.
    See :doc:`logic_engine_induction` for the KB data format and examples.

``abduce [options] <observation>[, ...]``
    Search for hypotheses that explain one or more ground observations. Use
    ``@abducible predicate/arity cost=number.`` declarations in the KB to
    declare possible hypotheses and their relative costs. For example,
    ``abduce no_display(laptop1), no_boot(laptop1)``. The default strategy is
    ``branch_and_bound``; see :doc:`logic_engine_abduction` for details and
    limitations.

The ``entail``, ``induce``, and ``abduce`` commands include elapsed computation
time in their summary output. Entailment also reports resolution steps;
induction and abduction report the number of rules and explanations returned.

``engine <name>``
    Legacy shorthand for ``set_engine entailment <name>``.

``help``, ``exit``, ``quit``
    Show help or leave the REPL.

Query Syntax
============

Queries use a small Prolog-like syntax. A query's final period is optional.
Atoms begin with a lowercase letter, variables begin with an uppercase letter
or underscore, and parentheses group the arguments of a predicate or compound
term.

Facts and rules
---------------

Knowledge-base files contain one fact or rule per line; each clause must end
with a period. A percent sign begins a comment.

Use ``%!`` comment lines for user-facing KB documentation. Their text is not
parsed as logic and is shown automatically by ``load_kb``:

.. code-block:: prolog

    %! Description: A family tree with recursive ancestry rules.
    %! Examples:
    %!   entail ancestor(alice, Descendant)
    %!   entail parent(alice, Child)

Ordinary ``%`` comments are still ignored and are not printed by the REPL.

.. code-block:: prolog

    parent(alice, bob).
    parent(bob, carol).
    ancestor(X, Y) :- parent(X, Y).
    ancestor(X, Y) :- parent(X, Z), ancestor(Z, Y).

In a rule, ``:-`` means "if", and commas in the rule body mean logical
conjunction. Variables with the same spelling within a clause refer to the
same variable. Each use of a stored rule receives fresh variables during
resolution.

Finite-domain constraints
-------------------------

The ``constrained`` engine supports finite sets, inclusive integer ranges, and
disequality in rule bodies:

.. code-block:: prolog

    color(red).
    color(blue).
    two_different(X, Y) :-
        X in {red, blue},
        Y in {red, blue},
        X != Y.

The same constraint syntax may be used directly in a query. The simple engine
does not support constraint goals or rules containing constraints; select
``constrained`` for those.

.. code-block:: text

    yappla-logic> set_engine entailment constrained
    yappla-logic> entail two_different(X, Y)
    X = blue, Y = red
    X = red, Y = blue

Ranges use inclusive integer endpoints, for example ``N in 1..4``. Domain
values can be atoms, quoted atoms, or numbers. Disequality is ``X != Y``.

Variables and answers
---------------------

Use variables to ask for bindings:

.. code-block:: text

    yappla-logic> entail parent(alice, X)
    X = bob
    X = dana

Clauses can be added directly:

.. code-block:: text

    yappla-logic> kb parent(jo, lee).
    Added clause: parent(jo, lee).

Or entered in a multi-line batch:

.. code-block:: text

    yappla-logic> begin_kb
    Enter one fact or rule per line; use end_kb to finish.
    yappla-logic> parent(jo, lee).
    yappla-logic> parent(lee, ari).
    yappla-logic> ancestor(X, Y) :- parent(X, Y).
    yappla-logic> end_kb
    Added 3 clause(s).
    yappla-logic> show_kb
    parent(jo, lee).
    parent(lee, ari).
    ancestor(X, Y) :- parent(X, Y).

A query with no variables reports ``true.`` when it can be proved and
``false.`` otherwise:

.. code-block:: text

    yappla-logic> entail grandparent(alice, carol)
    true.

The underscore is an anonymous variable. Each occurrence of ``_`` is
independent and is not included in the answer bindings.

Conjunctions
------------

Comma-separated goals must all succeed with a consistent set of bindings:

.. code-block:: text

    yappla-logic> entail parent(alice, X), parent(X, carol)
    X = bob

Recursive rules
---------------

The family domain defines recursive ancestry. Query it to retrieve descendants:

.. code-block:: text

    yappla-logic> entail ancestor(alice, Descendant)

The robotics domain has ``connected`` facts and recursive ``path`` rules:

.. code-block:: text

    yappla-logic> entail can_reach(robot_1, Place)

Search is depth-first and bounded. Increase the bound for deeper derivations:

.. code-block:: text

    yappla-logic> entail --max-depth 200 ancestor(alice, Descendant)

The REPL prints the number of resolution steps. If a depth or answer limit is
reached, it marks the result as limited; answers may then be incomplete.

Bundled Domains
===============

The logic engine package includes four illustrative knowledge bases:

``family.logic.txt``
    Family relationships, ancestry, and derived relationships.

``clinic.logic.txt``
    Toy symptom and review rules. This domain is illustrative and is not
    medical advice.

``robotics.logic.txt``
    A small workshop map with movement, reachability, and tool rules.

``university.logic.txt``
    Students, courses, prerequisites, and course eligibility.

The files are under
``src/yappla/experiments/logic_engine/kbs/`` in a source checkout and are
included in built packages.

Constraint test KBs
-------------------

Two additional KBs exercise finite-domain entailment:

``test-constraints-coloring.logic.txt``
    Uses finite color sets and pairwise disequality to enumerate valid pairs
    and three-color assignments.

``test-constraints-scheduling.logic.txt``
    Uses inclusive integer ranges and disequality to enumerate distinct people
    and time-slot assignments.

Load either file and select the constrained engine:

.. code-block:: text

    yappla-logic> load_kb src/yappla/experiments/logic_engine/kbs/test-constraints-coloring.logic.txt
    yappla-logic> set_engine entailment constrained
    yappla-logic> entail valid_coloring(A, B, C)

Using the Python API
====================

The same knowledge base and dispatcher can be used without the REPL:

.. code-block:: python

    from yappla.experiments.logic_engine import (
        EntailmentEngine,
        KnowledgeBase,
        ReasoningMultiEngine,
    )

    knowledge_base = KnowledgeBase.from_text(
        "parent(alice, bob).\n"
        "parent(bob, carol).\n"
        "ancestor(X, Y) :- parent(X, Y).\n"
        "ancestor(X, Y) :- parent(X, Z), ancestor(Z, Y).\n"
    )
    entailment = EntailmentEngine(knowledge_base)
    reasoning = ReasoningMultiEngine([entailment])

    result = reasoning.query("ancestor(alice, Who)", max_depth=100)
    print(result.entailed)
    for answer in result.answers:
        print(answer)

``EntailmentResult`` exposes the original query, ``answers``, the number of
``steps``, and a ``truncated`` flag. ``entailed`` is true whenever at least one
answer was found. Constraint-aware results may also include
``residual_constraints`` when a disequality remains symbolic because its
variables were not bound to finite values. The Python API also accepts
``max_answers`` to cap returned bindings.

Finite-domain search API
------------------------

Labeling and optimization are available independently from logical
entailment. This separation is useful when a problem is a finite-domain
constraint-satisfaction problem without Horn rules. Search still needs
constraint propagation to prune inconsistent assignments; the API shares the
same domain and disequality constraint types as constrained entailment.

.. code-block:: python

    from yappla.experiments.logic_engine import (
        DomainConstraint,
        FiniteDomainSearch,
        NotEqualConstraint,
    )
    from yappla.experiments.logic_engine.terms import Atom, Variable

    red, blue = Atom("red"), Atom("blue")
    first, second = Variable.create("A"), Variable.create("B")
    search = FiniteDomainSearch()
    assignments = search.search(
        {first: {red, blue}, second: {red, blue}},
        [NotEqualConstraint(first, second)],
    )

``search()`` returns every valid assignment when no objective is provided.
Pass ``objective=callable`` to retain only optimal assignments; set
``maximize=False`` to minimize. An optional ``bounds_fn`` can provide a bound
for pruning branches. Each constrained variable must have a finite domain.

Registering another sub-engine
------------------------------

The dispatcher accepts engines that expose a name and a compatible
``query(goal, **options)`` method:

.. code-block:: python

    reasoning.register(my_engine)
    result = reasoning.query("some_goal(X)", engine=my_engine.name)

The dispatcher passes query options through to the selected engine. It raises
``ValueError`` when a requested engine name is not registered, and
``TypeError`` when a registered object has no usable name or ``query()``
method. Integration requires adapting both the interface and the semantics;
the existing abduction and induction experiments are not drop-in engines.

Scope and Limitations
=====================

This is an educational positive Horn-clause prototype, not a complete Prolog
system. It supports facts, Horn rules, variables, atoms, numbers, nested
compound terms, conjunctions, unification, and an occurs check. It does not
implement negation, arithmetic evaluation, cuts, list syntactic sugar, or
execution side effects. Finite-domain constraints are supported by the
``constrained`` entailment engine and ``FiniteDomainSearch``.

Resolution is depth-first, so rule ordering affects answer order and may affect
which derivations are reached before the bound. A bounded or truncated search
does not prove that no additional answers exist. The engine is experimental;
the classical, temporal, qualitative-temporal, and probabilistic planning
engines remain separate APIs.
