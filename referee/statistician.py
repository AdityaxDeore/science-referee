"""Verdict with effect size + uncertainty (paired by seed, 95% t-interval)."""
from __future__ import annotations
import math, statistics
from dataclasses import dataclass, field

_T95 = [12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228, 2.201, 2.179,
        2.160, 2.145, 2.131, 2.120, 2.110, 2.101, 2.093, 2.086, 2.080, 2.074, 2.069, 2.064,
        2.060, 2.056, 2.052, 2.048, 2.045, 2.042]


def t_crit(df: int) -> float:
    return _T95[df - 1] if df <= 30 else (2.0 if df <= 120 else 1.96)


@dataclass
class Est:
    mean: float
    lo: float
    hi: float
    n: int

    def excludes_zero(self) -> bool:
        return self.lo > 0 or self.hi < 0

    def __str__(self):
        return f"{self.mean:+.4f} [{self.lo:+.4f}, {self.hi:+.4f}]"


def estimate(xs: list[float]) -> Est:
    n = len(xs)
    if n < 2:
        raise ValueError("need >=2 samples for uncertainty")
    m = statistics.fmean(xs)
    se = statistics.stdev(xs) / math.sqrt(n)
    h = t_crit(n - 1) * se
    return Est(m, m - h, m + h, n)


def paired(a: list[float], b: list[float]) -> Est:
    """Estimate of mean(b - a), paired by seed (common random numbers)."""
    if len(a) != len(b):
        raise ValueError("paired samples must align by seed")
    return estimate([y - x for x, y in zip(a, b)])


@dataclass
class Verdict:
    kind: str                 # settled | ambiguous | unexplained | too_expensive | not_reproduced
    summary: str
    effect_A: Est | None = None
    effect_B: Est | None = None
    gap: Est | None = None                      # effect_B - effect_A
    ablations: list = field(default_factory=list)   # (diff id, shift Est, fraction of gap explained)
    culprit: str | None = None
    untested: list = field(default_factory=list)


def judge(results: dict, skipped: list, plan_status: str = "ok", plan_note: str = "",
          explain_frac: float = 0.5) -> Verdict:
    """results: label -> per-seed effects (aligned). skipped: [(diff id, reason)]."""
    if plan_status == "too_expensive":
        return Verdict("too_expensive", f"Too expensive to settle: {plan_note}.",
                       untested=[s[0] for s in skipped])
    A, B = results["A"], results["B"]
    eA, eB, gap = estimate(A), estimate(B), paired(A, B)
    v = Verdict("", "", eA, eB, gap, untested=[s[0] for s in skipped])
    if not gap.excludes_zero():
        v.kind = "not_reproduced"
        v.summary = (f"The disagreement did not reproduce in the toy: effect(B) - effect(A) = {gap} "
                     "includes 0. Nothing to explain.")
        return v
    hits = []
    for label, xs in results.items():
        if not label.startswith("ablate:"):
            continue
        shift = paired(A, xs)
        frac = shift.mean / gap.mean
        v.ablations.append((label[7:], shift, frac))
        same_sign = shift.mean * gap.mean > 0
        if shift.excludes_zero() and same_sign and frac >= explain_frac:
            hits.append((label[7:], shift, frac))
    base = f"Reference effects: A {eA}, B {eB}; gap {gap}."
    if len(hits) == 1:
        d, s, f = hits[0]
        v.kind, v.culprit = "settled", d
        v.summary = (f"Settled: flipping only '{d}' moves the effect by {s}, "
                     f"about {f:.0%} of the gap. {base}")
        if v.untested:
            v.summary += f" Caveat: untested differences: {', '.join(v.untested)}."
    elif len(hits) > 1:
        v.kind = "ambiguous"
        v.summary = (f"Several single differences each explain >= {explain_frac:.0%} of the gap "
                     f"({', '.join(h[0] for h in hits)}); they are confounded or interacting. {base}")
    elif v.untested:
        v.kind = "too_expensive"
        v.summary = (f"Too expensive to settle: no tested single difference explains the gap, and "
                     f"untested ones remain ({'; '.join(f'{i}: {r}' for i, r in skipped)}). {base}")
    else:
        v.kind = "unexplained"
        v.summary = ("No single difference explains the gap; likely an interaction. "
                     f"Next test: pairwise flips. {base}")
    return v
