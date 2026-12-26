"""CLI: python -m referee {ingest,design,run,demo} ..."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
from .table import load, TableError
from .designer import design
from .pipeline import run_all
from .sandbox import SandboxError

DEMO = Path(__file__).resolve().parent.parent / "examples" / "disagreement.json"


def _show_table(t):
    print(f"# {t.title}  (toy={t.toy}, budget={t.budget:g}, seeds={t.seeds})")
    for k in "AB":
        print(f"  Paper {k}: {t.papers[k].claim}")
    print("  Differences:")
    for d in t.differences:
        run = d.param or "NOT REPRODUCIBLE"
        print(f"    [{d.category:8}] {d.id}: {d.name}  A={d.a!r} B={d.b!r}  param={run} cost={d.cost:g} prior={d.prior:g}")


def _show_plan(p):
    print(f"Plan: status={p.status} committed={p.total_cost:g}/{p.budget:g} (adaptive: runs stop early when decisive)")
    if p.note:
        print(f"  {p.note}")
    for r in p.runs:
        print(f"  run {r.label:<22} seeds={r.min_seeds}..{r.seeds} cost={r.min_seeds * r.unit_cost:g}..{r.cost:g}")
    for i, why in p.skipped:
        print(f"  skip {i}: {why}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="referee", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("ingest", "design", "run"):
        s = sub.add_parser(name)
        s.add_argument("table")
        if name != "ingest":
            s.add_argument("--budget", type=float, help="override table budget")
        if name == "run":
            s.add_argument("--timeout", type=float, default=10.0)
            s.add_argument("--json", action="store_true")
    d = sub.add_parser("demo")
    d.add_argument("--budget", type=float)
    a = ap.parse_args(argv)
    try:
        t = load(str(DEMO if a.cmd == "demo" else a.table))
        if a.cmd == "ingest":
            _show_table(t)
        elif a.cmd == "design":
            _show_plan(design(t, a.budget))
        else:
            o = run_all(t, a.budget, timeout=getattr(a, "timeout", 10.0))
            plan, res, v = o.plan, o.results, o.verdict
            if getattr(a, "json", False):
                print(json.dumps({"verdict": v.kind, "summary": v.summary, "culprit": v.culprit,
                                  "cost": o.spent,
                                  "seeds": {k: len(x) for k, x in res.items()},
                                  "interaction": v.interaction,
                                  "ablations": [{"id": i, "shift": [s.mean, s.lo, s.hi], "fraction": f}
                                                for i, s, f in v.ablations + v.pairs]}, indent=2))
            else:
                _show_table(t); print(); _show_plan(plan); print()
                print(f"spent {o.spent:g}/{plan.budget:g}; seeds used: "
                      + ", ".join(f"{k.replace('ablate:', '')}={len(x)}" for k, x in res.items()))
                for i, s, f in v.ablations + v.pairs:
                    print(f"  ablate {i:<18} shift {s}  explains {f:.0%}")
                for i, why in o.pair_skipped:
                    print(f"  skip pair {i}: {why}")
                print(f"\nVERDICT [{v.kind}]: {v.summary}")
    except (TableError, SandboxError, OSError, json.JSONDecodeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0
