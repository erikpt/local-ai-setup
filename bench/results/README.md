# Benchmark results

Open-weight LLMs tested for speed, coding accuracy and refusals on two machines: a **24 GB RTX 4090** running
llama.cpp, and a **48 GB Mac mini M4 Pro** running LM Studio. The harness that produced these numbers, and how to run
it, is one level up in [`bench/`](../); how the tests work and their limits are in
[METHODOLOGY.md](../METHODOLOGY.md).

![Generation speed on the RTX 4090](charts/4090-generation.svg)

![Qwen4, RTX 4090 vs Mac](charts/qwen4-compare-generation.svg)

## Reports

| Report | What it covers |
|---|---|
| [**All models on the RTX 4090**](ALL-MODELS-4090.md) | 12 models (Qwen4, Qwen3.8, Granite 4.2, Muse Glimmer, Gemma 4 and uncensored variants) at 128K context: speed, coding, refusals |
| [**All models on the Mac**](ALL-MODELS-MAC.md) | 8 models and a fine-tune (14 builds) on a Mac mini M4 Pro under LM Studio, across its llama.cpp, `mlx-llm` and oMLX engines: Qwen4, Nemotron 3.5 Lightning and 3 Nano, Inkling 2 Mini, Bonsai 27B, Muse Glimmer, Gemma 4, Qwen3.8; and how they compare with the 4090 |
| [**Qwen4 35B-A3B on the RTX 4090**](QWEN4-4090.md) | The fastest model here, in detail: up to 384K context, 8-bit vs 4-bit KV cache quality, replication |
| [**Qwen4 35B-A3B on the Mac**](QWEN4-MAC.md) | The same model on a Mac mini M4 Pro: 256K context, 15/15 coding (44/50 on 50 samples), ~37 t/s as a GGUF; 62 t/s as an MLX build on oMLX; four builds, three engines |
| [**Qwen4: 4090 vs Mac, side by side**](QWEN4-COMPARE.md) | Same file, same context: equal quality, 4090 ~22× faster at reading prompts, ~3.7× at writing (~10× and ~2.2× against the Mac's fastest build) |
| [**Speech-to-text on the 4090**](SPEECH-TO-TEXT.md) | fluid-speech-pro, Qwen3-ASR 1.7B, Nemotron 3.5 streaming and Whisper turbo: accuracy on 9 test sets, speed, latency, VRAM, behaviour on silence |

## Headlines

- **Qwen4 35B-A3B is the fastest model on both machines.** On the 4090 it generates ~138 t/s (3× the next-best
  30B-class model), reads an 80K-token prompt in 11 s, and fits 256K of context (384K with a 4-bit KV cache). Coding:
  13/15. Refusals: 0/10.
- **Muse Glimmer 30B and Gemma 4 31B have the best coding scores** (15/15 on the 4090). Muse Glimmer is the faster
  of the two, especially at long context.
- **The Mac matches the 4090 on coding but not on speed.** Dense ~30B models read prompts 29–38× slower and generate
  2.6–5.4× slower than on the 4090. An 80K-token prompt waits 16–18 minutes for the first token. Qwen4, a
  mixture-of-experts model, cuts that to about 6 minutes, generates ~37 t/s, and scored 15/15 on coding. Its MLX
  build on the oMLX engine is faster still: 62 t/s, and 2.4 minutes for an 80K prompt.

## Data

Everything the reports are built from is in [`data/`](data/):

| File | What it is |
|---|---|
| [`results.jsonl`](data/results.jsonl) | 4090 results, one line per run (all builds and dates kept) |
| [`failures.jsonl`](data/failures.jsonl) | Every failing coding answer on the 4090, verbatim, with the error |
| [`lmstudio/`](data/lmstudio/) | The same for the Mac: `results.jsonl`, `failures.jsonl` and run logs |
| [`qwen4-context-4090.json`](data/qwen4-context-4090.json) | Qwen4 context-capacity tests (VRAM and speed at 128K, 256K, 384K) |
| `run-*.log` | Console logs of each benchmark run |

The charts in [`charts/`](charts/) are SVG files generated from this data by
[`make_charts.py`](../make_charts.py): `python3 bench/make_charts.py`.
