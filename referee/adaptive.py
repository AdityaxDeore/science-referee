"""Staged seeding: every run starts at min_seeds and only grows while its answer is undecided.

Seeds are executed in lock-step prefixes (seed 0..n-1) so paired-by-seed statistics stay valid.
Spend never exceeds `limit`: a batch is only run if its whole cost still fits.
"""
from __future__ import annotations
from .designer import RunSpec
from .statistician import decided, paired

STEP = 4


class Experiment:
    def __init__(self, runner, step: int = STEP, explain_frac: float = 0.5):
        self.runner = runner          # (config, seed) -> effect
        self.step, self.explain_frac = step, explain_frac
        self.specs: dict = {}
        self.vals: dict = {}
        self.spent = 0.0

    def _extend(self, label: str, target: int):
        spec, xs = self.specs[label], self.vals[label]
        for seed in range(len(xs), target):
            xs.append(float(self.runner(spec.config, seed)))
            self.spent += spec.unit_cost

    def start(self, runs: list):
        for r in runs:
            self.specs[r.label], self.vals[r.label] = r, []
        for r in runs:                       # references first (plan order)
            self._extend(r.label, r.min_seeds)

    def _fits(self, label: str, target: int, limit: float) -> bool:
        extra = (target - len(self.vals[label])) * self.specs[label].unit_cost
        return self.spent + extra <= limit + 1e-9

    def grow(self, limit: float):
        """Add seed batches where the answer is still open, never spending past `limit`."""
        while True:
            progress = False
            A, B = self.vals["A"], self.vals["B"]
            nref, cap = len(A), self.specs["A"].seeds
            gap_ok = paired(A, B).excludes_zero()
            want_refs = not gap_ok
            if gap_ok:                       # ablations only mean something once the gap reproduces
                for label, xs in self.vals.items():
                    if label in ("A", "B"):
                        continue
                    if len(xs) >= self.specs[label].seeds or decided(A, B, xs, self.explain_frac):
                        continue
                    if len(xs) < nref:
                        tgt = min(nref, len(xs) + self.step, self.specs[label].seeds)
                        if self._fits(label, tgt, limit):
                            self._extend(label, tgt); progress = True
                    else:
                        want_refs = True
            if want_refs and nref < cap:
                tgt = min(nref + self.step, cap)
                if self._fits("A", tgt, limit) and self._fits("B", tgt, limit) and \
                        self.spent + (tgt - nref) * (self.specs["A"].unit_cost + self.specs["B"].unit_cost) <= limit + 1e-9:
                    self._extend("A", tgt); self._extend("B", tgt); progress = True
            if not progress:
                return
