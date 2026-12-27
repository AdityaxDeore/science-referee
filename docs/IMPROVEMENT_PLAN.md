# Improvement plan (self-audit, 27 Dec 2026)

No issue tracker or remote exists, so these are findings from reading the code, running the 49 tests and screenshotting the web view at 1440 and 390 px. Ranked by (user-visible value × confidence) ÷ effort.

| # | Finding | Evidence | Effort | Status |
|---|---|---|---|---|
| 1 | **The slider and its consequence are far apart.** The budget control is on screen 1; the verdict is ~4 screens down (more on a 390 px phone). Dragging gives no visible result. The hero's right half is empty and the first screen shows no verdict at all. | Baseline screenshots; `index.html` section order | M | **Done in this chunk** |
| 2 | **Web view can't take your own case.** It replays a precomputed sweep of one example. The CLI can extract and run a new case, the browser can't. | `apps/web/data.js` is static | L (needs a local server) | Next |
| 3 | One toy only, so most real disagreements end as "untested". | README Limits | L | Later |
| 4 | Extraction is fixed-phrase regex; real papers abstain. | README Limits | L | Later |
| 5 | Effect chart is rebuilt on every render, so intervals jump instead of moving. | `renderChart` clears and recreates rows | S | Later |
| 6 | No automated check of the web UI (only the data export is tested). | `tests/` | S | **Partly done** (static + DOM checks with the headless shell) |
| 7 | Sequential-look inflation of false-stop rate is documented, not measured. | `docs/PLAN.md` caveat | M | Later |

## Chunk 1: "Bench" (finding 1)
Make the budget slider and the verdict one gesture.
- **Balance scale** in the hero (CSS 3D, no WebGL, no library). Each pan sits at the height of that paper's measured effect; the beam tilt is the A/B gap. Hovering or focusing a difference in the table shows how much of the gap flipping only that difference closes (beam levels toward 0). Pointer parallax with real depth layers; paused when the hero is off-screen.
- **Sticky dock**: once the hero control scrolls away, a compact budget slider plus live verdict chip stays on screen (bottom, thumb-reachable). Synced with the main slider; `inert` while hidden so assistive tech sees one slider at a time.
- **Scroll**: section reveal and a hairline progress bar. Content is visible without JS.
- **Reduced motion**: no parallax, no reveals, no tilt animation; the scale still shows the same numbers, statically.
- Numbers on the scale come from `data.js` (never typed). Beam tilt is a pure function of the data: `tilt = clamp(gap / domain span)`.

### Persistence: not added, on purpose
A database would store nothing the app can't recompute: every result is a deterministic function of `(table, budget, seeds)` and the export already precomputes the sweep. The only user state is the budget, which already lives in the URL hash and is shareable. A store becomes justified with finding 2: user-submitted cases make runs expensive and worth caching by content hash (stdlib `sqlite3`, a single file). It is deferred to that chunk rather than built speculatively.
