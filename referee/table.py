"""Ingest and validate a claim/difference table (JSON)."""
from __future__ import annotations
import json
from dataclasses import dataclass, field

CATEGORIES = ("data", "settings", "scoring")


class TableError(ValueError):
    pass


@dataclass(frozen=True)
class Difference:
    id: str
    category: str          # data | settings | scoring
    name: str
    a: object              # paper A's value
    b: object              # paper B's value
    param: str | None      # toy-experiment parameter this maps to; None = cannot be reproduced offline
    cost: float            # extra cost per run of switching this variable A->B
    prior: float           # rough prior that this difference is the cause (0..1, ranking only)


@dataclass(frozen=True)
class Paper:
    key: str
    claim: str
    config: dict


@dataclass
class Table:
    title: str
    toy: str               # script name inside the toys/ directory
    budget: float
    seeds: int
    base_run_cost: float
    papers: dict           # {"A": Paper, "B": Paper}
    differences: list = field(default_factory=list)
    min_seeds: int = 2     # first stage of adaptive seeding; `seeds` is the cap


def _req(d: dict, key: str, where: str):
    if key not in d:
        raise TableError(f"{where}: missing '{key}'")
    return d[key]


def parse(obj: dict) -> Table:
    if not isinstance(obj, dict):
        raise TableError("table must be a JSON object")
    papers = {}
    praw = _req(obj, "papers", "table")
    for k in ("A", "B"):
        p = _req(praw, k, "papers")
        cfg = _req(p, "config", f"papers.{k}")
        if not isinstance(cfg, dict):
            raise TableError(f"papers.{k}.config must be an object")
        papers[k] = Paper(k, str(_req(p, "claim", f"papers.{k}")), cfg)
    diffs, seen = [], set()
    for i, d in enumerate(_req(obj, "differences", "table")):
        w = f"differences[{i}]"
        did = str(_req(d, "id", w))
        if did in seen:
            raise TableError(f"{w}: duplicate id '{did}'")
        seen.add(did)
        cat = _req(d, "category", w)
        if cat not in CATEGORIES:
            raise TableError(f"{w}: category must be one of {CATEGORIES}")
        param = d.get("param")
        a, b = _req(d, "a", w), _req(d, "b", w)
        if param is not None:
            for k, v in (("A", a), ("B", b)):
                if papers[k].config.get(param) != v:
                    raise TableError(f"{w}: '{param}' value for paper {k} disagrees with its config")
        cost, prior = float(d.get("cost", 0)), float(d.get("prior", 0.1))
        if cost < 0 or not 0 <= prior <= 1:
            raise TableError(f"{w}: cost must be >=0 and prior in [0,1]")
        diffs.append(Difference(did, cat, str(_req(d, "name", w)), a, b, param, cost, prior))
    # every config key that differs must be declared as a difference (no hidden diffs)
    declared = {d.param for d in diffs if d.param}
    keys = set(papers["A"].config) | set(papers["B"].config)
    hidden = sorted(k for k in keys if papers["A"].config.get(k) != papers["B"].config.get(k) and k not in declared)
    if hidden:
        raise TableError(f"config differs on undeclared parameters: {hidden}")
    seeds = int(obj.get("seeds", 20))
    if seeds < 2:
        raise TableError("seeds must be >= 2 (need uncertainty)")
    min_seeds = int(obj.get("min_seeds", min(6, seeds)))
    if not 2 <= min_seeds <= seeds:
        raise TableError("min_seeds must be between 2 and seeds")
    return Table(str(obj.get("title", "untitled")), str(_req(obj, "toy", "table")),
                 float(_req(obj, "budget", "table")), seeds,
                 float(obj.get("base_run_cost", 1)), papers, diffs, min_seeds)


def load(path: str) -> Table:
    with open(path, encoding="utf-8") as f:
        return parse(json.load(f))
