import io, json, sys, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from referee import extract, table, cli

P = ROOT / "examples" / "papers"
A, B, V = ((P / f).read_text() for f in ("paper_a.txt", "paper_b.txt", "paper_vague.txt"))


class ExtractTests(unittest.TestCase):
    def test_extracts_demo_pair(self):
        x = extract.extract(A, B)
        self.assertEqual(x.status, "ok", x.abstained)
        self.assertEqual(x.configs["A"]["n_train"], 2000)
        self.assertEqual(x.configs["B"]["label_noise"], 0.1)
        self.assertEqual(x.configs["A"]["metric"], "balanced_accuracy")
        self.assertEqual(x.configs["B"]["metric"], "accuracy")
        ids = {d["id"] for d in x.differences}
        self.assertEqual(ids, {"metric", "n_train", "label_noise", "pretraining"})  # imbalance equal -> no diff
        self.assertIsNone(next(d for d in x.differences if d["id"] == "pretraining")["param"])

    def test_table_is_valid_and_runnable_shape(self):
        t = table.parse(extract.extract(A, B).table)
        self.assertEqual(len(t.differences), 4)

    def test_abstains_on_vague_text(self):
        x = extract.extract(A, V)
        self.assertEqual(x.status, "abstain")
        self.assertIsNone(x.table)
        self.assertTrue(any("n_train not stated" in r for r in x.abstained))

    def test_no_default_filled_in(self):
        x = extract.extract(A, V)
        self.assertNotIn("n_train", x.configs["B"])

    def test_conflicting_values_abstain(self):
        x = extract.extract(A, B + " We also use 500 training examples.")
        self.assertEqual(x.status, "abstain")
        self.assertTrue(any("conflicting" in r for r in x.abstained))

    def test_identical_papers_no_differences(self):
        x = extract.extract(A, A)
        self.assertEqual(x.status, "abstain")
        self.assertIn("no differences found between the two methods", x.abstained)

    def test_claim_sentence_in_metric_not_setup(self):
        x = extract.extract(A + " Our method improves accuracy.", B)
        self.assertEqual(x.configs["A"]["metric"], "balanced_accuracy")

    def test_one_sided_unreproducible_abstains(self):
        x = extract.extract(A, B.replace("The encoder is pretrained on corpus-2, then frozen.", ""))
        self.assertEqual(x.status, "abstain")


class ExtractCliTests(unittest.TestCase):
    def _run(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli.main(list(args))
        return rc, buf.getvalue()

    def test_cli_ok_writes_table(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "t.json"
            rc, text = self._run("extract", str(P / "paper_a.txt"), str(P / "paper_b.txt"), "--out", str(out))
            self.assertEqual(rc, 0)
            table.load(str(out))

    def test_cli_abstain_exit_3_no_file(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "t.json"
            rc, text = self._run("extract", str(P / "paper_a.txt"), str(P / "paper_vague.txt"), "--out", str(out), "--json")
            self.assertEqual(rc, 3)
            self.assertFalse(out.exists())
            self.assertEqual(json.loads(text)["status"], "abstain")

    def test_cli_missing_file(self):
        rc, _ = self._run("extract", "/nonexistent/a", "/nonexistent/b")
        self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main()
