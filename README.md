# Science Referee

Two papers disagree. Referee tabulates how their data/settings/scoring differ, designs the cheapest one-variable-at-a-time ablations that fit a budget, runs them in a sandboxed pure-python toy, and issues a verdict with effect size and uncertainty — including "too expensive to settle".

Python 3.10+, stdlib only. No network, no keys, no install step. Run everything from the repo root.

## Quick start
```
python3 -m referee demo                  # settles: the evaluation metric explains ~76% of the gap
python3 -m referee demo --budget 20      # "too expensive to settle"
python3 -m unittest discover -s tests    # 56 tests
```

## Commands
```
python3 -m referee ingest  examples/disagreement.json                 # validate + show the difference table
python3 -m referee design  examples/disagreement.json --budget 100    # plan only, nothing executed
python3 -m referee run     examples/disagreement.json [--json] [--budget N]
python3 -m referee extract examples/papers/paper_a.txt examples/papers/paper_b.txt --out table.json
python3 -m referee run     table.json
```
Exit codes: `0` ok, `2` bad input/table, `3` `extract` abstained.

## The demo
Paper A (balanced accuracy) says midpoint thresholding beats prior-aware thresholding; paper B (accuracy) says the opposite. Only flipping the metric reproduces the sign change (~76% of the gap, CI excludes 0); training size and label noise don't. The "pretraining corpus" difference can't be reproduced offline, so it is reported as untested, not guessed.

## Verdicts
`settled` · `ambiguous` · `unexplained` · `interaction` (a pair of flips explains the gap, neither alone) · `not_reproduced` · `too_expensive`. "Too expensive" is a first-class result, not an error: it appears when A and B can't both be afforded, or when untested differences remain and nothing tested explains the gap.

## Architecture
```
paper text ──extract.py──▶ table JSON ──table.py (validate)──▶ designer.py ──▶ adaptive.py ──▶ statistician.py ──▶ verdict
 (optional, rule-based)                                          plan          runs seeds          paired CIs
                                                                                  │
                                                         sandbox.py ── toys/reweight.py (JSON in/out)
```
| Module | Role |
|---|---|
| `referee/extract.py` | Regex front-end: claim sentence + toy parameters per paper; abstains rather than guesses |
| `referee/table.py` | Loads/validates the table; rejects hidden differences and inconsistent values |
| `referee/designer.py` | References A/B first, then single flips ranked by `prior / cost` within budget; pairwise flips with leftover budget |
| `referee/adaptive.py` | Starts each run at `min_seeds`, adds seeds only while undecided (cap = `seeds`); spend never exceeds budget |
| `referee/sandbox.py` | Runs a toy in a subprocess (see Limits) |
| `referee/statistician.py` | Paired-by-seed differences, 95% t-intervals, verdict |
| `referee/pipeline.py`, `cli.py` | Orchestration and CLI |
| `toys/reweight.py` | The one toy: reads JSON params on stdin, prints `{"effect": ...}` as its last stdout line |
| `apps/web/`, `tools/export_web_data.py` | Static web view over a precomputed budget sweep |

Table format: `examples/disagreement.json`. Design notes: `docs/PLAN.md`.

## Web view (static, no build)
```
python3 tools/export_web_data.py        # runs the engine over a budget sweep -> apps/web/data.js
python3 -m http.server -d apps/web 8000 # open http://127.0.0.1:8000  (deep link: #budget=60)
```
A CSS-3D balance scale (pan height = measured effect, beam tilt = the gap; hover a difference to see how much of the gap it closes), a sticky budget dock that follows you down the page, then the courtroom (Paper A vs B), filterable difference table, budget slider with the plan, effect chart with 95% intervals, verdict panel. Respects `prefers-reduced-motion` (no parallax, reveals or tilt animation; same numbers, static). No WebGL, no libraries. The slider shows precomputed results from `data.js`; re-run the export after changing the engine, toy or table.

## Paper-text front-end
`extract` pulls each paper's claim and the toy's parameters (metric, training size, label noise, minority rate) plus "pretrained on X" (unreproducible). Every value keeps its evidence sentence (`--json`). If a claim or parameter is missing, stated twice with different values, or the papers don't differ, it **abstains** (exit 3, no table written). Try `examples/papers/paper_vague.txt` as paper B to see it abstain.

## Limits
- **One toy.** Only the thresholding/metric toy in `toys/` exists; the parameters it exposes are the only differences that can be tested. Everything else is reported as untested.
- **Extraction is regex, not NLP.** It matches a fixed phrasing for a fixed set of parameters; real papers will mostly abstain.
- **The sandbox is best-effort, not a security boundary.** It uses an isolated interpreter, scratch cwd/HOME/TMPDIR, rlimits (CPU, memory, file size, open files), capped output files, a process-group kill on timeout, and a fresh network namespace (`unshare -rn`) when the kernel allows it, with in-process socket/spawn blocks as fallback. Hostile code can undo the in-process blocks, can read any file the user can, and `setsid()` escapes the timeout kill; there is no seccomp, cgroup or process-count limit. Only run toys you wrote or reviewed, and use a container/VM for anything untrusted.
- **Single flips, plus pairs only as a fallback.** Higher-order interactions aren't resolved.
- **Statistics:** t-intervals assume roughly normal paired differences; adaptive stopping re-looks at the interval a few times per run, which inflates false-stop rates slightly (bounded by the seed cap).
- **Cost is abstract units** (seeds × base run cost + difference cost), not wall-clock or money.
