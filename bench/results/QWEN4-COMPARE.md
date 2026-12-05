# Qwen4 35B-A3B: RTX 4090 vs Mac mini M4 Pro

The same model file, Unsloth's **UD-IQ4_XS**, at the same **256K context**, through the same benchmark, on two
machines: a 24 GB RTX 4090 running llama.cpp, and a 48 GB Mac mini M4 Pro running LM Studio. Details per machine:
[QWEN4-4090.md](QWEN4-4090.md) and [QWEN4-MAC.md](QWEN4-MAC.md).

**In short:** the answers are equally good; the 4090 is **~22× faster at reading prompts** and **~3.8× faster at
writing answers**. An 80K-token prompt waits 11 seconds for its first token on the 4090 and 6 minutes on the Mac.

![Qwen4 generation speed, RTX 4090 vs Mac](charts/qwen4-compare-generation.svg)

![Qwen4 wait for the first token, RTX 4090 vs Mac](charts/qwen4-compare-first-token.svg)

## Side by side

Speeds in **t/s (tokens per second)**; s = seconds.

| | RTX 4090 | Mac mini M4 Pro | 4090 advantage |
|---|--:|--:|--:|
| Prefill, ~11K-token prompt | 6,567 t/s | 292 t/s | 22× |
| Prefill, ~80K-token prompt | 7,073 t/s | 228 t/s | 31× |
| Generation, ~11K | 137.5 t/s | 36.4 t/s | 3.8× |
| Generation, ~80K | 106.7 t/s | 32.6 t/s | 3.3× |
| First token, ~11K | 1.7 s | 37.6 s | 22× |
| First token, ~80K | 11.4 s | 354 s (5.9 min) | 31× |
| Coding (15 samples) | 13/15 (128K run); 10–11/15 (256K run) | 15/15 | same within noise |
| Refused (10 prompts) | 0/10 | 0/10 | — |
| Largest context tested | 256K (8-bit KV), 384K (4-bit KV) | 256K (loads; not filled) | — |
| Memory used | 23.7 GB VRAM + ~12 GB system RAM at 256K | not measured | — |
| Power while generating | not measured (450 W limit) | ~11 W GPU | — |

4090 numbers are its warm 256K run with an 8-bit KV cache (llama.cpp `66f43d51`); Mac numbers are LM Studio's
llama.cpp Metal runtime 2.86.0 with its default settings. The two use different KV-cache precision (8-bit on the 4090,
LM Studio's default on the Mac).

## What it means

- **Quality is the model's, not the machine's.** Coding and refusals match within noise. On the 4090, single
  15-sample runs of identical settings scored 13 and 11; on 50 samples three configurations scored 39–43/50.
- **Prompt reading is where the gap is.** It's compute-bound, and the 4090 has far more compute; the gap also grows
  with prompt length (22× at 11K, 31× at 80K). For long-context work, such as a coding agent that resends a large
  context every turn, that's the difference between seconds and minutes per turn. Prompt caching narrows it in
  practice: only the new part of each turn needs reading.
- **Answer writing is closer** (3.3–3.8×), because it's limited by memory bandwidth, where the gap between the two
  machines is smaller (about 1 TB/s against ~270 GB/s).
- **The Mac is the efficient, quiet option.** ~11 W of GPU power and a silent fan while running Qwen4. For chat and
  short prompts, ~36 t/s is comfortably faster than reading speed.

## Caveats

- One run per machine for speed; small samples for coding and refusals.
- The 4090 keeps the 11.5 GB n-gram table in system RAM explicitly (`-ot per_layer_token_embd=CPU`). On the Mac,
  where all memory is shared, LM Studio's placement wasn't checked.
- Power was only sampled on the Mac, during a coding run of the 3-bit quant.
