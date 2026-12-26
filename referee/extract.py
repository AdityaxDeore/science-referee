"""Rule-based paper-text front-end: two method texts -> draft claim/difference table.

Honest by construction: every value comes from a regex hit on the text (the matched
sentence is kept as evidence). Anything not found, or stated inconsistently, is
reported in `abstained`; we never fill in a default. If the table could not be
built without guessing, status is "abstain" and no table is produced.
Vocabulary is deliberately small: the parameters the bundled toy can run, plus
"pretrained on X" as a difference the toy cannot reproduce.
"""
from __future__ import annotations
import json, re
from dataclasses import dataclass, field

TOY = "reweight.py"
CLAIM_CUES = re.compile(r"\b(outperform\w*|beat\w*|better than|worse than|superior|inferior|improv\w+|"
                        r"we (?:show|find|claim|demonstrate)|results (?:show|indicate))\b", re.I)
SETUP_CUE = re.compile(r"evaluat|measur|metric|scor|report|assess", re.I)
_NUM = r"(\d[\d,]*(?:\.\d+)?)"


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _frac(m):
    g = next(x for x in m.groups() if x is not None)
    v = _num(g)
    return v / 100 if re.search(r"%|percent", m.group(0)) else v


def _metric(m):
    return "balanced_accuracy" if re.search(r"balanced", m.group(0), re.I) else "accuracy"


# (param, category, name, regex, converter, cost, prior). cost/prior are fixed
# heuristics for ranking/budgeting, not extracted facts.
RULES = [
    ("metric", "scoring", "Evaluation metric",
     re.compile(r"(?:balanced[- ])?accuracy\b", re.I), _metric, 0, 0.3),
    ("n_train", "data", "Training set size",
     re.compile(_NUM + r"\s+(?:training\s+)?(?:examples|samples|instances|points)", re.I),
     lambda m: int(_num(m.group(1))), 1, 0.3),
    ("label_noise", "data", "Train label noise",
     re.compile(r"label noise(?: rate)?(?: of| =|:)?\s*" + _NUM + r"\s*(?:%|percent)?"
                r"|" + _NUM + r"\s*(?:%|percent)\s+of\s+(?:the\s+)?(?:training\s+)?labels\s+(?:are\s+)?(?:flipped|noisy|corrupted)", re.I),
     _frac, 0, 0.2),
    ("imbalance", "data", "Minority-class rate",
     re.compile(r"minority(?: class)?(?: rate| prior| fraction)?(?: of| =|:| is)?\s*" + _NUM + r"\s*(?:%|percent)?"
                r"|imbalance(?: of| =|:)?\s*" + _NUM + r"\s*(?:%|percent)?", re.I),
     _frac, 0, 0.1),
]
# Differences the toy cannot reproduce: (id, category, name, regex, cost, prior)
UNREPRODUCIBLE = [
    ("pretraining", "settings", "Pretraining corpus",
     re.compile(r"pre-?trained on\s+([A-Za-z0-9][\w.\-]*(?: [\w.\-]+){0,2}?)(?=[,.;]|\s+(?:and|with|then|for)\b|$)", re.I),
     5000, 0.2),
]


def _sentences(text: str):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


@dataclass
class Extraction:
    status: str = "abstain"           # ok | abstain
    claims: dict = field(default_factory=dict)
    configs: dict = field(default_factory=lambda: {"A": {}, "B": {}})
    evidence: dict = field(default_factory=dict)     # (paper, id) -> sentence
    differences: list = field(default_factory=list)
    abstained: list = field(default_factory=list)    # human-readable reasons
    table: dict | None = None


def _scan(text: str, key: str, ex: Extraction):
    sents = _sentences(text)
    claim = next((s for s in sents if CLAIM_CUES.search(s)), None)
    if claim:
        ex.claims[key] = claim
    else:
        ex.abstained.append(f"paper {key}: no claim sentence found (no outperform/better/worse/we show cue)")
    for param, _cat, _name, rx, conv, _c, _p in RULES:
        hits = []
        for s in sents:
            if param == "metric" and not SETUP_CUE.search(s):
                continue  # "improves accuracy" in a claim is not a setup statement
            m = rx.search(s)
            if m:
                hits.append((conv(m), s))
        vals = {v for v, _ in hits}
        if len(vals) == 1:
            ex.configs[key][param] = hits[0][0]
            ex.evidence[(key, param)] = hits[0][1]
        elif vals:
            ex.abstained.append(f"paper {key}: conflicting values for {param}: {sorted(map(str, vals))}")
        else:
            ex.abstained.append(f"paper {key}: {param} not stated")
    for did, _cat, _name, rx, _c, _p in UNREPRODUCIBLE:
        for s in sents:
            m = rx.search(s)
            if m:
                ex.configs[key]["_" + did] = m.group(1).strip()
                ex.evidence[(key, did)] = s
                break


def extract(text_a: str, text_b: str, budget: float = 100.0, title: str | None = None) -> Extraction:
    ex = Extraction()
    _scan(text_a, "A", ex)
    _scan(text_b, "B", ex)
    cfg_a, cfg_b = ex.configs["A"], ex.configs["B"]
    for param, cat, name, _rx, _cv, cost, prior in RULES:
        a, b = cfg_a.get(param), cfg_b.get(param)
        if a is not None and b is not None and a != b:
            ex.differences.append({"id": param, "category": cat, "name": name, "a": a, "b": b,
                                   "param": param, "cost": cost, "prior": prior})
    for did, cat, name, _rx, cost, prior in UNREPRODUCIBLE:
        a, b = cfg_a.get("_" + did), cfg_b.get("_" + did)
        if a is not None and b is not None and a != b:
            ex.differences.append({"id": did, "category": cat, "name": name, "a": a, "b": b,
                                   "param": None, "cost": cost, "prior": prior})
        elif (a is None) != (b is None):
            ex.abstained.append(f"{did}: stated for only one paper; not treated as a difference")
    if ex.abstained:
        ex.abstained.append("abstaining: a table would need guessed values")
        return ex
    if not ex.differences:
        ex.abstained.append("no differences found between the two methods")
        return ex
    ex.status = "ok"
    run_cfg = lambda c: {k: v for k, v in c.items() if not k.startswith("_")}
    ex.table = {"title": title or "Extracted from method texts", "toy": TOY, "budget": budget,
                "seeds": 20, "base_run_cost": 1,
                "papers": {k: {"claim": ex.claims[k], "config": run_cfg(ex.configs[k])} for k in "AB"},
                "differences": ex.differences}
    return ex


def to_json(ex: Extraction) -> str:
    return json.dumps({"status": ex.status, "claims": ex.claims, "configs": ex.configs,
                       "evidence": {f"{p}:{i}": s for (p, i), s in ex.evidence.items()},
                       "abstained": ex.abstained, "table": ex.table}, indent=2)
