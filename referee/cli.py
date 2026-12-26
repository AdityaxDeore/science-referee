"""CLI: python -m referee {ingest,design,run,demo} ..."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
from .table import load, TableError
from .designer import design
from .pipeline import run_all
from .sandbox import SandboxError
from . import extract as ext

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
    e = sub.add_parser("extract", help="draft a table from two method texts (abstains rather than guesses)")
    e.add_argument("paper_a"); e.add_argument("paper_b")
    e.add_argument("--budget", type=float, default=100.0)
    e.add_argument("--out", help="write the extracted table JSON here (only if status ok)")
    e.add_argument("--json", action="store_true")
    d = sub.add_parser("demo")
    d.add_argument("--budget", type=float)
    a = ap.parse_args(argv)
    if a.cmd == "extract":
        try:
            ra, rb = (Path(p).read_text(encoding="utf-8") for p in (a.paper_a, a.paper_b))
        except OSError as err:
            print(f"error: {err}", file=sys.stderr); return 2
        x = ext.extract(ra, rb, a.budget)
        if x.status == "ok" and a.out:
            Path(a.out).write_text(json.dumps(x.table, indent=2) + "\n", encoding="utf-8")
        if a.json:
            print(ext.to_json(x))
        else:
            print(f"status: {x.status}")
            for k in "AB":
                print(f"  claim {k}: {x.claims.get(k, '—')}")
                print(f"  config {k}: { {c: v for c, v in x.configs[k].items()} }")
            for d_ in x.differences:
                print(f"  diff {d_['id']}: {d_['a']!r} vs {d_['b']!r}  param={d_['param']}")
            for r in x.abstained:
                print(f"  ABSTAIN: {r}")
        return 0 if x.status == "ok" else 3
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
