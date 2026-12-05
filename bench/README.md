# LLM benchmark harness

A small, stdlib-only Python harness that tests local LLMs for **speed** (prompt processing and generation at ~11K and
~80K tokens), **coding accuracy** (5 tasks × 3 samples, checked by unit tests) and **refusals** (10
edgy-but-legitimate prompts). It runs against llama.cpp behind [llama-swap](https://github.com/mostlygeek/llama-swap),
or against LM Studio.

**Results: [results/](results/README.md)**: every model on the RTX 4090 and on the Mac, Qwen4 in detail, charts
and raw data.

![Generation speed on the RTX 4090](results/charts/4090-generation.svg)

## Files

| File | What it is |
|---|---|
| [METHODOLOGY.md](METHODOLOGY.md) | Test design, hardware and software, limitations, how to reproduce |
| [bench.py](bench.py) | The harness: speed, coding and refusal tests, with an idle guard for shared llama-swap servers |
| [bench_lmstudio.py](bench_lmstudio.py) | Runs bench.py's tests against an LM Studio server instead |
| [tasks.py](tasks.py) | The 5 coding prompts and their unit tests |
| [make_charts.py](make_charts.py) | Builds the SVG charts in `results/charts/` from the raw data |
| [models.yaml](models.yaml) | llama-swap / llama-server config for every model tested on the 4090 |
| [run-batch.sh](run-batch.sh) | The November 2026 batch, as run |
| [results/](results/README.md) | Reports, charts, and raw data (`results/data/`) |

## Run it

```bash
# llama.cpp behind llama-swap (the 4090)
export LLAMA_SWAP_URL=http://127.0.0.1:8081 LLAMA_SWAP_KEY=sk-...
python3 bench/bench.py qwen4-35b-a3b muse-glimmer-30b        # any llama-swap model names
python3 bench/bench.py qwen4-35b-a3b --only speed             # or --only code / --only refusal

# LM Studio (the Mac)
LMSTUDIO_URL=http://<mac>:1234 python3 bench/bench_lmstudio.py unsloth/qwen4-35b-a3b

# rebuild the charts after any run
python3 bench/make_charts.py
```

Results are appended to `results/data/results.jsonl` (`results/data/lmstudio/` for LM Studio) and every failing
coding answer to `failures.jsonl` next to it. The speed prompts are built from llama.cpp's source at a pinned commit;
see [METHODOLOGY.md](METHODOLOGY.md#1-speed) for the one-time setup.
