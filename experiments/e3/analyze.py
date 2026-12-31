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
                "absorbance": res.mean_absorbance,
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


# ---------------------------------------------------------------- figures
# Same palette and typography as experiments/e1/summarize.py, so the E1 and E3
# figures read as one set in the report.
INK, MUTED, GRID = "#1E293B", "#64748B", "#E2E8F0"
C_BBD, C_BO = "#1F3A5F", "#2a78d6"


def _style(ax) -> None:
    ax.grid(axis="y", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.spines["left"].set_color(MUTED)
    ax.spines["bottom"].set_color(MUTED)
    ax.tick_params(colors=MUTED)


def fig_validation(plt, bbd1, bo12, s_bb, s_bo, welch, path) -> None:
    """Each method's best condition, rerun three times on one day."""
    fig, ax = plt.subplots(figsize=(5.0, 3.6))
    for x, stats_, first, colour in (
        (0, s_bb, bbd1["yield_mg_per_g"], C_BBD),
        (1, s_bo, bo12["yield_mg_per_g"], C_BO),
    ):
        ax.plot(
            [x - 0.17, x + 0.17],
            [stats_["mean"]] * 2,
            color=colour,
            linewidth=2.4,
            solid_capstyle="butt",
            zorder=3,
        )
        jitter = np.linspace(-0.10, 0.10, len(stats_["values"]))
        ax.scatter(
            x + jitter,
            stats_["values"],
            s=26,
            color=colour,
            zorder=4,
            edgecolor="white",
            linewidth=0.6,
        )
        ax.scatter(
            [x - 0.30],
            [first],
            s=34,
            facecolor="white",
            edgecolor=colour,
            linewidth=1.3,
            zorder=4,
            marker="o",
        )
        ax.annotate(
            "",
            xy=(x - 0.20, stats_["mean"]),
            xytext=(x - 0.30, first),
            arrowprops={
                "arrowstyle": "->",
                "color": MUTED,
                "linewidth": 0.8,
                "shrinkA": 3,
                "shrinkB": 3,
            },
        )
        ax.text(
            x + 0.22,
            stats_["mean"],
            f"{stats_['mean']:.1f}",
            color=colour,
            fontsize=9,
            va="center",
            fontweight="bold",
        )
        ax.text(
            x - 0.32, first, f"{first:.1f}  ", color=MUTED, fontsize=8.5, va="center", ha="right"
        )
    ax.set_xticks([0, 1])
    ax.set_xticklabels(
        [
            "Box–Behnken best\n0.10 g · 10 min · pH 8.5 · 20×",
            "BO best\n0.29 g · 23 min · pH 9.9 · 50×",
        ]
    )
    ax.set_xlim(-0.65, 1.42)
    ax.set_ylabel("Yield (mg protein / g flour)")
    ax.set_title("The BO condition repeated; the Box–Behnken condition did not", fontsize=9.5)
    _style(ax)
    fig.text(
        0.5,
        0.015,
        f"Open circle: the single campaign measurement. Filled: three replicates on "
        f"25 Dec, one bath,\none Lowry session. Difference {s_bo['mean'] - s_bb['mean']:.1f}"
        f" mg/g, Welch p = {welch.pvalue:.3f} (n = 3 + 3).",
        ha="center",
        fontsize=8,
        color=MUTED,
    )
    fig.tight_layout(rect=(0, 0.11, 1, 1))
    fig.savefig(path, dpi=200)
    plt.close(fig)


def fig_best_so_far(plt, bbd, bo, s_bb, s_bo, path) -> None:
    """Best yield measured so far, against the number of lab runs spent."""
    fig, ax = plt.subplots(figsize=(5.4, 3.6))
    for rows, key, colour, label, vstats in (
        (bbd, "run_order", C_BBD, "Box–Behnken", s_bb),
        (bo, "run_id", C_BO, "Bayesian optimization", s_bo),
    ):
        ordered = sorted(rows, key=lambda r: int(r[key]) if key == "run_order" else r[key])
        best = np.maximum.accumulate([r["yield_mg_per_g"] for r in ordered])
        n = np.arange(1, len(best) + 1)
        ax.step(n, best, where="post", color=colour, linewidth=1.8, label=label)
        ax.scatter(
            n, [r["yield_mg_per_g"] for r in ordered], s=14, color=colour, alpha=0.45, zorder=2
        )
        end = len(best)
        ax.plot(
            [end, end + 3],
            [best[-1], vstats["mean"]],
            color=colour,
            linewidth=1.2,
            linestyle=":",
            zorder=3,
        )
        ax.scatter(
            [end + 3],
            [vstats["mean"]],
            s=46,
            marker="D",
            color=colour,
            edgecolor="white",
            linewidth=0.8,
            zorder=4,
        )
        ax.text(
            end + 3.3,
            vstats["mean"],
            f"{vstats['mean']:.0f}",
            color=colour,
            fontsize=9,
            va="center",
            fontweight="bold",
        )
    flagged = min(bo, key=lambda r: r["yield_mg_per_g"])
    i = sorted(bo, key=lambda r: r["run_id"]).index(flagged) + 1
    ax.annotate(
        f"{flagged['run_id']}: flagged by the engine",
        xy=(i, flagged["yield_mg_per_g"]),
        xytext=(i + 1.4, flagged["yield_mg_per_g"] - 1),
        fontsize=8,
        color=MUTED,
        arrowprops={"arrowstyle": "->", "color": MUTED, "linewidth": 0.8},
    )
    ax.set_xlabel("Lab runs used (diamond: + 3 validation replicates)")
    ax.set_ylabel("Best yield so far (mg/g)")
    ax.set_title("Box–Behnken led on the campaign numbers, not after validation", fontsize=9.5)
    ax.set_xlim(0, 23)
    ax.legend(frameon=False, fontsize=8.5, loc="center right")
    _style(ax)
    fig.tight_layout()
    fig.savefig(path, dpi=200)
    plt.close(fig)


def fig_measurement_quality(plt, groups, cal, path) -> None:
    """Why the low-flour readings are fragile: spread against signal."""
    fig, ax = plt.subplots(figsize=(5.8, 3.9))
    styles = {
        "box_behnken": (C_BBD, "o", "Box–Behnken (23 Dec)"),
        "bo": (C_BO, "s", "BO rounds (24–25 Dec)"),
        "preliminary": ("#0F766E", "^", "Preliminary (22 Dec)"),
        "validation": ("#B45309", "D", "Validation (25 Dec)"),
    }
    ax.axhspan(0, 15, color=GRID, alpha=0.55, linewidth=0, zorder=0)
    ax.text(1.06, 9.0, "engine's\n15 % limit", fontsize=8, color=MUTED, va="center")
    for name, rows in groups.items():
        colour, marker, label = styles[name]
        ax.scatter(
            [r["absorbance"] for r in rows],
            [100 * r["spread"] for r in rows],
            s=26,
            color=colour,
            marker=marker,
            edgecolor="white",
            linewidth=0.5,
            label=label,
            zorder=3,
        )
    worst = max(groups["box_behnken"], key=lambda r: r["spread"])
    ax.annotate(
        f"{worst['run_id']}: the Box–Behnken best\n(tubes {worst['abs1']} and {worst['abs2']})",
        xy=(worst["absorbance"], 100 * worst["spread"]),
        xytext=(worst["absorbance"] + 0.05, 100 * worst["spread"] - 7.2),
        fontsize=8,
        color=INK,
        arrowprops={"arrowstyle": "->", "color": MUTED, "linewidth": 0.8},
    )
    ax.set_xlabel("Mean absorbance of the duplicate pair")
    ax.set_ylabel("Spread between the two tubes (% of their mean)")
    ax.set_title("Every disagreement over the limit sits at low absorbance", fontsize=9.5)
    ax.set_xlim(0.1, 1.22)
    ax.set_ylim(-1.5, 32)
    ax.legend(
        frameon=False,
        fontsize=8,
        loc="upper right",
        ncol=2,
        columnspacing=1.0,
        handletextpad=0.4,
    )
    _style(ax)
    fig.text(
        0.5,
        0.015,
        "The 22 Dec runs read just as low and stayed under the limit, so a low signal is a "
        "necessary\ncondition for the large spreads, not the whole explanation.",
        ha="center",
        fontsize=8,
        color=MUTED,
    )
    fig.tight_layout(rect=(0, 0.1, 1, 1))
    fig.savefig(path, dpi=200)
    plt.close(fig)


def write_figures(out, pre, bbd, bo, val, bbd1, bo12, s_bb, s_bo, welch, cal) -> list[str]:
    """Write the three report figures. Returns their file names, or [] without matplotlib."""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return []

    plt.rcParams.update(
        {
            "font.size": 9,
            "axes.edgecolor": MUTED,
            "text.color": INK,
            "axes.labelcolor": INK,
            "savefig.facecolor": "white",
        }
    )
    groups = {"preliminary": pre, "box_behnken": bbd, "bo": bo, "validation": val}
    fig_validation(plt, bbd1, bo12, s_bb, s_bo, welch, out / "e3_validation.png")
    fig_best_so_far(plt, bbd, bo, s_bb, s_bo, out / "e3_best_so_far.png")
    fig_measurement_quality(plt, groups, cal, out / "e3_measurement_quality.png")
    return ["e3_validation.png", "e3_best_so_far.png", "e3_measurement_quality.png"]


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
    names = write_figures(args.out, pre, bbd, bo, val, bbd1, bo12, s_bb, s_bo, welch, cal)
    if names:
        md += ["## Figures", "", *[f"![{n[3:-4].replace('_', ' ')}]({n})" for n in names], ""]
    else:
        md += [
            "## Figures",
            "",
            "Skipped: matplotlib is not installed (`make install-engine`).",
            "",
        ]

    (args.out / "e3_summary.md").write_text("\n".join(md), encoding="utf-8")
    print(
        f"wrote {args.out / 'e3_summary.md'}, {len(names)} figures and {args.data / 'e3_runs.csv'}"
    )


if __name__ == "__main__":
    main()
