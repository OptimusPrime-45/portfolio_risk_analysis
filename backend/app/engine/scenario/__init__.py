"""
Scenario engine - pure, DB-free goal-probability modelling.

Turns (portfolio, goal, capital-market assumptions) into a probability that the
goal is achieved, plus the distribution of outcomes around it.

Two evaluation paths over ONE model:
  * projection.py - analytic, moment-matched. Fast; used to rank a whole book.
  * simulator.py  - Monte Carlo. Richer; used for a single client's detail view.

Both share the calibration produced by process.WealthProcess, so they cannot
drift apart.

This package follows the same purity discipline as app/engine/scoring and
app/engine/metrics: plain dataclasses in, plain results out, no ORM session, no
I/O. It must be importable with no database running.
"""
