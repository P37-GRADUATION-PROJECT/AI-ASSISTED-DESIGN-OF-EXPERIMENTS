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

This rewrites `results/e3_summary.md` (committed) and writes
`data/private/e3/e3_runs.csv` (every tube, local only). The run is
deterministic: running it twice gives the same file.

## Results

See [`results/e3_summary.md`](results/e3_summary.md).

This is one case study with three replicates per validated condition, not a
statistical test of the methods; E1 is the benchmark over 20 seeds.
