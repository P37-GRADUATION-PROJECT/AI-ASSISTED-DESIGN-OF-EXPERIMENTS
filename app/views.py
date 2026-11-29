"""Turn campaigns into what the pages show: the plate and the selected run.

The lab view never shows model predictions (they stay in plan.json), so the
person measuring is not nudged towards an expected value.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from app.campaigns import Campaign, Round
from engine.interface import Run


@dataclass
class Well:
    run_id: str
    column: int
    state: str  # measured | pending (round has results, this run not) | waiting
    tint: float | None = None  # 0..1 position on the response scale, measured only
    value: str = ""
    deviated: bool = False  # a condition was applied differently from the plan
    has_note: bool = False
    best: bool = False  # the campaign's best result so far


@dataclass
class PlateRow:
    round: Round
    wells: list[Well]
    caption: str
    first: bool = True  # a long round (e.g. a 15-run design) wraps onto more rows


# Wells per plate row; a longer round wraps, like a design laid out on a plate.
ROW_WIDTH = 8


@dataclass
class Plate:
    response: str
    unit: str
    low: float
    high: float
    rows: list[PlateRow] = field(default_factory=list)
    columns: int = 0

    @property
    def wrapped(self) -> bool:
        """A round spans several rows, so column numbers would not be run numbers."""
        return any(not r.first for r in self.rows)


def fmt(value: float, decimals: int = 2) -> str:
    return f"{value:.{decimals}f}"


def _scale(c: Campaign) -> tuple[str, str, float, float]:
    r = c.cfg.response(c.cfg.spec.objective.name)
    # The scale spans this campaign's own results, so the best and worst runs
    # stand apart; the legend prints the span. Before there are two different
    # results, the config's expected range is used.
    values = [float(run[r.name]) for run in c.history if r.name in run]
    if values and max(values) > min(values):
        lo, hi = min(values), max(values)
    elif r.low is not None and r.high is not None and r.high > r.low:
        lo, hi = r.low, r.high
    else:
        lo, hi = 0.0, 1.0
    return r.name, r.unit, lo, hi


@dataclass
class Best:
    """The best saved result so far, for the strip above the panes."""

    run_id: str
    round: int
    value: str
    unit: str
    response: str
    conditions: list[tuple[str, str, str]]  # factor, applied value, unit
    n_results: int
    gain: str | None = None  # percent better than round 1's best, once later rounds exist


def best(c: Campaign) -> Best | None:
    r = c.cfg.response(c.cfg.spec.objective.name)
    minimize = r.goal.value == "min"
    found = [
        (rnd.number, rid, m) for rnd in c.rounds for rid, m in rnd.measured.items() if r.name in m
    ]
    if not found:
        return None
    pick = min if minimize else max
    number, rid, run = pick(found, key=lambda t: float(t[2][r.name]))
    value = float(run[r.name])
    conditions = [
        (f.name, f"{float(run[f.name]):.{f.decimals}f}", f.unit or "")
        for f in c.cfg.factors
        if f.name in run
    ]
    gain = None
    first = found[0][0]
    if any(n != first for n, _, _ in found):
        start = pick(float(m[r.name]) for n, _, m in found if n == first)
        if start and value != start:
            pct = (value - start) / abs(start) * 100 * (-1 if minimize else 1)
            gain = f"{pct:.1f}"
    return Best(rid, number, f"{value:.2f}", r.unit, r.name, conditions, len(found), gain)


def deviations(c: Campaign, planned: Run, measured: Run) -> list[str]:
    """Factors whose applied value differs from the plan (at the lab's precision)."""
    out = []
    for f in c.cfg.factors:
        a, b = float(planned[f.name]), float(measured[f.name])
        if abs(a - b) > 0.5 * 10 ** (-f.decimals):
            out.append(f.name)
    return out


def plate(c: Campaign) -> Plate:
    name, unit, lo, hi = _scale(c)
    p = Plate(name, unit, lo, hi)
    top = best(c)
    for rnd in c.rounds:
        measured = rnd.measured
        wells = []
        for i, run in enumerate(rnd.runs, start=1):
            rid = str(run["run_id"])
            m = measured.get(rid)
            if m is None:
                wells.append(Well(rid, i, "waiting" if rnd.status == "waiting" else "pending"))
                continue
            v = float(m[name])
            wells.append(
                Well(
                    rid,
                    i,
                    "measured",
                    tint=min(1.0, max(0.0, (v - lo) / (hi - lo))),
                    value=f"{v:.2f}",
                    deviated=bool(deviations(c, run, m)),
                    has_note=bool(m.get("notes")),
                    best=top is not None and rid == top.run_id,
                )
            )
        done = len(measured)
        if rnd.status == "waiting":
            caption = "Waiting for results"
        elif done == len(rnd.runs):
            caption = f"{done} of {done} measured"
        else:
            caption = f"{done} of {len(rnd.runs)} measured"
        for start in range(0, len(wells), ROW_WIDTH):
            chunk = wells[start : start + ROW_WIDTH]
            p.rows.append(PlateRow(rnd, chunk, caption, first=start == 0))
            p.columns = max(p.columns, len(chunk))
    return p


@dataclass
class Cell:
    text: str
    planned: str | None = None  # set when the applied value differs from the plan
    outside: bool = False


@dataclass
class RunRow:
    run_id: str
    point_type: str
    state: str  # measured | pending | waiting
    factors: list[Cell]
    responses: list[str]  # formatted, "" when not measured
    notes: str


@dataclass
class RunTable:
    round: Round
    unsaved: bool  # rows come from an uploaded sheet that is not saved yet
    factor_heads: list[tuple[str, str]]  # name, unit
    response_heads: list[tuple[str, str]]
    rows: list[RunRow]


def run_table(c: Campaign, rnd: Round) -> RunTable:
    """The round's runs; with an unsaved upload, its values are shown instead."""
    source = rnd.upload or rnd.results
    measured = {str(r["run_id"]): r for r in source.measured} if source else {}
    pending = set(source.pending) if source else set()
    bounds = {p.name: p.bounds for p in c.cfg.spec.parameters}
    rows = []
    for run in rnd.runs:
        rid = str(run["run_id"])
        m = measured.get(rid)
        moved = set(deviations(c, run, m)) if m else set()
        cells = []
        for f in c.cfg.factors:
            planned = float(run[f.name])
            used = float(m[f.name]) if f.name in moved else planned
            lo, hi = bounds[f.name]
            cells.append(
                Cell(
                    fmt(used, f.decimals),
                    fmt(planned, f.decimals) if f.name in moved else None,
                    not lo <= used <= hi,
                )
            )
        responses = [fmt(float(m[r.name]), 2) if m and r.name in m else "" for r in c.cfg.responses]
        state = "measured" if m else ("pending" if rid in pending else "waiting")
        rows.append(
            RunRow(
                rid,
                str(run.get("point_type", "")),
                state,
                cells,
                responses,
                str(m.get("notes", "")) if m else "",
            )
        )
    return RunTable(
        rnd,
        rnd.upload is not None,
        [(f.name, f.unit) for f in c.cfg.factors],
        [(r.name, r.unit) for r in c.cfg.responses],
        rows,
    )


@dataclass
class Progress:
    """Measured target per run in campaign order, and the best so far, as SVG geometry."""

    width: int
    height: int
    points: list[tuple[float, float, str]]  # x, y, tooltip
    best_path: str
    y_ticks: list[tuple[float, str]]
    x_ticks: list[tuple[float, str]]
    plot: tuple[float, float, float, float]  # left, top, right, bottom
    label: str


def _nice_step(rough: float) -> tuple[float, int]:
    """A tick step of 1, 2, 2.5 or 5 times a power of ten, and the decimals it needs."""
    power = math.floor(math.log10(rough))
    for m in (1, 2, 2.5, 5, 10):
        if m * 10**power >= rough:
            break
    step = m * 10**power
    decimals = max(0, -power + (1 if m == 2.5 else 0))
    return step, decimals


def progress(c: Campaign, width: int = 520, height: int = 220) -> Progress | None:
    r = c.cfg.response(c.cfg.spec.objective.name)
    values = []
    for rnd in c.rounds:
        for run in rnd.runs:
            m = rnd.measured.get(str(run["run_id"]))
            if m is not None and r.name in m:
                values.append((str(run["run_id"]), float(m[r.name])))
    if len(values) < 2:
        return None
    left, top, right, bottom = 44.0, 12.0, width - 12.0, height - 28.0
    lo, hi = min(v for _, v in values), max(v for _, v in values)
    step, decimals = _nice_step((hi - lo) / 4 or abs(hi) * 0.1 or 0.1)
    lo, hi = math.floor(lo / step) * step, math.ceil(hi / step) * step
    if hi - lo < step * 2:  # keep at least three gridlines
        lo, hi = lo - step, hi + step
    n = len(values)

    def x(i: int) -> float:
        return left + (right - left) * (i / (n - 1))

    def y(v: float) -> float:
        return bottom - (bottom - top) * (v - lo) / (hi - lo)

    maximize = r.goal.value == "max"
    pts, path, best = [], [], None
    for i, (rid, v) in enumerate(values):
        best = v if best is None else (max(best, v) if maximize else min(best, v))
        pts.append((round(x(i), 1), round(y(v), 1), f"{rid}: {v:.2f} {r.unit}"))
        # best-so-far as a step line: flat until a run beats it
        path.append(f"M{x(i):.1f},{y(best):.1f}" if i == 0 else f"H{x(i):.1f}V{y(best):.1f}")
    count = round((hi - lo) / step)
    y_ticks = [
        (round(y(lo + k * step), 1), f"{lo + k * step:.{decimals}f}") for k in range(count + 1)
    ]
    every = max(1, n // 8)
    x_ticks = [(round(x(i), 1), str(i + 1)) for i in range(0, n, every)]
    label = f"{r.name.replace('_', ' ')} ({r.unit})"
    return Progress(
        width, height, pts, "".join(path), y_ticks, x_ticks, (left, top, right, bottom), label
    )
