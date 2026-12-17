# Qwen4 35B-A3B: RTX 4090 vs Mac mini M4 Pro

The same model file, Unsloth's **UD-IQ4_XS**, at the same **256K context**, through the same benchmark, on two
machines: a 24 GB RTX 4090 running llama.cpp, and a 48 GB Mac mini M4 Pro running LM Studio. Details per machine:
[QWEN4-4090.md](QWEN4-4090.md) and [QWEN4-MAC.md](QWEN4-MAC.md).

**In short:** the answers are equally good; the 4090 is **~22× faster at reading prompts** and **~3.7× faster at
writing answers**. An 80K-token prompt waits 11 seconds for its first token on the 4090 and nearly 6 minutes on the
Mac. A faster MLX build of the same model on the Mac's oMLX engine narrows the gap to ~10× and ~2.2×
([below](#the-mac-with-its-fastest-build)), possibly at a small cost in coding (40/50 against 44/50, within run-to-run
noise).

![Qwen4 generation speed, RTX 4090 vs Mac](charts/qwen4-compare-generation.svg)

![Qwen4 wait for the first token, RTX 4090 vs Mac](charts/qwen4-compare-first-token.svg)

## Side by side

Speeds in **t/s (tokens per second)**; s = seconds.

| | RTX 4090 | Mac mini M4 Pro | 4090 advantage |
|---|--:|--:|--:|
| Prefill, ~11K-token prompt | 6,567 t/s | 296 t/s | 22× |
| Prefill, ~80K-token prompt | 7,073 t/s | 237 t/s | 30× |
| Generation, ~11K | 137.5 t/s | 37.5 t/s | 3.7× |
| Generation, ~80K | 106.7 t/s | 34.0 t/s | 3.1× |
| First token, ~11K | 1.7 s | 37.0 s | 22× |
| First token, ~80K | 11.4 s | 342 s (5.7 min) | 30× |
| Coding (15 samples) | 13/15 (128K run); 10–11/15 (256K run) | 15/15 (both runs) | same within noise |
| Coding (50 samples) | 39–43/50 (three KV-cache configs) | 44/50 | same within noise |
| Refused (10 prompts) | 0/10 | 0/10 | — |
| Largest context tested | 256K (8-bit KV), 384K (4-bit KV) | 256K (loads; not filled) | — |
| Memory used | 23.7 GB VRAM + ~12 GB system RAM at 256K | not measured | — |
| Power while generating | not measured (450 W limit) | ~11 W GPU | — |

4090 numbers are its warm 256K run with an 8-bit KV cache (llama.cpp `66f43d51`); Mac numbers are LM Studio's
llama.cpp Metal runtime 2.86.1 with its default settings (the first run, on 2.86.0, was 1–4% slower). The two use
different KV-cache precision (8-bit on the 4090, LM Studio's default on the Mac).

## What it means

- **Quality is the model's, not the machine's.** Coding and refusals match within noise. On the 4090, single
  15-sample runs of identical settings scored 13 and 11; on 50 samples three configurations scored 39–43/50.
- **Prompt reading is where the gap is.** It's compute-bound, and the 4090 has far more compute; the gap also grows
  with prompt length (22× at 11K, 30× at 80K). For long-context work, such as a coding agent that resends a large
  context every turn, that's the difference between seconds and minutes per turn. Prompt caching narrows it in
  practice: only the new part of each turn needs reading.
- **Answer writing is closer** (3.1–3.7×), because it's limited by memory bandwidth, where the gap between the two
  machines is smaller (about 1 TB/s against ~270 GB/s).
- **The Mac is the efficient, quiet option.** ~11 W of GPU power and a silent fan while running Qwen4. For chat and
  short prompts, ~37 t/s is comfortably faster than reading speed.

## The Mac with its fastest build

The comparison above uses the same file on both machines. On the Mac, the **OQ4e-MTP** MLX build on LM Studio's
**oMLX 0.8.0** engine is faster: MLX reads prompts faster than llama.cpp's Metal backend, and oMLX uses the build's
multi-token prediction layers. Against the 4090's same run:

| | RTX 4090 (UD-IQ4_XS) | Mac (OQ4e-MTP, oMLX) | 4090 advantage |
|---|--:|--:|--:|
| Prefill, ~11K / ~80K | 6,567 / 7,073 t/s | 679 / 565 t/s | 10× / 12.5× |
| Generation, ~11K / ~80K | 137.5 / 106.7 t/s | 62.1 / 53.2 t/s | 2.2× / 2.0× |
| First token, ~11K / ~80K | 1.7 s / 11.4 s | 16.1 s / 143 s (2.4 min) | 9.5× / 13× |
| Coding, 15 samples | 13/15; 10–11/15 | 12/15 | same within noise |
| Coding, 50 samples | 39–43/50 | 40/50 | same within noise |

It's a different quantization (MLX 4-bit, 35.2 GB) and needs the Mac's GPU memory limit raised; details in
[QWEN4-MAC.md](QWEN4-MAC.md).

## Caveats

- One run per machine for speed; small samples for coding and refusals.
- The 4090 keeps the 11.5 GB n-gram table in system RAM explicitly (`-ot per_layer_token_embd=CPU`). On the Mac,
  where all memory is shared, LM Studio's placement wasn't checked.
- Power was only sampled on the Mac, during a coding run of the 3-bit quant.
