# Experimental Logic Engine

This directory contains a self-contained, educational multi-reasoning prototype.
It includes simple and constraint-aware positive Horn-clause entailment engines,
an exact probabilistic entailment engine for weighted facts and rules,
three experimental induction strategies adapted from the existing
``induction11.py`` prototype, an abductive reasoner adapted from ``abduction03.py``,
and a separate finite-domain search API.

Run from the repository root:

```bash
PYTHONPATH=src python -m yappla.experiments.logic_engine.repl \
  --load-kb src/yappla/experiments/logic_engine/kbs/family.logic.txt
```

After installing the project, use:

```bash
yappla-logic-repl --load-kb /path/to/family.logic.txt
```

At the prompt, load a KB, add individual clauses, or enter a batch:

```text
yappla-logic> load_kb src/yappla/experiments/logic_engine/kbs/family.logic.txt
yappla-logic> entail ancestor(alice, X)
yappla-logic> kb parent(jo, lee).
yappla-logic> begin_kb
Enter one fact or rule per line; use end_kb to finish.
yappla-logic> parent(lee, ari).
yappla-logic> ancestor(X, Y) :- parent(X, Y).
yappla-logic> end_kb
yappla-logic> show_kb
```

Choose between entailment implementations and inspect their capabilities:

```text
yappla-logic> list_engines
yappla-logic> set_engine entailment constrained
yappla-logic> entail two_different(X, Y)
```

For example, define that rule in the current KB before querying it:

```text
yappla-logic> begin_kb
yappla-logic> two_different(X, Y) :- X in {red, blue}, Y in {red, blue}, X != Y.
yappla-logic> end_kb
yappla-logic> set_engine entailment constrained
yappla-logic> entail two_different(X, Y)
```

The `simple` engine handles positive Horn-clause entailment. The `constrained`
engine subclasses it and adds finite-domain constraints (`X in {red, blue}`,
`X in 1..3`) and disequality (`X != Y`). The `probabilistic` engine supports
independent clause weights and exact possible-world inference. All are
registered for the `entailment` capability.

Bundled knowledge bases are `family.logic.txt`, `clinic.logic.txt`,
`robotics.logic.txt`, and `university.logic.txt` in the `kbs/` directory.
Each file starts with `%!` documentation comments containing a description
and example commands; these lines are displayed automatically after
`load_kb`, and can be re-displayed with `show_kb`. Ordinary `%` comments remain
source comments and are not displayed.
The `test-constraints-coloring.logic.txt` and
`test-constraints-scheduling.logic.txt` files are small test KBs for the
constrained entailment engine.
Query syntax supports facts/rules, nested terms, variables, and conjunctions.
This is not a full Prolog implementation: negation, arithmetic evaluation,
cuts, lists, and execution side effects are not implemented. Recursive
searches are bounded by `entail --max-depth N`.

The standalone `FiniteDomainSearch` API performs finite-domain labeling and
optional objective optimization without requiring an entailment engine. It
shares the constraint objects used by constrained entailment; search requires
finite domains for every variable mentioned by its constraints.

Induction uses positive and negative examples plus mode declarations stored in
the current KB:

```text
yappla-logic> load_kb src/yappla/experiments/logic_engine/kbs/induction-father.logic.txt
yappla-logic> set_engine induction top_down
yappla-logic> induce father
```

The registered strategies are `top_down` (FOIL-style), `bottom_up`
(GOLEM-style), and `inverse_entailment` (Progol-style). They adapt the
prototype in `yappla.experiments.induction.induction11`; this adapter supports
flat lowercase atoms and numbers and rejects unsupported nested terms and
constraint rules. Bottom-up induction often returns no rules, and inverse
entailment can be slow on larger connected KBs. See
`docs/source/guides/logic_engine_induction.rst` for the data format and caveats.

Abduction uses `@abducible predicate/arity cost=number.` declarations and the
`abduce` command:

```text
yappla-logic> load_kb src/yappla/experiments/logic_engine/kbs/abduction-medical.logic.txt
yappla-logic> abduce not_working(alice), irritable(alice)
```

The strategies are `greedy_coverage`, `branch_and_bound` (the default), and
`beam_search`. Example KBs for medical diagnosis, technical support, and animal
classification are bundled. Beam search may return suboptimal explanations,
and negation-as-failure abduction is limited; see
`docs/source/guides/logic_engine_abduction.rst`.
