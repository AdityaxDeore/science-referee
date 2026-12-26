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


def decided(A: list, B: list, xs: list, explain_frac: float = 0.5) -> bool:
    """Is one ablation's 'does it explain the gap?' answer already clear? (sequential stop rule)

    Per-seed q = sign(gap) * ((x - a) - explain_frac * (b - a)); q > 0 <=> explains enough.
    Decided when the CI of mean(q) excludes 0 (and, on the 'explains' side, the shift itself
    excludes 0 in the gap's direction, matching judge()).
    """
    n = len(xs)
    gap = paired(A[:n], B[:n]).mean
    sg = 1.0 if gap >= 0 else -1.0
    q = estimate([sg * ((x - a) - explain_frac * (b - a)) for a, b, x in zip(A, B, xs)])
    if q.hi < 0:
        return True
    if q.lo > 0:
        sh = paired(A[:n], xs)
        return sh.excludes_zero() and sh.mean * gap > 0
    return False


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
    pairs: list = field(default_factory=list)       # (a+b id, shift Est, fraction of gap) pairwise flips
    hits: list = field(default_factory=list)        # single flips that each explain the gap
    interaction: list | None = None                 # [a, b] when only the pair explains the gap


def judge(results: dict, skipped: list, plan_status: str = "ok", plan_note: str = "",
          explain_frac: float = 0.5, pair_note: str = "") -> Verdict:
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
    hits, pair_hits = [], []
    for label, xs in results.items():
        if not label.startswith("ablate:"):
            continue
        did = label[7:]
        shift = paired(A[:len(xs)], xs)
        frac = shift.mean / gap.mean
        is_pair = "+" in did
        (v.pairs if is_pair else v.ablations).append((did, shift, frac))
        if shift.excludes_zero() and shift.mean * gap.mean > 0 and frac >= explain_frac:
            (pair_hits if is_pair else hits).append((did, shift, frac))
    base = f"Reference effects: A {eA}, B {eB}; gap {gap}."
    caveat = f" Caveat: untested differences: {', '.join(v.untested)}." if v.untested else ""
    tail = (" " + pair_note) if pair_note else ""
    ptxt = "; ".join(f"{i} explains {f:.0%}" for i, _, f in v.pairs)
    if len(hits) == 1:
        d, s, f = hits[0]
        v.kind, v.culprit = "settled", d
        v.summary = (f"Settled: flipping only '{d}' moves the effect by {s}, "
                     f"about {f:.0%} of the gap. {base}{caveat}")
    elif len(hits) > 1:
        v.kind = "ambiguous"
        v.summary = (f"Several single differences each explain >= {explain_frac:.0%} of the gap "
                     f"({', '.join(h[0] for h in hits)}); they are confounded or interacting. "
                     + (f"Pairwise flips: {ptxt}. " if ptxt else "") + base + tail)
    elif len(pair_hits) == 1:
        d, s, f = pair_hits[0]
        v.kind, v.interaction = "interaction", d.split("+")
        v.summary = (f"Interaction: no single flip explains the gap, but flipping '{d}' together moves the "
                     f"effect by {s}, about {f:.0%} of the gap. {base}{caveat}")
    elif len(pair_hits) > 1:
        v.kind = "ambiguous"
        v.summary = (f"No single flip explains the gap, but several pairs do ({ptxt}); the cause is "
                     f"a larger interaction or shared member. {base}{caveat}")
    elif v.untested:
        v.kind = "too_expensive"
        v.summary = (f"Too expensive to settle: no tested single difference explains the gap, and "
                     f"untested ones remain ({'; '.join(f'{i}: {r}' for i, r in skipped)}). "
                     + (f"Pairwise flips tried: {ptxt}. " if ptxt else "") + base + tail)
    else:
        v.kind = "unexplained"
        v.summary = ("No single difference explains the gap; likely an interaction. "
                     + (f"Pairwise flips tried, none explains it ({ptxt}). " if ptxt else "")
                     + base + (tail or " Pairwise flips were not run."))
    v.hits = [h[0] for h in hits]
    return v
