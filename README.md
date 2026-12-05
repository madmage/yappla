# YAPPLA - Yet Another Probabilistic Planning and Logic Architecture

A lightweight automated planning library implementing Dijkstra's algorithm in the state space, with support for deterministic and probabilistic planning. The library provides a clean Python API and integrates with the [Unified Planning](https://github.com/aiplan4eu/unified-planning) library.

YAPPLA also includes an experimental logic engine for research and study, using standard techniques for Horn-clause entailment, finite-domain constraints, rule induction, and abductive reasoning. It reflects the original idea behind YAPPLA: to explore planning and logic reasoning in a single architecture, although the planning and logic engines are currently separate components.

## Features

- **State-space planning**: Efficient Dijkstra-based state space search
- **Flexible state representation**: Dictionaries with predefined value domains
- **Action support**: Deterministic and durative actions
- **Probabilistic planning**: Support for probabilistic outcomes
- **Unified Planning interface**: Full integration with the AIPlan4EU Unified Planning library via `up_yappla`
- **Experimental logic engine**: Horn-clause entailment, finite-domain constraints, rule induction, and abductive reasoning
- **Interactive REPLs**: Separate planning and logic REPLs for exploring domains and knowledge bases

## Installation

### Core library only

```bash
pip install .
```

### With Unified Planning support

```bash
pip install ".[unified-planning]"
```

### Development setup

```bash
pip install ".[dev,docs]"
```

## Repository Structure

```
yappla/
├── src/
│   ├── yappla/              # Core planning library
│   │   ├── action.py        # Action definitions
│   │   ├── planning_domain.py  # Planning domain
│   │   ├── planner.py       # Main planner engine
│   │   ├── temporal_planner.py  # Temporal planner (durations, makespan)
│   │   ├── state.py         # State representation
│   │   ├── plan.py          # Plan representation
│   │   └── ...
│   └── up_yappla/           # Unified Planning interface
│       ├── engine.py        # UP engine implementation
│       └── ...
├── tests/
│   ├── yappla/              # Core library tests
│   ├── up_yappla/           # UP interface tests
│   └── conftest.py          # Shared test fixtures
├── docs/                    # Documentation
├── pyproject.toml           # Modern Python project configuration
└── README.md
```

## Quick Start

```python
from yappla import PlanningDomain, State, StateVariable, Action, Planner

# Create domain
domain = PlanningDomain()
domain.add_variable(StateVariable("position", ["kitchen", "bedroom", "living_room"], "kitchen"))
domain.add_variable(StateVariable("raining", [True, False], False))

# Initial state comes from domain variables
initial_state = domain.get_initial_state()

# Add an action
go_to_bedroom = Action(
    name="go_to_bedroom",
    preconditions="position == 'kitchen'",
    effects=[{"position": "bedroom"}],
    cost=1,
)
domain.add_action(go_to_bedroom)

# Solve
planner = Planner()
planner.set_domain(domain)
goal = "position == 'bedroom'"
result = planner.plan(initial_state, goal)
print(result.outcome)
print(result.pretty_str())
```

## Temporal Planning (Durative Actions)

YAPPLA also supports durative actions via `DurativeActionSpec` and the `TemporalPlanner`.

```python
from yappla import PlanningDomain, StateVariable, State, DurativeActionSpec, TemporalPlanner

domain = PlanningDomain()
domain.add_variable(StateVariable("room", ["clean", "painted"], "clean"))

domain.add_action(DurativeActionSpec(
    name="paint_room",
    duration=10.0,
    conditions={"to_start": "room == 'clean'"},
    effects={"on_success": {"room": "painted"}},
))

initial_state = domain.get_initial_state()
planner = TemporalPlanner()
planner.set_domain(domain)  # compiles/splits durative specs into primitive operators
result = planner.plan(initial_state, "room == 'painted'")

print(result.outcome)
print("makespan", result.stats.get("makespan"))
print(result.pretty_str())
```

## Interactive REPL examples

YAPPLA provides two interactive REPLs. The planning REPL loads YADD(L) domains
and computes plans or policies:

```text
$ python -m yappla.planning
yappla> load_domain examples/planning/logistics-classical.yaddl.yaml
yappla> set_state depot-start
yappla> set_goal deliver-package
yappla> plan
```

The logic REPL loads a knowledge base and answers logic queries:

```text
$ python -m yappla.logic --load-kb examples/logic/family.logic.txt
yappla-logic> entail ancestor(alice, X)
yappla-logic> entail grandparent(alice, X)
yappla-logic> list_engines
```

Type `help` in either REPL to see the available commands. The logic REPL also
supports constrained entailment, rule induction, and abductive reasoning; see
the [logic engine guide](docs/source/guides/LOGIC.rst) for more examples. The
`yappla-repl` and `yappla-logic-repl` console commands remain available.

## Documentation

Full documentation is available at [https://yappla.readthedocs.io](https://yappla.readthedocs.io)

For development documentation, see [CONTRIBUTING.md](CONTRIBUTING.md)

## Testing

Run the test suite:

```bash
pytest
```

With coverage:

```bash
pytest --cov=src/yappla --cov=src/up_yappla
```

## Acknowledgments

<img src="https://www.aiplan4eu-project.eu/wp-content/uploads/2021/07/euflag.png" width="60" height="40">

Development of this repository began in 2022 as part of the AIPlan4EU H2020 project (https://aiplan4eu-project.eu), funded by the European Commission under grant agreement 101016442. Since then, development has continued intermittently in my spare time, informed by advice received during and after the project and with assistance from AI agents.
