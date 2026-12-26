# Science Referee

Two papers disagree. Referee tabulates how their data/settings/scoring differ, designs the cheapest one-variable-at-a-time ablations that fit a budget, runs them in a sandboxed pure-python toy, and issues a verdict with effect size and uncertainty — including "too expensive to settle".

Python 3.10+ stdlib only. No network, no keys.

```
python3 -m referee demo                  # settles on the evaluation metric
python3 -m referee demo --budget 20      # too expensive to settle
python3 -m referee ingest examples/disagreement.json
python3 -m referee design examples/disagreement.json --budget 100
python3 -m referee run examples/disagreement.json --json
python3 -m unittest discover -s tests
```

Demo: paper A (balanced accuracy) says midpoint thresholding beats prior-aware thresholding; paper B (accuracy) says the opposite. Only flipping the metric reproduces the sign change (~75% of the gap); training size and label noise don't. The unreproducible "pretraining corpus" difference is reported as untested.

Runs are adaptive: each starts at `min_seeds` and adds seeds only while its answer is undecided (cap = `seeds`). If single flips come back ambiguous/unexplained, leftover budget goes to pairwise flips (verdict `interaction`).

Table format: see `examples/disagreement.json`. Toys: `toys/*.py` read JSON params on stdin, print `{"effect": ...}`. Design notes: `docs/PLAN.md`.

## Web view (static, no build)
```
python3 tools/export_web_data.py        # runs the engine over a budget sweep -> apps/web/data.js
python3 -m http.server -d apps/web 8000 # open http://127.0.0.1:8000  (deep link: #budget=60)
```
Courtroom (Paper A vs B), filterable difference table, budget slider with a plan, effect chart with 95% intervals, and a verdict panel. Below the minimum budget it shows "too expensive to settle"; differences the toy can't reproduce or the budget can't afford are flagged untested.

## Paper-text front-end (rule-based)
```
python3 -m referee extract examples/papers/paper_a.txt examples/papers/paper_b.txt --out table.json
python3 -m referee run table.json
```
Regex extraction of each paper's claim sentence and the toy's parameters (metric, training size, label noise, minority rate) plus "pretrained on X" (reported as unreproducible). Every value keeps its evidence sentence (`--json`). If a claim or parameter is missing, stated twice with different values, or the papers don't differ, it **abstains** (exit 3, no table written) — it never fills defaults.
