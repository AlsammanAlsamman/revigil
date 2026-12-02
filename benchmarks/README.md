# Local model benchmark

How Revigil picks its default local model: by testing models on the tasks Revigil actually gives them, not by leaderboards.

```
python benchmarks/run.py                 # every catalogue model installed in Ollama
python benchmarks/run.py qwen3.5:4b      # just these
```

## The test material

Everything here is invented: no real manuscript, author or journal.

- `manuscript_a.txt`: a cohort study with planted problems.
  - The abstract reports P = 0.003, but the results give 0.03.
  - The abstract gives a median follow-up of 5.2 years, but the results give 4.6.
  - The abstract says "both men and women", but the results show the effect in women only.
  - The abstract claims "a clear dose-response", but the results find no trend across quartiles.
  - It also makes a causal supplementation claim from observational data.
  - Trap: 421 enrolled and 412 analysed is explained by 9 exclusions, so it is not an error.
- `manuscript_b.txt`: a clean greenhouse experiment. Any "mismatch" a model reports here is a false alarm.
- `gold.json`: the expected answers, plus 8 sentence/cited-title pairs (4 that fit, 4 that do not).

## The score (0-100)

| Task | Weight | What counts |
|---|---|---|
| Overview | 15% | aim, design and sample size found; at least 3 main claims |
| Consistency | 35% | 75% for planted mismatches found, 25% for no false alarms (on the clean manuscript, or beyond two extra on manuscript A) |
| Claims | 30% | each of 5 claims judged supported / weak / contradicted as expected |
| Citations | 20% | each of 8 pairs judged supports / unrelated as expected |

Ties within 3 points go to the smaller download, because it runs on more reviewers' computers. Speeds depend on the hardware; the published run used one NVIDIA RTX 4000 Ada (20 GB).

The run writes `results.json` (everything), `RESULTS.md` (the table) and `src/revigil/data/benchmark.json` (the scores and the recommended model shown in the app).

A benchmark this small can be overfitted. Treat it as a sanity check that a model can do Revigil's tasks, and add cases (in `gold.json` and new invented manuscripts) when you find something a model gets wrong on real reading.
