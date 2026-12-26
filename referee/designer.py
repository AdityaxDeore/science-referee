"""Pick one-variable-at-a-time ablations that fit the budget."""
from __future__ import annotations
from dataclasses import dataclass, field
from .table import Table

INF = float("inf")


@dataclass
class RunSpec:
    label: str            # "A", "B", or "ablate:<diff id>"
    config: dict
    seeds: int
    cost: float


@dataclass
class Plan:
    runs: list = field(default_factory=list)
    skipped: list = field(default_factory=list)   # (diff id, reason)
    total_cost: float = 0.0
    budget: float = 0.0
    status: str = "ok"                            # ok | too_expensive
    note: str = ""


def design(t: Table, budget: float | None = None) -> Plan:
    budget = t.budget if budget is None else budget
    cfgA, cfgB = t.papers["A"].config, t.papers["B"].config
    runnable = [d for d in t.differences if d.param]
    plan = Plan(budget=budget)
    costA = t.seeds * t.base_run_cost
    costB = t.seeds * (t.base_run_cost + sum(d.cost for d in runnable))
    need = costA + costB
    if need > budget:
        plan.status = "too_expensive"
        plan.note = (f"reproducing both papers needs {need:g} but budget is {budget:g}; "
                     "no ablation can be interpreted without the A and B reference runs")
        for d in t.differences:
            plan.skipped.append((d.id, "no budget left after reference runs"))
        return plan
    plan.runs = [RunSpec("A", dict(cfgA), t.seeds, costA), RunSpec("B", dict(cfgB), t.seeds, costB)]
    spent = need
    for d in t.differences:
        if not d.param:
            plan.skipped.append((d.id, "cannot be reproduced by the offline toy (no param)"))
    # best expected information per unit cost first
    cand = sorted(runnable, key=lambda d: (-d.prior / (t.base_run_cost + d.cost + 1e-9), d.id))
    for d in cand:
        c = t.seeds * (t.base_run_cost + d.cost)
        if spent + c > budget:
            plan.skipped.append((d.id, f"cost {c:g} exceeds remaining budget {budget - spent:g}"))
            continue
        cfg = dict(cfgA)
        cfg[d.param] = d.b      # flip exactly one variable from A to B
        plan.runs.append(RunSpec(f"ablate:{d.id}", cfg, t.seeds, c))
        spent += c
    plan.total_cost = spent
    return plan
