import copy, random, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from referee import table, designer, pipeline, statistician as st

NOISE = 0.05


def make_table(diffs, seeds=20, min_seeds=4, budget=500, extra=None):
    """Toy params x,y,z (A=0, B=1). Differences costs in `diffs` = {id: cost}."""
    cfgA = {"x": 0, "y": 0, "z": 0}; cfgB = {"x": 1, "y": 1, "z": 1}
    d = [{"id": k, "category": "settings", "name": k, "a": 0, "b": 1, "param": k, "cost": c, "prior": 0.3}
         for k, c in diffs.items()]
    raw = {"title": "t", "toy": "unused.py", "budget": budget, "seeds": seeds, "min_seeds": min_seeds,
           "papers": {"A": {"claim": "a", "config": {k: cfgA[k] for k in diffs}},
                      "B": {"claim": "b", "config": {k: cfgB[k] for k in diffs}}}, "differences": d}
    raw.update(extra or {})
    return table.parse(raw)


def runner_for(fn, noise=NOISE):
    def run(cfg, seed):
        shared = random.Random(seed).gauss(0, noise)                       # seed-level noise (cancels when paired)
        own = random.Random(f"{seed}{sorted(cfg.items())}").gauss(0, noise)  # config-level noise (does not cancel)
        return fn(cfg) + shared + own
    return run


class Counting:
    def __init__(self, fn, noise=NOISE):
        self.f, self.n = runner_for(fn, noise), 0
    def __call__(self, cfg, seed):
        self.n += 1; return self.f(cfg, seed)


INTERACT = lambda c: 1.0 * c["x"] * c["y"]            # only x+y together move the effect
REDUNDANT = lambda c: 1.0 if (c["x"] or c["y"]) else 0.0   # either flip alone explains everything
SINGLE = lambda c: 1.0 * c["x"]


class AdaptiveSeeds(unittest.TestCase):
    def test_stops_early_when_decisive(self):
        t = make_table({"x": 0, "y": 0})
        o = pipeline.run_all(t, 500, Counting(SINGLE))
        self.assertEqual(o.verdict.kind, "settled"); self.assertEqual(o.verdict.culprit, "x")
        self.assertTrue(all(len(v) == t.min_seeds for v in o.results.values()), {k: len(v) for k, v in o.results.items()})

    def test_noisy_run_uses_more_seeds_but_not_beyond_cap(self):
        t = make_table({"x": 0, "y": 0}, seeds=16)
        c = Counting(lambda cfg: 0.5 * cfg["x"], noise=0.6)   # effect barely above noise
        o = pipeline.run_all(t, 5000, c)
        n = [len(v) for v in o.results.values()]
        self.assertGreater(max(n), t.min_seeds); self.assertLessEqual(max(n), 16)

    def test_no_growth_when_gap_not_reproduced(self):
        t = make_table({"x": 0, "y": 0}, seeds=20)
        o = pipeline.run_all(t, 5000, Counting(lambda c: 0.0, noise=0.1))
        self.assertEqual(o.verdict.kind, "not_reproduced")
        self.assertLessEqual(len(o.results["A"]), 20)
        self.assertTrue(all(len(v) == t.min_seeds for k, v in o.results.items() if k not in "AB"))

    def test_decided_rule(self):
        A = [0.0] * 6; B = [1.0] * 6
        self.assertTrue(st.decided(A, B, [0.9, 1.0, 1.1, 1.0, 0.9, 1.1]))     # explains
        self.assertTrue(st.decided(A, B, [0.0, 0.01, -0.01, 0.0, 0.01, 0.0]))  # clearly not
        self.assertFalse(st.decided(A, B, [0.2, 0.9, 0.5, 0.1, 0.8, 0.5]))    # straddles the 50% line

    def test_min_seeds_validation(self):
        r = copy.deepcopy({"title": "t", "toy": "u.py", "budget": 1, "seeds": 5, "min_seeds": 9,
                           "papers": {"A": {"claim": "a", "config": {}}, "B": {"claim": "b", "config": {}}},
                           "differences": []})
        with self.assertRaises(table.TableError):
            table.parse(r)


class BudgetAware(unittest.TestCase):
    def test_spend_never_exceeds_budget(self):
        t = make_table({"x": 1, "y": 1, "z": 0})
        for fn, noise in ((INTERACT, 0.05), (REDUNDANT, 0.3), (SINGLE, 0.6)):
            for b in range(0, 200, 7):
                c = Counting(fn, noise)
                o = pipeline.run_all(t, float(b), c)
                self.assertLessEqual(o.spent, b + 1e-9, (b, o.spent))

    def test_planned_spend_matches_executed_cost(self):
        t = make_table({"x": 1, "y": 1})
        o = pipeline.run_all(t, 300, Counting(INTERACT))
        expect = sum(len(o.results[k]) * (o.plan.runs + o.pair_runs)[i].unit_cost
                     for i, k in enumerate(o.results))
        self.assertAlmostEqual(o.spent, expect)

    def test_min_stage_selects_more_ablations_than_full_seeds(self):
        t = make_table({"x": 1, "y": 1, "z": 1}, seeds=20, min_seeds=4)
        p = designer.design(t, 80)
        self.assertEqual(p.status, "ok"); self.assertGreaterEqual(len(p.runs), 4)
        self.assertLessEqual(p.total_cost, 80)

    def test_too_expensive_when_references_dont_fit_min_stage(self):
        t = make_table({"x": 1, "y": 1})
        self.assertEqual(designer.design(t, 10).status, "too_expensive")   # need 4*(1+3)=16


class PairwiseFlips(unittest.TestCase):
    def test_pairs_are_exactly_two_flips(self):
        t = make_table({"x": 0, "y": 0, "z": 0})
        runs, _ = designer.design_pairs(t, 1e6)
        self.assertEqual(len(runs), 3)
        for r in runs:
            self.assertEqual(sum(r.config[k] != t.papers["A"].config[k] for k in r.config), 2)

    def test_interaction_found(self):
        t = make_table({"x": 0, "y": 0, "z": 0})
        o = pipeline.run_all(t, 500, Counting(INTERACT))
        v = o.verdict
        self.assertEqual(v.kind, "interaction"); self.assertEqual(sorted(v.interaction), ["x", "y"])
        self.assertEqual(len(o.pair_runs), 3)
        self.assertIsNone(v.culprit)

    def test_pairs_not_run_when_single_settles(self):
        o = pipeline.run_all(make_table({"x": 0, "y": 0}), 500, Counting(SINGLE))
        self.assertEqual(o.pair_runs, []); self.assertEqual(o.verdict.pairs, [])

    def test_ambiguous_restricts_pairs_to_competitors(self):
        t = make_table({"x": 0, "y": 0, "z": 0})
        o = pipeline.run_all(t, 500, Counting(REDUNDANT))
        self.assertEqual(o.verdict.kind, "ambiguous")
        self.assertEqual([r.label for r in o.pair_runs], ["ablate:x+y"])   # z does not compete

    def test_unaffordable_pairs_reported_honestly(self):
        t = make_table({"x": 0, "y": 0})
        o = pipeline.run_all(t, 16, Counting(INTERACT))  # refs 8 + two singles 8 = 16, a pair needs 4 more
        self.assertEqual(o.verdict.kind, "unexplained")
        self.assertIn("not affordable", o.verdict.summary)
        self.assertTrue(o.pair_skipped)

    def test_three_way_interaction_stays_unexplained(self):
        t = make_table({"x": 0, "y": 0, "z": 0})
        o = pipeline.run_all(t, 500, Counting(lambda c: 1.0 * c["x"] * c["y"] * c["z"]))
        self.assertEqual(o.verdict.kind, "unexplained")
        self.assertIn("none explains it", o.verdict.summary)
        self.assertEqual(len(o.verdict.pairs), 3)


if __name__ == "__main__":
    unittest.main()
