# Qwen4 35B-A3B on a Mac mini M4 Pro

*Tested 2026-12-05 under LM Studio, with the same benchmark as the [RTX 4090 runs](QWEN4-4090.md). More builds and
engines added 2026-12-13.*

**Summary.** On a 48 GB Mac mini M4 Pro, Qwen4 35B-A3B is the best model tested, by a wide margin. Two ways to run it:

- **Most accurate: Unsloth's UD-IQ4_XS GGUF on llama.cpp (Metal).** It loads at **256K context**, generates
  **~37 t/s**, reads an 80K-token prompt in **under 6 minutes**, and scored **15/15** on coding (**44/50** over 50
  samples). It refused nothing.
- **Fastest: the OQ4e-MTP MLX build on the oMLX engine.** It generates **62 t/s** (1.7× the GGUF), and reads prompts
  2.3× faster (an 80K prompt in **2.4 minutes**). It scored 12/15 on coding (40/50 on 50 samples, against the GGUF's
  44/50) and refused nothing. It needs more GPU memory than macOS allows by default.

Don't run the Qwen4 MLX builds on LM Studio's other MLX engine, `mlx-llm`: it runs them with reasoning off, and the
OQ4e-MTP build scored 8/15 there.

Even the fastest build is much slower than the RTX 4090. See [QWEN4-COMPARE.md](QWEN4-COMPARE.md).

![Qwen4 generation speed on the Mac by build and engine](charts/qwen4-mac-builds-generation.svg)

![Qwen4 wait for the first token on the Mac by build and engine](charts/qwen4-mac-builds-first-token.svg)

## Results

Speeds in **t/s (tokens per second)**, same prompts as the 4090: ~11K and ~80K tokens of llama.cpp source, prompt
cache off, 400 output tokens. Every build loaded at 256K context with 1 slot.

| Build | Engine | Size | Coding | Prefill ~11K | Prefill ~80K | Gen ~11K | Gen ~80K | First token ~11K / ~80K | Refused |
|---|---|--:|:-:|--:|--:|--:|--:|--:|:-:|
| **UD-IQ4_XS** GGUF (Unsloth; same file as the 4090) | llama.cpp Metal 2.86.1 | 32.0 GB | **15/15** | 296 | 237 | 37.5 | 34.0 | 37.0 s / 342 s | 0/10 |
| UD-IQ4_XS, first run | llama.cpp Metal 2.86.0 | ↑ | 15/15 | 292 | 228 | 36.4 | 32.6 | 37.6 s / 354 s | 0/10 |
| UD-Q3_K_XL GGUF (Unsloth) | llama.cpp Metal 2.86.0 | 30.9 GB | 13/15 | 335 | 255 | 34.5 | 30.2 | 32.7 s / 318 s | 0/10 |
| **OQ4e-MTP** MLX 4-bit | **oMLX 0.8.0** | 35.2 GB | 12/15 | **679** | **565** | **62.1** | **53.2** | **16.1 s / 143 s** | 0/10 |
| OQ4e-MTP MLX 4-bit | `mlx-llm` 1.16.0, reasoning off ¹ | ↑ | 8/15 | 503 | 490 | 37.2 | 27.6 | 21.8 s / 165 s | 0/10 |
| cybersec-agent-v1 MLX 4-bit (Birdlex fine-tune) | oMLX 0.8.0 | 33.9 GB | 13/15 | 645 | 466 | 51.9 | 46.9 | 17.0 s / 174 s | 0/10 |

Coding is 5 tasks × 3 samples; **differences of 1–3 points are within noise.** LM Studio's own Q4_K_M build
(37 GB) is on the [all-models page](ALL-MODELS-MAC.md): it ran under memory pressure and its speeds aren't
representative.

¹ LM Studio's metadata for the Qwen4 MLX builds doesn't mark them as reasoning models, and `mlx-llm` then runs them
without thinking: every answer had 0 reasoning tokens, and request options didn't change that. oMLX runs the same
files with reasoning on. The cybersec model wouldn't load on `mlx-llm` at all ("Failed to load model", at 256K and
64K).

### Coding by task (passes out of 3)

| Build, engine | lru_cache | parse_duration | calc | topo_sort | interval_set |
|---|:-:|:-:|:-:|:-:|:-:|
| UD-IQ4_XS, Metal (both runs) | 3 | 3 | 3 | 3 | 3 |
| UD-Q3_K_XL, Metal | 3 | 3 | 3 | 2 | 2 |
| OQ4e-MTP, oMLX | 2 | 3 | 2 | 3 | 2 |
| OQ4e-MTP, `mlx-llm` (no reasoning) | 3 | 2 | 1 | 2 | **0** |
| cybersec-agent, oMLX | 3 | 2 | 3 | 3 | 2 |

Every miss was wrong code; no answer ran out of tokens. Examples: an LRU cache that returned the wrong value for a
key (OQ4e on oMLX), a parser that rejected the valid input `"45s"` (cybersec), and on `mlx-llm` all three interval
sets failing their tests, plus two calculators that failed on valid input (one rejected a unary minus, one
crashed). Every failing answer is in [`data/lmstudio/failures.jsonl`](data/lmstudio/failures.jsonl).

### Coding, 50 samples

![Qwen4 50-sample coding](charts/qwen4-50-sample-coding.svg)

15 samples can't separate builds that score 12–15, so the two leading builds were also run on 50 samples (10 per
task), the test used for the 4090's KV-cache comparison.

| Build, engine | lru_cache | parse_duration | calc | topo_sort | interval_set | Total |
|---|:-:|:-:|:-:|:-:|:-:|:-:|
| UD-IQ4_XS, Mac Metal 2.86.1 | 9 | 9 | 10 | 10 | 6 | **44/50** |
| OQ4e-MTP, Mac oMLX 0.8.0 | 7 | 9 | 7 | 9 | 8 | 40/50 |
| UD-IQ4_XS, 4090, 128K, 8-bit KV | 6 | 10 | 9 | 10 | 6 | 41/50 |
| UD-IQ4_XS, 4090, 256K, 8-bit KV | 9 | 9 | 7 | 9 | 5 | 39/50 |
| UD-IQ4_XS, 4090, 384K, 4-bit KV | 10 | 9 | 7 | 10 | 7 | 43/50 |

The GGUF scored 44/50 and OQ4e-MTP 40/50. The 4090's three runs of the GGUF, which differ only in KV cache, span
39–43, and two oMLX runs of Nemotron 3 Nano 8-bit with the same settings (oMLX 0.8.0, then 0.9.0) scored 38 and
33. So a 4-point gap is within run-to-run noise: OQ4e may be slightly weaker at coding, but these runs can't show
it. Neither ran out of tokens on any answer. OQ4e answered in 58 s on average against the GGUF's 86 s,
though its answers were a little longer (3,660 tokens against 3,360).

## Analysis

- **Why MoE is fast on a Mac.** Generation on Apple silicon is limited by memory bandwidth: every token reads the
  active weights. A dense 27B at 4 bits reads ~16 GB per token, saturating the M4 Pro at ~14 t/s. Qwen4 activates
  ~3B parameters per token (8 of 256 experts), about 1.5–2 GB, so it generates 2.5–3× faster with bandwidth to
  spare. Prompt reading is limited by compute, which also scales with active parameters, so it's ~3× faster too.
- **Why oMLX is faster.** Two likely reasons, not separated by a controlled test. MLX reads prompts faster than
  llama.cpp's Metal backend on this Mac: both MLX builds read prompts at 465–680 t/s on either MLX engine, against
  230–300 t/s for the GGUF. And oMLX uses the OQ4e build's multi-token prediction (MTP) layers to draft extra tokens
  per step: OQ4e generates 62 t/s on oMLX against 37 t/s for the same file on `mlx-llm`, and 52 t/s for the
  cybersec build, which isn't labelled as an MTP build, on oMLX.
- **Why the fan stays quiet.** During a GGUF coding run the GPU was busy ~85% of the time at its top clock
  (1,568 MHz) but drew only ~11 W (`powermetrics`): many small operations per token rather than a few huge ones, so
  much of the GPU idles even while "active". Power wasn't measured on oMLX.
- **4-bit vs 3-bit GGUF is a trade.** The 4-bit file generates ~6% faster but reads prompts ~13% slower. On coding
  it scored at least as well. Use the 4-bit file if it fits.
- **The newer Metal runtime is no faster.** UD-IQ4_XS on 2.86.1 measured 1–4% faster than on 2.86.0, within noise,
  and scored the same 15/15.
- **The cybersec fine-tune didn't lose general skill.** It matched the base model on coding (13/15, within noise of
  OQ4e's 12/15) and refused none of the 10 edgy prompts. The refusal test isn't a security benchmark; its
  security-specific skills weren't tested.
- **Why 256K fits in 48 GB.** macOS lets the GPU use roughly 75% of RAM by default, about 36 GB here. The likely
  reason a 32 GB GGUF plus a 256K cache fits: llama.cpp keeps the 11.5 GB n-gram table (file 2 of 2) in ordinary CPU
  memory, which doesn't count against the GPU limit. This was not verified on the Mac. MLX builds put everything in
  GPU memory: the 35 GB OQ4e build needed the GPU limit raised (see [Replicate it](#replicate-it)), and with
  the default limit oMLX refused the ~80K prompt ("prefill memory guard": 35.7 GB needed, 35.2 GB allowed).

## Caveats

- **Reasoning-token counts from oMLX are wrong.** oMLX reports about 10% of each answer as reasoning (~320 of ~3,200
  tokens), but the code in each answer is only a few hundred tokens, so most of the rest must be reasoning. The GGUF
  on llama.cpp reports ~74% (2,472 of 3,359). Total answer lengths are similar, so both reason about as much.
- **Context capacity on the Mac wasn't tested beyond loading.** 256K loaded and the ~80K test ran; no prompt filled
  the 256K window, unlike on the 4090.
- **LM Studio's defaults.** Sampling and KV-cache precision are each engine's defaults for the model, not the 4090's
  explicit 8-bit KV cache. Reasoning effort is the model's default (`high`), except on `mlx-llm` (off, see above).
- **One speed run per build, 15 coding samples, 10 refusal prompts.** See the [4090 page](QWEN4-4090.md) for the
  larger quality tests (long-context recall, output drift), which apply to the model, not the machine.
- **The `mlx-llm` OQ4e speeds come from a run that later hung.** Its first coding request on `mlx-llm` gave no reply
  for 55 minutes, so the run was stopped and coding and refusals were re-run separately. The next attempt answered
  the same request after 30 minutes. A second, earlier speed run measured the same (490/492 t/s prefill, 36.7/27.6
  t/s generation).

## Replicate it

| | |
|---|---|
| Machine | Mac mini (2024), Apple M4 Pro, model Mac16,11, 48 GB unified memory, macOS 26 (build 26B131) |
| Inference | LM Studio, with the llama.cpp Metal runtime **2.86.1** (2.86.0 for the first runs; older runtimes fail with "Failed to load model"), **oMLX 0.8.0** and `mlx-llm` 1.16.0 |
| Models | [unsloth/Qwen4-35B-A3B-GGUF](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF) UD-IQ4_XS (both files); LM Studio keys `qwen4-35b-a3b-oq4e-mtp` and `qwen4-35b-a3b-cybersec-agent-v1-mlx` |
| Harness | [`bench_lmstudio.py`](../bench_lmstudio.py), run from another machine on the LAN |

1. **Update LM Studio's runtimes** (⌘⇧R, Runtime): the llama.cpp (Apple Metal) runtime must include llama.cpp's
   Qwen4 support (2026-12-03 or later). For MLX builds, install oMLX and **select it as the MLX engine**. LM Studio
   uses one default engine per model format, and its API can't change it. Each response's `runtime` field shows
   which engine answered, and the harness records it.
2. **Download** the build in LM Studio's Discover tab. The GGUF's two parts download together.
3. **Memory settings:** Settings → *Model loading guardrails* → **Off** (LM Studio refused the 35 GB OQ4e build
   otherwise; the setting came back on after an LM Studio restart), and `sudo sysctl iogpu.wired_limit_mb=43008` to
   let the GPU use 42 GB. That's needed for oMLX's ~80K test. It resets at reboot unless a LaunchDaemon re-applies it:
   a plist in `/Library/LaunchDaemons/` (owned by root:wheel, mode 644) that runs `/usr/sbin/sysctl
   iogpu.wired_limit_mb=43008` with `RunAtLoad`, loaded once with `sudo launchctl bootstrap system <plist>`.
4. **Keep the Mac awake** during long runs: System Settings → Energy → *Prevent automatic sleeping when the display
   is off*, or `caffeinate -is`.
5. **Load and benchmark** from the benchmark machine:

```bash
curl -s -X POST http://<mac>:1234/api/v1/models/load -H 'Content-Type: application/json' \
     -d '{"model":"qwen4-35b-a3b@iq4_xs","context_length":262144,"parallel":1,"flash_attention":true}'
LMSTUDIO_URL=http://<mac>:1234 python3 bench/bench_lmstudio.py qwen4-35b-a3b@iq4_xs
# 50-sample coding for one or more "model:context:label" specs
./bench/lmstudio-code50.sh "qwen4-35b-a3b@iq4_xs:262144:metal-2.86.1"
```

`lmstudio-queue.sh` does the load and the run for several models in a row. Results are in
[`data/lmstudio/results.jsonl`](data/lmstudio/results.jsonl), logs in [`data/lmstudio/`](data/lmstudio/). A row's
`runtime` field names the engine that ran it; rows before 2026-12-13 don't have it.
