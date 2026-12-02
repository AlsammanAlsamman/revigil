# Local model benchmark

Run 2026-12-02 with `python benchmarks/run.py`. Recommended default: **qwen3.5:4b**.

| Model | Download | Score | Overview | Consistency (planted found / false alarms on clean) | Claims | Citations | Valid JSON | Speed |
|---|---|---|---|---|---|---|---|---|
| qwen3.5:4b | 3.3 GB | **100.0** | 1.00 | 4/4 / 0 | 1.00 | 1.00 | 100% | 86.5 tok/s |
| qwen3.5:9b | 6.6 GB | **91.2** | 1.00 | 4/4 / 2 | 1.00 | 1.00 | 100% | 53.2 tok/s |
| gemma4:e4b | 6.6 GB | **91.2** | 1.00 | 4/4 / 3 | 1.00 | 1.00 | 100% | 170.7 tok/s |
| gemma3:4b | 3.4 GB | **66.7** | 1.00 | 3/4 / 3 | 0.40 | 1.00 | 100% | 97.3 tok/s |
| granite4:3b | 2.1 GB | **62.7** | 1.00 | 3/4 / 2 | 0.60 | 0.50 | 100% | 117.6 tok/s |
| llama3.2:3b | 2.0 GB | **59.2** | 1.00 | 4/4 / 7 | 0.60 | 0.00 | 100% | 129.5 tok/s |
| phi4-mini | 2.5 GB | **45.5** | 1.00 | 0/4 / 4 | 0.60 | 0.62 | 100% | 105.1 tok/s |
