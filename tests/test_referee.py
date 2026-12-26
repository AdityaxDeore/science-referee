import copy, json, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from referee import table, designer, sandbox, statistician as st, pipeline, cli

DEMO = Path(__file__).resolve().parent.parent / "examples" / "disagreement.json"
RAW = json.loads(DEMO.read_text())


class TableTests(unittest.TestCase):
    def test_loads_demo(self):
        t = table.parse(RAW)
        self.assertEqual(len(t.differences), 4)

    def test_hidden_difference_rejected(self):
        r = copy.deepcopy(RAW); r["papers"]["B"]["config"]["extra"] = 1
        with self.assertRaises(table.TableError):
            table.parse(r)

    def test_config_mismatch_rejected(self):
        r = copy.deepcopy(RAW); r["differences"][0]["b"] = "f1"
        with self.assertRaises(table.TableError):
            table.parse(r)

    def test_bad_category(self):
        r = copy.deepcopy(RAW); r["differences"][0]["category"] = "vibes"
        with self.assertRaises(table.TableError):
            table.parse(r)


class DesignerTests(unittest.TestCase):
    def test_one_variable_flipped(self):
        t = table.parse(RAW); p = designer.design(t)
        a = t.papers["A"].config
        for r in p.runs:
            if r.label.startswith("ablate:"):
                self.assertEqual(sum(r.config[k] != a[k] for k in a), 1)
        self.assertLessEqual(p.total_cost, p.budget)

    def test_unrunnable_skipped(self):
        p = designer.design(table.parse(RAW))
        self.assertIn("pretraining", [s[0] for s in p.skipped])

    def test_budget_drops_ablations(self):
        t = table.parse(RAW)
        p = designer.design(t, budget=30)   # refs need 18 at min seeds, room for 2 cheap ablations
        self.assertEqual(p.status, "ok"); self.assertLessEqual(p.total_cost, 30)
        self.assertLess(len(p.runs), 5)
        self.assertIn("train_size", [s[0] for s in p.skipped])

    def test_too_expensive(self):
        self.assertEqual(designer.design(table.parse(RAW), budget=10).status, "too_expensive")


class SandboxTests(unittest.TestCase):
    def _toy(self, d, name, src):
        (Path(d) / name).write_text(src); return sandbox.resolve_toy(name, Path(d))

    def test_ok(self):
        with tempfile.TemporaryDirectory() as d:
            s = self._toy(d, "ok.py", "import json,sys;p=json.load(sys.stdin);print(json.dumps({'effect':p['x']*2}))")
            self.assertEqual(sandbox.run_toy(s, {"x": 2}), {"effect": 4})

    def test_timeout(self):
        with tempfile.TemporaryDirectory() as d:
            s = self._toy(d, "loop.py", "while True: pass")
            with self.assertRaises(sandbox.SandboxError):
                sandbox.run_toy(s, {}, timeout=1)

    def test_network_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            s = self._toy(d, "net.py", "import socket;socket.create_connection(('127.0.0.1',9))")
            with self.assertRaisesRegex(sandbox.SandboxError, "blocked"):
                sandbox.run_toy(s, {})

    def test_scratch_isolated_and_env_minimal(self):
        with tempfile.TemporaryDirectory() as d:
            s = self._toy(d, "env.py", "import os,json;open('f','w').write('x');print(json.dumps({'tmp':os.environ['TMPDIR'],'cwd':os.getcwd(),'keys':sorted(os.environ)}))")
            r = sandbox.run_toy(s, {})
            self.assertEqual(r["tmp"], r["cwd"]); self.assertIn("referee-", r["cwd"])
            self.assertEqual([k for k in r["keys"] if k != "LC_CTYPE"], ["HOME", "PYTHONHASHSEED", "TMPDIR"])
            self.assertFalse(Path(r["cwd"]).exists())  # cleaned up

    def test_timeout_kills_process_tree(self):
        import os, time, signal
        with tempfile.TemporaryDirectory() as d:
            pidf = Path(d) / "pid"
            src = ("import ctypes,os,time\n"
                   "pid=os.fork() if hasattr(os,'fork') else 0\n")
            # bootstrap blocks os.fork, so grab the real one via ctypes (shows the in-process block is not the guarantee)
            src = ("import ctypes,time\n"
                   "libc=ctypes.CDLL(None)\n"
                   "pid=libc.fork()\n"
                   f"if pid==0:\n open({str(pidf)!r},'w').write(str(libc.getpid()));time.sleep(60)\n"
                   "else: time.sleep(60)\n")
            s = self._toy(d, "tree.py", src)
            with self.assertRaisesRegex(sandbox.SandboxError, "timeout"):
                sandbox.run_toy(s, {}, timeout=1.5)
            time.sleep(0.3)
            if pidf.exists():
                with self.assertRaises(ProcessLookupError):
                    os.kill(int(pidf.read_text()), 0)

    def test_output_flood_capped(self):
        with tempfile.TemporaryDirectory() as d:
            s = self._toy(d, "flood.py", "import sys\nfor _ in range(200000): sys.stdout.write('x'*100+'\\n')")
            with self.assertRaises(sandbox.SandboxError):
                sandbox.run_toy(s, {}, timeout=10)

    def test_network_namespace_when_available(self):
        if not sandbox.netns_available():
            self.skipTest("unshare -rn not available")
        with tempfile.TemporaryDirectory() as d:
            s = self._toy(d, "ifs.py", "import json;print(json.dumps({'ifs':sorted(l.split(':')[0].strip() for l in open('/proc/net/dev').read().splitlines()[2:])}))")
            self.assertEqual(sandbox.run_toy(s, {})["ifs"], ["lo"])

    def test_path_escape_rejected(self):
        with self.assertRaises(sandbox.SandboxError):
            sandbox.resolve_toy("../referee/table.py")


class StatTests(unittest.TestCase):
    def test_interval_contains_mean(self):
        e = st.estimate([1.0, 2.0, 3.0, 4.0])
        self.assertAlmostEqual(e.mean, 2.5); self.assertLess(e.lo, 2.5 < e.hi)

    def test_not_reproduced(self):
        v = st.judge({"A": [0.1, 0.2, 0.1, 0.2], "B": [0.1, 0.2, 0.2, 0.1]}, [])
        self.assertEqual(v.kind, "not_reproduced")

    def test_too_expensive_when_unexplained_and_untested(self):
        A = [0.0, 0.1, 0.0, 0.1, 0.0, 0.1]; B = [1.0, 1.1, 1.0, 1.1, 1.0, 1.1]
        v = st.judge({"A": A, "B": B, "ablate:x": A}, [("y", "no param")])
        self.assertEqual(v.kind, "too_expensive")


class EndToEnd(unittest.TestCase):
    def test_demo_settles_on_metric(self):
        _, _, v = pipeline.referee(table.parse(RAW))
        self.assertEqual(v.kind, "settled"); self.assertEqual(v.culprit, "metric")
        self.assertTrue(v.gap.excludes_zero())

    def test_demo_too_expensive_budget(self):
        _, _, v = pipeline.referee(table.parse(RAW), budget=20)
        self.assertEqual(v.kind, "too_expensive")

    def test_cli(self):
        self.assertEqual(cli.main(["ingest", str(DEMO)]), 0)
        self.assertEqual(cli.main(["design", str(DEMO), "--budget", "100"]), 0)
        self.assertEqual(cli.main(["ingest", "/nonexistent.json"]), 2)


if __name__ == "__main__":
    unittest.main()
