"""Orchestrate: table -> plan -> adaptive sandboxed runs -> (pairwise flips if needed) -> verdict."""
from __future__ import annotations
from dataclasses import dataclass, field
from .table import Table
from .designer import design, design_pairs, pair_reserve, Plan
from .sandbox import resolve_toy, run_toy
from .statistician import judge, Verdict
from .adaptive import Experiment


@dataclass
class Outcome:
    plan: Plan
    results: dict = field(default_factory=dict)
    verdict: Verdict | None = None
    spent: float = 0.0
    pair_runs: list = field(default_factory=list)       # RunSpecs actually added in phase 2
    pair_skipped: list = field(default_factory=list)    # (a+b, reason)


def sandbox_runner(t: Table, timeout: float = 10.0, toy_dir=None):
    script = resolve_toy(t.toy) if toy_dir is None else resolve_toy(t.toy, toy_dir)
    return lambda config, seed: run_toy(script, {**config, "seed": seed}, timeout)["effect"]


def run_all(t: Table, budget: float | None = None, runner=None, timeout: float = 10.0, toy_dir=None) -> Outcome:
    budget = t.budget if budget is None else budget
    plan = design(t, budget)
    if plan.status != "ok":
        return Outcome(plan, {}, judge({}, plan.skipped, plan.status, plan.note))
    exp = Experiment(runner or sandbox_runner(t, timeout, toy_dir))
    exp.start(plan.runs)
    # Phase 1 growth leaves room for two pairwise flips; unused room is spent afterwards.
    exp.grow(budget - pair_reserve(t))
    v = judge(exp.vals, plan.skipped, plan.status, plan.note)
    out = Outcome(plan)
    needs_pairs = (v.gap is not None and v.culprit is None and v.kind in ("ambiguous", "unexplained", "too_expensive"))
    pair_note = ""
    if needs_pairs:
        only = v.hits if len(v.hits) > 1 else None
        shifts = {i: f for i, _, f in v.ablations}
        runs, skipped = design_pairs(t, budget - exp.spent, shifts, only)
        out.pair_runs, out.pair_skipped = runs, skipped
        if runs:
            exp.start(runs)
        elif skipped:
            pair_note = (f"Pairwise flips were needed but not affordable (budget left "
                         f"{budget - exp.spent:g}).")
    exp.grow(budget)
    out.results, out.spent = exp.vals, exp.spent
    out.verdict = judge(exp.vals, plan.skipped, plan.status, plan.note, pair_note=pair_note)
    return out


def referee(t: Table, budget: float | None = None, timeout: float = 10.0, runner=None, toy_dir=None):
    o = run_all(t, budget, runner, timeout, toy_dir)
    return o.plan, o.results, o.verdict
