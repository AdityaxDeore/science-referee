"""Pick one-variable-at-a-time ablations that fit the budget."""
from __future__ import annotations
from dataclasses import dataclass, field
from .table import Table

INF = float("inf")


@dataclass
class RunSpec:
    label: str            # "A", "B", or "ablate:<diff id>"
    config: dict
    seeds: int            # cap; adaptive stopping may use fewer
    cost: float           # worst case (seeds * unit_cost)
    min_seeds: int = 0    # guaranteed first stage
    unit_cost: float = 0.0


@dataclass
class Plan:
    runs: list = field(default_factory=list)
    skipped: list = field(default_factory=list)   # (diff id, reason)
    total_cost: float = 0.0                       # committed minimum (min_seeds stage); actual spend <= budget
    budget: float = 0.0
    status: str = "ok"                            # ok | too_expensive
    note: str = ""


def _spec(label, cfg, t, unit):
    return RunSpec(label, cfg, t.seeds, t.seeds * unit, t.min_seeds, unit)


def design(t: Table, budget: float | None = None) -> Plan:
    """Phase 1: A/B references + single flips. Selection is by the guaranteed first stage
    (min_seeds), because adaptive stopping usually means the cap is never reached."""
    budget = t.budget if budget is None else budget
    cfgA, cfgB = t.papers["A"].config, t.papers["B"].config
    runnable = [d for d in t.differences if d.param]
    plan = Plan(budget=budget)
    uA = t.base_run_cost
    uB = t.base_run_cost + sum(d.cost for d in runnable)
    need = t.min_seeds * (uA + uB)
    if need > budget:
        plan.status = "too_expensive"
        plan.note = (f"reproducing both papers needs at least {need:g} ({t.min_seeds} seeds each) but budget is "
                     f"{budget:g}; no ablation can be interpreted without the A and B reference runs")
        for d in t.differences:
            plan.skipped.append((d.id, "no budget left after reference runs"))
        return plan
    plan.runs = [_spec("A", dict(cfgA), t, uA), _spec("B", dict(cfgB), t, uB)]
    spent = need
    for d in t.differences:
        if not d.param:
            plan.skipped.append((d.id, "cannot be reproduced by the offline toy (no param)"))
    # best expected information per unit cost first
    cand = sorted(runnable, key=lambda d: (-d.prior / (t.base_run_cost + d.cost + 1e-9), d.id))
    for d in cand:
        u = t.base_run_cost + d.cost
        c = t.min_seeds * u
        if spent + c > budget:
            plan.skipped.append((d.id, f"cost {c:g} ({t.min_seeds} seeds) exceeds remaining budget {budget - spent:g}"))
            continue
        cfg = dict(cfgA)
        cfg[d.param] = d.b      # flip exactly one variable from A to B
        plan.runs.append(_spec(f"ablate:{d.id}", cfg, t, u))
        spent += c
    plan.total_cost = spent
    return plan


def _pair_candidates(t: Table, only: list | None):
    runnable = [d for d in t.differences if d.param and (only is None or d.id in only)]
    return [(a, b) for i, a in enumerate(runnable) for b in runnable[i + 1:]]


def pair_reserve(t: Table, n: int = 2) -> float:
    """Minimum-stage cost of the n cheapest pairwise flips; phase 1 growth leaves this free."""
    cs = sorted(t.min_seeds * (t.base_run_cost + a.cost + b.cost) for a, b in _pair_candidates(t, None))
    return sum(cs[:n])


def design_pairs(t: Table, remaining: float, shifts: dict | None = None, only: list | None = None):
    """Phase 2: flip two differences at once (A with both params set to B's values).

    only: restrict to pairs among these ids (ambiguous case: the competing explanations).
    shifts: {diff id: |fraction of gap| from its single flip}; partial single effects hint at interactions.
    Returns (runs, skipped[(label, reason)]) — only pairs whose guaranteed stage fits `remaining`.
    """
    shifts = shifts or {}
    cfgA = t.papers["A"].config

    def score(pr):
        a, b = pr
        w = a.prior + b.prior + abs(shifts.get(a.id, 0)) + abs(shifts.get(b.id, 0))
        return (-w / (t.base_run_cost + a.cost + b.cost + 1e-9), a.id, b.id)

    runs, skipped = [], []
    for a, b in sorted(_pair_candidates(t, only), key=score):
        u = t.base_run_cost + a.cost + b.cost
        c = t.min_seeds * u
        label = f"ablate:{a.id}+{b.id}"
        if c > remaining:
            skipped.append((f"{a.id}+{b.id}", f"cost {c:g} ({t.min_seeds} seeds) exceeds remaining budget {remaining:g}"))
            continue
        cfg = dict(cfgA); cfg[a.param] = a.b; cfg[b.param] = b.b
        runs.append(_spec(label, cfg, t, u))
        remaining -= c
    return runs, skipped
