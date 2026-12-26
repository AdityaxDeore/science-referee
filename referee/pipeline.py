"""Orchestrate: table -> plan -> sandboxed runs -> verdict."""
from __future__ import annotations
from .table import Table
from .designer import design, Plan
from .sandbox import resolve_toy, run_toy, SandboxError
from .statistician import judge, Verdict


def execute(t: Table, plan: Plan, timeout: float = 10.0, toy_dir=None) -> dict:
    results: dict = {}
    if plan.status != "ok":
        return results
    script = resolve_toy(t.toy) if toy_dir is None else resolve_toy(t.toy, toy_dir)
    for run in plan.runs:
        vals = []
        for seed in range(run.seeds):
            out = run_toy(script, {**run.config, "seed": seed}, timeout)
            vals.append(float(out["effect"]))
        results[run.label] = vals
    return results


def referee(t: Table, budget: float | None = None, timeout: float = 10.0) -> tuple[Plan, dict, Verdict]:
    plan = design(t, budget)
    results = execute(t, plan, timeout)
    return plan, results, judge(results, plan.skipped, plan.status, plan.note)
