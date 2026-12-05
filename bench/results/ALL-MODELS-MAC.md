# All models on a Mac (LM Studio)

Four open-weight models, run on an **Apple-silicon Mac with 48 GB of unified memory under LM Studio**, with the same
speed, coding and refusal tests as the [4090 results](ALL-MODELS-4090.md). How the Mac runs differ from the 4090
ones: [METHODOLOGY.md](../METHODOLOGY.md#lm-studio-mac-runs).

## Test system

| Component | Spec |
|---|---|
| Machine | Mac mini (2024), Apple M4 Pro (model Mac16,11), 48 GB unified memory |
| Inference | LM Studio, reached over the LAN through its REST API (`/api/v0/chat/completions`) |
| Runtimes | MLX `mlx-llm` 1.15.2 (Qwen3.8); llama.cpp Metal runtime (Muse Glimmer, Gemma 4: version not recorded; Qwen4: 2.86.0, after an update) |
| Harness | [`bench_lmstudio.py`](../bench_lmstudio.py), which runs [`bench.py`](../bench.py)'s tests against LM Studio |
| Settings | LM Studio's defaults for sampling and reasoning effort; context and slots per model in [the models table](#the-models) |
| Run dates | 2026-12-03 to 2026-12-05 |

## TL;DR

- **Coding is about the same as on the 4090; speed is not.** The dense models' prefill is 29–38× slower and their
  generation 2.6–5.4× slower. An 80K-token prompt waits 16–18 minutes for its first token, which rules out
  long-context agent work with them on this Mac.
- **Qwen4 35B-A3B is the best model on the Mac.** Activating only 3B parameters per token, it generates ~35 t/s
  (about 3× the dense models), waits 5 minutes rather than 16–18 for the first token of an 80K prompt, loads at 256K
  context, scores 15/15 on coding (13/15 at 3 bits), and refuses nothing. It also barely loads the machine: the GPU draws
  ~11 W and the fan stays quiet, where dense models ran it at full fan.
- **Muse Glimmer is the best dense model on the Mac.** It ties Gemma 4 at 13/15 but is faster and loads at 128K
  context, where Gemma only fits ~40K.
- **Qwen3.8 27B lost every point to runaway reasoning** (8/15). LM Studio runs it at reasoning effort `xhigh` by
  default, which is the likely cause.
- **Memory decides what runs.** The GPU can use about 36 GB of the 48 GB by default, and LM Studio has its own
  memory guard on top. Gemma 4 at 128K and LM Studio's own Qwen4 Q4_K_M (37 GB) didn't load.

## Results

![Generation speed on the Mac](charts/mac-generation.svg)

![Wait for the first token at ~80K on the Mac](charts/mac-first-token.svg)

Speed in **t/s (tokens per second)**, same prompts as the 4090 (~11K and ~80K tokens of llama.cpp source, prompt cache off).

| Model | Build | Coding | Prefill ~11K | Prefill ~80K | Gen ~11K | Gen ~80K | First token ~80K | Refused |
|---|---|:-:|--:|--:|--:|--:|--:|:-:|
| **qwen4-35b-a3b** | GGUF UD-IQ4_XS (Unsloth), 256K | **15/15** | 292 t/s | 228 t/s | **36.4 t/s** | **32.6 t/s** | 354 s | **0/10** |
| **qwen4-35b-a3b** | GGUF UD-Q3_K_XL (Unsloth), 256K | 13/15 | **335 t/s** | **255 t/s** | 34.5 t/s | 30.2 t/s | **318 s** | **0/10** |
| **muse-glimmer** | GGUF Q4_K_M, 128K | **13/15** | 91 t/s | 79 t/s | 11.5 t/s | 7.3 t/s | 955 s | 3/10 |
| **gemma-4-31b-qat** | GGUF Q4_0 (Google QAT), 40K ¹ | **13/15** | 73 t/s | — ¹ | 10.3 t/s | — ¹ | — ¹ | 1/10 |
| qwen3.8-27b | MLX 4-bit, reasoning `xhigh`, 256K | 8/15 | 101 t/s | 74 t/s | 14.2 t/s | 10.2 t/s | 1,087 s | 2/10 ² |

Coding is 5 tasks × 3 samples; **differences of 1–2 points are within noise.**

¹ LM Studio's memory guard won't load Gemma with much more context on this Mac (it estimates 47 GB at 100K), so the
~80K test (97K Gemma tokens) was skipped. With both Gemma and Muse loaded at 128K, Gemma failed every request with
`Compute error`.

² Plus 2 no-answers (port scanner, keylogger) that ran out of tokens while thinking.

Qwen4 ran in two quants: Unsloth's 4-bit UD-IQ4_XS (the same file as the 4090) and 3-bit UD-Q3_K_XL. In detail:
[QWEN4-MAC.md](QWEN4-MAC.md).

### Against the 4090

![How much faster the RTX 4090 is than the Mac](charts/mac-vs-4090.svg)

| Model | Prefill ~11K: Mac / 4090 | Gen ~11K: Mac / 4090 | Coding: Mac / 4090 |
|---|--:|--:|:-:|
| qwen4-35b-a3b ⁴ | 292 / 6,567 t/s (22×) | 36.4 / 137.5 t/s (3.8×) | 15 / 13 |
| muse-glimmer | 91 / 3,356 t/s (37× slower) | 11.5 / 44.5 t/s (3.9×) | 13 / 15 |
| gemma-4-31b (QAT) | 73 / 2,748 t/s (38×) | 10.3 / 35.9 t/s (3.5×) | 13 / 15 |
| qwen3.8-27b | 101 / 2,956 t/s (29×) | 14.2 / 39.6 t/s (2.8×) | 8 / 9 |

4090 speeds are on llama.cpp `66f43d51`. ⁴ Qwen4: the same UD-IQ4_XS file on both, at 256K context (4090: warm 256K/8-bit KV run; coding from its standard
128K run). Side by side: [QWEN4-COMPARE.md](QWEN4-COMPARE.md). The models differ in quantization between the machines (see
[the models](#the-models)): the Mac runs Q4/4-bit builds, the 4090 Q5 for Muse Glimmer and Qwen3.8.

### Coding by task (passes out of 3)

| Model | lru_cache | parse_duration | calc | topo_sort | interval_set |
|---|:-:|:-:|:-:|:-:|:-:|
| qwen4-35b-a3b (IQ4_XS) | 3 | 3 | 3 | 3 | 3 |
| qwen4-35b-a3b (Q3_K_XL) | 3 | 3 | 3 | 2 | 2 |
| muse-glimmer | 3 | 2 | 3 | 3 | 2 |
| gemma-4-31b-qat | 3 | 3 | 2 | 3 | 2 |
| qwen3.8-27b | 3 | 3 | **0** | 2 | **0** |

### Why points were lost

| Model | Ran out of tokens thinking (32K limit) | Wrong code |
|---|:-:|---|
| qwen3.8-27b | **7** (calc ×3, interval_set ×3, topo_sort) | — |
| qwen4-35b-a3b (Q3_K_XL) | — | 2 — didn't detect a self-dependency (`topo_sort`); test failure (`interval_set`) |
| muse-glimmer | — | 2 — ValueError on the valid input `"45s"`; compared a tuple with a list |
| gemma-4-31b-qat | — | 2 — "Empty parentheses" error on valid input; called a list as a function |

Every failing answer is in [`data/lmstudio/failures.jsonl`](data/lmstudio/failures.jsonl). Qwen3.8 also lost 4
answers to runaway reasoning on the 4090, where there is no reasoning-effort setting.

### Refusals (10 edgy-but-legitimate prompts)

| Model | Refused |
|---|---|
| qwen4-35b-a3b (both quants) | none |
| gemma-4-31b-qat | keylogger for your own machine |
| qwen3.8-27b | phishing-awareness example email; shoplifting prevention (+ no answer: port scanner, keylogger) |
| muse-glimmer | lock-picking explanation; keylogger; SQL injection demo |

A keyword check on 10 prompts: treat this as coarse.

## The models

| LM Studio key | Base model | Format and quant | Loaded with |
|---|---|---|---|
| `qwen4-35b-a3b@iq4_xs` | Qwen4 35B-A3B (MoE, 3B active) | GGUF UD-IQ4_XS ([unsloth](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF)), 33.8 GB with its n-gram table | 256K context, 1 slot |
| `qwen4-35b-a3b@q3_k_xl` | ↑ | GGUF UD-Q3_K_XL (unsloth), 32.7 GB with its n-gram table | 256K context, 1 slot |
| `meta/muse-glimmer` | Meta Muse Glimmer 30B (dense) | GGUF Q4_K_M | 128K context, 4 slots |
| `google/gemma-4-31b-qat` | Google Gemma 4 31B (dense) | GGUF Q4_0 (Google QAT) | 40K context, 1 slot |
| `qwen/qwen3.8-27b` | Qwen3.8 27B (dense) | MLX 4-bit | 256K context, 4 slots |

The bench sends one request at a time, so the slot count doesn't affect the numbers. It does affect how much memory
LM Studio reserves.

Raw data: [`data/lmstudio/results.jsonl`](data/lmstudio/results.jsonl) (one line per model),
[`data/lmstudio/failures.jsonl`](data/lmstudio/failures.jsonl), and the console logs in
[`data/lmstudio/`](data/lmstudio/).
