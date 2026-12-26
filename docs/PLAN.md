# Science Referee — plan (thin backend slice)

**Goal:** two papers disagree → find the reason → run the smallest test that settles it. Offline, zero keys, stdlib only.

## Pipeline
1. **Ingest** (`referee/table.py`): JSON claim/difference table. Each difference is categorized `data | settings | scoring`, carries A/B values, a toy `param`, a `cost`, a ranking `prior`. Validation rejects *hidden* differences (configs differing on undeclared keys) and values inconsistent with the paper configs.
2. **Design** (`referee/designer.py`): reference runs A and B come first (needed to interpret anything). Then one-variable-at-a-time ablations (A's config with exactly one variable flipped to B), ranked by `prior / cost`, added greedily within budget. Differences with no toy param, or that don't fit, are listed as skipped with a reason. If A+B can't be afforded → plan status `too_expensive`.
3. **Run** (`referee/sandbox.py`, `toys/`): each toy is a pure-python script run in a subprocess — `-I -S`, empty env, scratch cwd, CPU/mem/file rlimits, wall-clock timeout, network/spawn patched off. Params on stdin, `{"effect": x}` on last stdout line. Seeds give replicates.
4. **Judge** (`referee/statistician.py`): paired-by-seed differences with 95% t-intervals. Verdicts: `settled` (exactly one flip explains ≥50% of the gap, CI excludes 0, same sign), `ambiguous`, `unexplained` (interaction), `not_reproduced`, `too_expensive` (budget too small, or untested differences remain and nothing tested explains the gap).
5. **CLI** (`referee/cli.py`): `ingest`, `design`, `run`, `demo`.

## Decisions / limits
- "Too expensive to settle" is a first-class verdict, not an error.
- Sandbox is best-effort (in-process patches), not a security boundary; use only toys you wrote/reviewed. Toys must live in `toys/`.
- Cost is abstract units; ablation cost = seeds × (base_run_cost + difference.cost).
- Single-variable flips only; interactions are flagged, not resolved.
- t-intervals assume roughly normal paired differences.

## Next
- More toys + a table-extraction front-end (paper text → table), still offline.
- Sequential ablation order (leave-one-out from B as a second view).

## Adaptive seeds + pairwise flips (implemented)
- Every run starts at `min_seeds` (table field, default min(6, seeds)); `seeds` is the cap. The designer picks references and single flips by their guaranteed first-stage cost, so more ablations fit a small budget.
- `referee/adaptive.py`: a run grows by 4 seeds only while undecided (`statistician.decided`: CI of per-seed q = gap-normalised shift minus 50% excludes 0). Ablations don't grow until the A/B gap itself excludes 0. A batch runs only if it fits the budget, so spend <= budget always.
- Phase 2 (`designer.design_pairs`): if the verdict is `ambiguous` (pairs among the competing flips only), `unexplained`, or `too_expensive` with no hit, flip two differences at once with leftover budget. Phase 1 growth leaves room for the two cheapest pairs. Exactly one pair explains >=50% -> new verdict `interaction` (`culprit` stays null, `interaction=[a,b]`). Pairs that don't fit are reported ("not affordable").
- Caveat: repeated looks at a 95% interval inflate false-stop rates a little (<=5 looks per run); the cap bounds it.
