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

Demo: paper A (balanced accuracy) says midpoint thresholding beats prior-aware thresholding; paper B (accuracy) says the opposite. Only flipping the metric reproduces the sign change (~80% of the gap); training size and label noise don't. The unreproducible "pretraining corpus" difference is reported as untested.

Table format: see `examples/disagreement.json`. Toys: `toys/*.py` read JSON params on stdin, print `{"effect": ...}`. Design notes: `docs/PLAN.md`.
