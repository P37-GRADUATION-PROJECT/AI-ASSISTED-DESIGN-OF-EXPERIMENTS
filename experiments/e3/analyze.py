"""E3 analysis: cowpea case study, Box-Behnken vs Bayesian optimization.

Usage:
    python experiments/e3/analyze.py [--out experiments/e3/results]

Reads the raw lab data from data/private/e3/ (weighed mass, measured pH,
two Lowry absorbances and the dilution of every tube) and recomputes
everything from it with the engine's own code: concentration and quality
flags (engine.assay), yield, the Box-Behnken quadratic model (engine.rsm),
the BO model's predictive checks (engine.bo) and the same-day validation.

The raw data is institute data and stays out of git (data/private/ is in
.gitignore), so the CSVs come from the team's shared folder. Writes
e3_summary.md to --out (committed) and e3_runs.csv, every tube with its yield
and flags, next to the raw data (not committed). The BO checks need BayBE
(requirements-engine.txt); without it they are skipped and the summary says so.
"""

from __future__ import annotations

import argparse
import csv
import math
import sys
from pathlib import Path

import numpy as np
from scipy import stats

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from engine.assay import AssaySettings, lowry  # noqa: E402
from engine.classical import to_coded  # noqa: E402
from engine.config import load_config  # noqa: E402
from engine.rsm import fit_quadratic, model_matrix  # noqa: E402

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "cowpea_v1.toml"
DATA = ROOT / "data" / "private" / "e3"
FACTORS = ["flour_g", "time", "ph"]
VOLUME_ML = 10.0  # water per tube; yield = conc (g/L) x 10 mL / flour (g) -> mg/g
SEED = 2026


def read(name: str, data: Path = DATA) -> list[dict]:
    with open(data / f"{name}.csv", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def num(x: str) -> float:
    return float(x) if x not in ("", None) else math.nan


def assay_settings() -> AssaySettings:
    cfg = load_config(CONFIG)
    a = cfg.assays["soluble_protein"]
    return AssaySettings(
        method="lowry",
        slope=a.slope,
        intercept=a.intercept,
        abs_min=a.abs_min,
        abs_max=a.abs_max,
        max_rel_diff=a.max_rel_diff,
    )


def compute(rows: list[dict], dataset: str, cal: AssaySettings) -> list[dict]:
    out = []
    for r in rows:
        res = lowry([num(r["abs1"]), num(r["abs2"])], num(r["dilution"]), cal)
        flour = num(r["flour_g"])
        out.append(
            {
                **r,
                "dataset": dataset,
                "soluble_protein": res.value,
                "yield_mg_per_g": res.value * VOLUME_ML / flour,
                "spread": abs(num(r["abs1"]) - num(r["abs2"])) / res.mean_absorbance,
                "flags": "; ".join(res.flags),
            }
        )
    return out


def tube_yield(absorbance: float, row: dict, cal: AssaySettings) -> float:
    conc = (absorbance - cal.intercept) / cal.slope * num(row["dilution"])
    return conc * VOLUME_ML / num(row["flour_g"])


def x_of(rows: list[dict]) -> np.ndarray:
    return np.array([[num(r[f]) for f in FACTORS] for r in rows])


def y_of(rows: list[dict]) -> np.ndarray:
    return np.array([r["yield_mg_per_g"] for r in rows])


def quad_interval(model, x_train, x_new) -> tuple[float, float, float]:
    """Prediction of the mean response with a 95 % confidence interval."""
    xm = model_matrix(to_coded(x_train, model.bounds))
    xn = model_matrix(to_coded(np.atleast_2d(x_new), model.bounds))[0]
    dof = model.n_obs - xm.shape[1]
    se = model.rmse * math.sqrt(xn @ np.linalg.pinv(xm.T @ xm) @ xn)
    m = float(xn @ model.coef)
    q = stats.t.ppf(0.975, dof)
    return m, m - q * se, m + q * se


def summary_stats(v: np.ndarray) -> dict:
    return {"values": v, "mean": v.mean(), "sd": v.std(ddof=1), "cv": v.std(ddof=1) / v.mean()}


def bo_checks(cfg, bo: list[dict], val_bo_x: np.ndarray) -> list[str] | None:
    try:
        import pandas as pd
        from baybe import Settings

        from engine.bo import build_campaign
    except ImportError:
        return None

    def hist(rows):
        return [
            {
                "run_id": r["run_id"],
                **{f: num(r[f]) for f in FACTORS},
                "soluble_protein": r["soluble_protein"],
                "yield_mg_per_g": r["yield_mg_per_g"],
            }
            for r in rows
        ]

    def posterior(campaign, x):
        p = campaign.posterior_stats(pd.DataFrame(np.atleast_2d(x), columns=FACTORS))
        return p["yield_mg_per_g_mean"].to_numpy(), p["yield_mg_per_g_std"].to_numpy()

    Settings(random_seed=SEED).activate()
    lines = [
        "| trained on | predicts | R² | RMSE (mg/g) | inside 95 % band |",
        "|---|---|---|---|---|",
    ]
    detail = []
    for train_rounds, test_round in [((1,), 2), ((1, 2), 3)]:
        train = [r for r in bo if int(r["round"]) in train_rounds]
        test = [r for r in bo if int(r["round"]) == test_round]
        mu, sd = posterior(build_campaign(cfg, hist(train), None), x_of(test))
        obs = y_of(test)
        r2 = 1 - ((obs - mu) ** 2).sum() / ((obs - obs.mean()) ** 2).sum()
        rmse = math.sqrt(((obs - mu) ** 2).mean())
        inside = int((np.abs(obs - mu) <= 1.96 * sd).sum())
        lines.append(
            f"| rounds {'+'.join(map(str, train_rounds))} ({len(train)} runs) | "
            f"round {test_round} | {r2:.2f} | {rmse:.1f} | {inside}/{len(test)} |"
        )
        for r, m, s, o in zip(test, mu, sd, obs, strict=True):
            detail.append(f"| {r['run_id']} | {m:.1f} ± {1.96 * s:.1f} | {o:.1f} |")

    c12 = build_campaign(cfg, hist(bo), None)
    bounds = [p.bounds for p in cfg.spec.parameters]
    axes = [np.linspace(lo, hi, n) for (lo, hi), n in zip(bounds, (17, 11, 13), strict=True)]
    grid = np.array(np.meshgrid(*axes, indexing="ij")).reshape(3, -1).T
    mu, sd = posterior(c12, grid)
    i = int(mu.argmax())
    vm, vs = posterior(c12, val_bo_x)
    lines += [
        "",
        "Per run (prediction ± 95 % band, measured):",
        "",
        "| run | predicted | measured |",
        "|---|---|---|",
        *detail,
        "",
        f"After 12 runs the model's best predicted condition (grid of {len(grid)} points) is "
        f"{grid[i, 0]:.2f} g, {grid[i, 1]:.0f} min, pH {grid[i, 2]:.1f}: "
        f"{mu[i]:.1f} ± {1.96 * sd[i]:.1f} mg/g. At the validated BO condition it predicts "
        f"{vm[0]:.1f} ± {1.96 * vs[0]:.1f} mg/g.",
    ]
    return lines


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=Path, default=HERE / "results")
    ap.add_argument("--data", type=Path, default=DATA, help="folder with the four raw CSV files")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    cfg = load_config(CONFIG)
    cal = assay_settings()
    pre = compute(read("preliminary", args.data), "preliminary", cal)
    bbd = compute(read("box_behnken", args.data), "box_behnken", cal)
    bo = compute(read("bo_rounds", args.data), "bo", cal)
    val = compute(read("validation", args.data), "validation", cal)
    allrows = pre + bbd + bo + val

    cols = [
        "dataset",
        "run_id",
        "date",
        "flour_g",
        "time",
        "ph",
        "abs1",
        "abs2",
        "dilution",
        "soluble_protein",
        "yield_mg_per_g",
        "spread",
        "flags",
        "notes",
    ]
    with open(args.data / "e3_runs.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in allrows:
            w.writerow({k: (f"{r[k]:.4f}" if isinstance(r[k], float) else r[k]) for k in cols})

    # Box-Behnken quadratic model on weighed mass and measured pH
    bounds = [p.bounds for p in cfg.spec.parameters]
    xb, yb = x_of(bbd), y_of(bbd)
    model = fit_quadratic(xb, yb, FACTORS, bounds)
    opt = model.optimum(seed=SEED)

    # same-day validation
    vbb = [r for r in val if r["replicate_of"] == "BBD-01"]
    vbo = [r for r in val if r["replicate_of"] == "BO1-02"]
    s_bb, s_bo = summary_stats(y_of(vbb)), summary_stats(y_of(vbo))
    welch = stats.ttest_ind(s_bo["values"], s_bb["values"], equal_var=False)
    bbd1 = next(r for r in bbd if r["run_id"] == "BBD-01")
    bo12 = next(r for r in bo if r["run_id"] == "BO1-02")
    m, lo, hi = quad_interval(model, xb, x_of(vbb).mean(0))

    # noise and the size of the winner's curse it can produce
    centre = np.array([r["yield_mg_per_g"] for r in bbd if r["point_type"] == "centre"])
    sd_c = centre.std(ddof=1)
    rng = np.random.default_rng(SEED)
    curse15 = rng.normal(0, sd_c, (200_000, 15)).max(1)

    flagged = [r for r in bbd + bo if r["flags"]]
    best_bo = max(bo, key=lambda r: r["yield_mg_per_g"])

    md = [
        "# E3 results (generated by experiments/e3/analyze.py; do not edit by hand)",
        "",
        f"Yield = Lowry concentration × {VOLUME_ML:g} mL / weighed flour. "
        f"Calibration: absorbance = {cal.slope} × g/L + {cal.intercept} "
        f"(from {CONFIG.name}); dilution per tube from the data.",
        "",
        "## Same-day validation (25 Dec 2026, one bath, one Lowry session)",
        "",
        "| condition | replicates (mg/g) | mean | CV | first measurement |",
        "|---|---|---|---|---|",
        f"| BO best (BO1-02) | {' / '.join(f'{v:.1f}' for v in s_bo['values'])} "
        f"| {s_bo['mean']:.1f} | "
        f"{100 * s_bo['cv']:.1f} % | {bo12['yield_mg_per_g']:.1f} |",
        f"| Box–Behnken best (BBD-01) | {' / '.join(f'{v:.1f}' for v in s_bb['values'])} "
        f"| {s_bb['mean']:.1f} | "
        f"{100 * s_bb['cv']:.1f} % | {bbd1['yield_mg_per_g']:.1f} |",
        "",
        f"Difference {s_bo['mean'] - s_bb['mean']:.1f} mg/g, Welch t = {welch.statistic:.2f}, "
        f"p = {welch.pvalue:.3f} (3 + 3 replicates). "
        "Box–Behnken tubes were read at 20×, BO tubes at 50×.",
        "",
        "## Why the Box–Behnken best did not repeat",
        "",
        f"BBD-01's two Lowry tubes: {bbd1['abs1']} → "
        f"{tube_yield(num(bbd1['abs1']), bbd1, cal):.1f} mg/g and "
        f"{bbd1['abs2']} → {tube_yield(num(bbd1['abs2']), bbd1, cal):.1f} mg/g "
        f"(spread {100 * bbd1['spread']:.0f} %, flagged by the engine's "
        f"{100 * cal.max_rel_diff:.0f} % limit).",
        "",
        f"Picking the highest of 15 runs with the centre-point noise (SD {sd_c:.1f} mg/g) "
        f"inflates it by about {curse15.mean():.0f} mg/g on average "
        f"({np.percentile(curse15, 95):.0f} at the 95th percentile); "
        f"the observed drop is {bbd1['yield_mg_per_g'] - s_bb['mean']:.0f} mg/g.",
        "",
        f"The Box–Behnken model predicts {m:.0f} mg/g (95 % CI {lo:.0f}–{hi:.0f}) "
        "at the validated condition.",
        "",
        "## Box–Behnken quadratic model (15 runs)",
        "",
        f"R² {model.r2:.3f}, adjusted R² {model.adj_r2:.3f}, Q² (leave-one-out) {model.q2:.3f}, "
        f"RMSE {model.rmse:.1f} mg/g.",
        "",
        "| term | coefficient (coded) |",
        "|---|---|",
        *[f"| {k} | {v:.2f} |" for k, v in model.coefficients.items()],
        "",
        f"Predicted optimum: {opt['factors']['flour_g']:.2f} g, {opt['factors']['time']:.0f} min, "
        f"pH {opt['factors']['ph']:.2f} → {opt['predicted']:.0f} mg/g"
        + (f" (on the range limit for {', '.join(opt['on_limit'])})." if opt["on_limit"] else "."),
        "",
        "## BO campaign (12 runs, 3 rounds of 4)",
        "",
        f"Best measured: {best_bo['run_id']}, {best_bo['yield_mg_per_g']:.1f} mg/g.",
        "",
    ]
    checks = bo_checks(cfg, bo, x_of(vbo).mean(0))
    md += (
        checks
        if checks
        else ["BO model checks skipped: BayBE is not installed (`make install-engine`)."]
    )
    md += [
        "",
        "## Runs the engine flags",
        "",
        "| run | yield | flags |",
        "|---|---|---|",
        *[f"| {r['run_id']} | {r['yield_mg_per_g']:.1f} | {r['flags']} |" for r in flagged],
        "",
    ]
    (args.out / "e3_summary.md").write_text("\n".join(md), encoding="utf-8")
    print(f"wrote {args.out / 'e3_summary.md'} and {args.data / 'e3_runs.csv'}")


if __name__ == "__main__":
    main()
