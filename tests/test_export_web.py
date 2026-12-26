import json, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class ExportWeb(unittest.TestCase):
    def test_budget_sweep_states(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "data.js"
            subprocess.run([sys.executable, str(ROOT / "tools" / "export_web_data.py"),
                            str(ROOT / "examples" / "disagreement.json"), str(out)],
                           check=True, capture_output=True, timeout=300)
            text = out.read_text()
        self.assertTrue(text.startswith("//"))
        d = json.loads(text.split("window.REFEREE_DATA = ", 1)[1].rstrip().rstrip(";"))
        sc = d["scenarios"]
        self.assertEqual(sc["0"]["verdict"]["kind"], "too_expensive")
        self.assertEqual(sc["0"]["runs"], [])
        self.assertEqual(sc["20"]["verdict"]["kind"], "too_expensive")   # references only (18 at min seeds)
        self.assertEqual(len(sc["20"]["runs"]), 2)
        self.assertEqual(sc["30"]["verdict"]["kind"], "settled")
        self.assertEqual(sc["30"]["verdict"]["culprit"], "metric")
        for s in sc.values():                                            # budget respected everywhere
            self.assertLessEqual(s["spent"], s["budget"])
            self.assertTrue(all(r["seeds"] <= r["maxSeeds"] for r in s["runs"]))
        self.assertTrue(all("pairs" in s["verdict"] for s in sc.values()))
        self.assertLess(d["budgetMax"], d["worstCaseBudget"])            # slider ends where adaptive stopping settles
        self.assertEqual(max(int(k) for k in sc), d["budgetMax"])
        self.assertEqual(d["budgetMax"], 45)
        prev = sc[str(d["budgetMax"] - 5)]
        self.assertNotEqual(prev["spent"], sc[str(d["budgetMax"])]["spent"])   # max is the first plateau point
        top = sc[str(d["budgetMax"])]["verdict"]
        self.assertIn("pretraining", top["untested"])                    # never testable
        m = [a for a in top["ablations"] if a["id"] == "metric"][0]["shift"]
        self.assertLess(m["hi"], 0)                                      # CI excludes 0


if __name__ == "__main__":
    unittest.main()
