import glob, json, re, subprocess, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "apps" / "web"


def _headless():
    hits = glob.glob(str(Path.home() / ".cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell"))
    return hits[0] if hits else None


def _dom(budget):
    out = subprocess.run([_headless(), "--no-sandbox", "--disable-gpu", "--virtual-time-budget=3000", "--dump-dom",
                          f"file://{WEB / 'index.html'}#budget={budget}"],
                         capture_output=True, text=True, timeout=60, check=True).stdout
    return out


class WebStatic(unittest.TestCase):
    """Cheap checks that always run: the interactive layer exists and honours reduced motion."""

    def setUp(self):
        self.html = (WEB / "index.html").read_text()
        self.css = (WEB / "styles.css").read_text()
        self.js = (WEB / "app.js").read_text()

    def test_dock_is_inert_until_shown(self):
        self.assertRegex(self.html, r'<aside class="dock"[^>]*\binert\b')
        self.assertIn('removeAttribute("inert")', self.js)

    def test_reduced_motion_disables_motion_layer(self):
        rm = self.css[self.css.index("@media (prefers-reduced-motion:reduce)"):]
        for needle in (".js .rv{opacity:1", ".rig{transform:none!important}", "transition:none!important"):
            self.assertIn(needle, rm)
        self.assertRegex(self.js, r"if \(reduce\) return;")            # no pointer parallax

    def test_content_visible_without_js(self):
        self.assertTrue(all(".js .rv" in m for m in re.findall(r"[^}]*opacity:0[^}]*", self.css) if ".rv" in m))

    def test_no_heavy_3d_dependencies(self):
        self.assertNotRegex(self.html + self.js, r"three(\.min)?\.js|WebGL|getContext\(")

    def test_scale_numbers_come_from_data(self):
        self.assertNotRegex(self.html, r'id="sc-[ab]">[+\u2212-]?\d')   # no typed effect values


@unittest.skipUnless(_headless(), "headless Chromium not installed")
class WebDom(unittest.TestCase):
    def test_scale_follows_budget(self):
        d = json.loads((WEB / "data.js").read_text().split("window.REFEREE_DATA = ", 1)[1].rstrip().rstrip(";"))
        gap = d["scenarios"]["45"]["verdict"]["gap"]["mean"]
        full = _dom(45)
        self.assertIn('data-mode="gap"', full)
        tilt = float(re.search(r'data-tilt="(-?[\d.]+)"', full).group(1))
        self.assertEqual(tilt > 0, gap < 0)                              # A's higher effect lifts the left pan
        empty = _dom(0)
        self.assertIn('data-mode="none"', empty)
        self.assertIn('data-tilt="0.0"', empty)
        self.assertIn("Nothing weighed yet", empty)

    def test_dock_hidden_at_top(self):
        self.assertRegex(_dom(45), r'<aside class="dock"[^>]*\binert\b')


if __name__ == "__main__":
    unittest.main()
