# E3: lab case study, cowpea protein extraction

**Question.** On a real optimization at the institute, does Bayesian optimization
find a condition at least as good as a classical Box–Behnken design?

**Problem.** Cowpea flour (Ingro) in 10 mL water, ultrasonic bath. Factors: flour
0.1–0.5 g, time 10–60 min, pH 7–10. Response: soluble protein per gram of flour
(Lowry), maximized. Config: `cowpea_v1.toml`.

**Runs (22–25 Dec 2026).** Preliminary set (6), Box–Behnken (15, 23 Dec),
BO 3 rounds × 4 (24–25 Dec), and a same-day validation of each method's best
condition with 3 replicates (25 Dec).

## Reproduce

The raw measurements are institute data and are not in git. Put the four CSV
files from the team's shared folder in `data/private/e3/`
(`preliminary.csv`, `box_behnken.csv`, `bo_rounds.csv`, `validation.csv`), then:

```bash
make install-engine          # BayBE, for the BO model checks
.venv/bin/python experiments/e3/analyze.py
```

This rewrites `results/e3_summary.md` and the three figures next to it (all
committed), and writes `data/private/e3/e3_runs.csv` (every tube, local only).
Running it twice on one machine gives byte-identical files. The summary is
byte-identical across machines too; the figures are not, because fonts differ
between macOS and Linux.

Without matplotlib the figures are skipped, and without BayBE the BO model
checks are skipped; in both cases the summary says so.

## Figures

| file | what it shows |
|---|---|
| `results/e3_validation.png` | each method's best condition, rerun three times on one day |
| `results/e3_best_so_far.png` | best yield against lab runs spent, campaign and validation |
| `results/e3_measurement_quality.png` | duplicate-tube spread against signal level |

## Results

See [`results/e3_summary.md`](results/e3_summary.md).

This is one case study with three replicates per validated condition, not a
statistical test of the methods; E1 is the benchmark over 20 seeds.

## Limitations

These are closed: the supernatants were discarded after 25 Dec 2026, so no
reading can be repeated. They belong in the report as they stand.

**One calibration curve for every session.** The lab uses a fixed Lowry curve
(slope 4.6113, intercept 0.0583) rather than reading BSA standards each
session, confirmed by the lab on 27 Dec. The same condition measured on 22 and
23 Dec differs by 1-3 % at pH 7, 7 % at pH 8.5 and 12-26 % at pH 10, so the gap
grows with pH rather than looking like a constant shift. Without per-session
standards we cannot test whether calibration drift contributes, and the
preliminary set carries no confirmed pH values either, so it feeds no model.

**BBD-01's reading cannot be rechecked.** Its two Lowry tubes gave 168.3 and
243.2 mg/g (28 % apart, over the engine's 15 % limit) and their mean, 205.7,
was the campaign's best result. The validation replicates average 159.5, which
sits near the first tube. Which tube was wrong cannot now be established.

**BBD-04 was read above the calibration ceiling.** Its mean absorbance is
1.0075 against an `abs_max` of 1.0. At 203.7 mg/g it is within the top band of
results and so unlikely to change the ranking, but it is unverified.

**The two validation arms were read at different dilutions.** Box-Behnken tubes
at 20x, BO tubes at 50x, chosen so each sat in a good absorbance range. Reading
one Box-Behnken tube at both dilutions would have bounded the effect; no
supernatant was left for it. The arms are otherwise matched: one day, one bath,
one Lowry session.

**Calendar cost is not in the run counts.** The Box-Behnken design is one
batch: its 15 runs took five to six hours, a single session on 23 Dec. The BO
campaign is sequential and the whole workflow repeats every round, from
weighing to reading the plate, so its 12 runs took a day and a half to two days
(rounds 1 and 2 on 24 Dec, round 3 on 25 Dec). Both figures are the lab's,
given on 27 Dec. A comparison counted in runs alone hides this: BO used fewer
runs and more than twice the calendar time.
