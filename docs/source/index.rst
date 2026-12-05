.. YAPPLA documentation master file

==================================================================
YAPPLA - Yet Another Probabilistic Planning and Logic Architecture
==================================================================

YAPPLA is a lightweight, pure Python automated planning library implementing Dijkstra's algorithm in the state space. It supports deterministic and durative actions, with optional integration to the `Unified Planning <https://github.com/aiplan4eu/unified-planning>`_ library.

Planning APIs are in ``yappla.planning``; logic reasoning APIs are in
``yappla.logic``. Each package provides a separate REPL through
``python -m yappla.planning`` and ``python -m yappla.logic``.

.. toctree::
   :maxdepth: 2
   :caption: Getting Started

   guides/installation
   guides/quick_start
   guides/concepts

.. toctree::
   :maxdepth: 2
   :caption: User Guide

   guides/state_representation
   guides/actions
   guides/planning
   guides/LOGIC
   guides/unified_planning

.. toctree::
   :maxdepth: 2
   :caption: API Reference

   api/core
   api/up_interface

.. toctree::
   :maxdepth: 2
   :caption: Development

   guides/contributing
   guides/testing

Indices and tables
==================

* :ref:`genindex`
* :ref:`modindex`
* :ref:`search`
