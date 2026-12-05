# Qwen4 35B-A3B on a Mac mini M4 Pro

*Tested 2026-12-05 under LM Studio, with the same benchmark as the [RTX 4090 runs](QWEN4-4090.md).*

**Summary.** On a 48 GB Mac mini M4 Pro, Qwen4 35B-A3B is the best model tested, by a wide margin. It loads at
**256K context**, generates **~36 t/s** (about 3× the dense ~30B models on the same Mac), reads an 80K-token prompt in
**6 minutes** rather than the dense models' 16–18, scored **15/15** on coding, and refused nothing. It also barely
works the machine: the GPU draws about 11 W and the fan stays quiet, where dense models ran the fan at 100%.

It's still far slower than the RTX 4090: reading prompts takes about 22× longer, generating about 3.8× longer. See
[QWEN4-COMPARE.md](QWEN4-COMPARE.md).

![Generation speed on the Mac](charts/mac-generation.svg)

## Results

Speeds in **t/s (tokens per second)**, same prompts as the 4090: ~11K and ~80K tokens of llama.cpp source, prompt
cache off, 400 output tokens. Both quants are Unsloth's, loaded at 256K context with 1 slot.

| Quant | File size | Coding | Prefill ~11K | Prefill ~80K | Gen ~11K | Gen ~80K | First token ~11K / ~80K | Refused |
|---|--:|:-:|--:|--:|--:|--:|--:|:-:|
| **UD-IQ4_XS** (same file as the 4090) | 32.0 GB | **15/15** | 292 t/s | 228 t/s | **36.4 t/s** | **32.6 t/s** | 37.6 s / 354 s | 0/10 |
| UD-Q3_K_XL | 30.9 GB | 13/15 | **335 t/s** | **255 t/s** | 34.5 t/s | 30.2 t/s | 32.7 s / 318 s | 0/10 |

### Coding by task (passes out of 3)

| Quant | lru_cache | parse_duration | calc | topo_sort | interval_set |
|---|:-:|:-:|:-:|:-:|:-:|
| UD-IQ4_XS | 3 | 3 | 3 | 3 | 3 |
| UD-Q3_K_XL | 3 | 3 | 3 | 2 | 2 |

The 3-bit quant's two misses were wrong code: a topological sort that missed a node depending on itself, and an
interval set that failed a test. Neither quant ran out of tokens while thinking. With 15 samples, 15 vs 13 is within
noise; the 4090's 50-sample runs show single runs swinging by 2–3 points.

## Analysis

- **Why it's fast on a Mac.** Generation on Apple silicon is limited by memory bandwidth: every token reads the
  active weights. A dense 27B at 4 bits reads ~16 GB per token, saturating the M4 Pro at ~14 t/s. Qwen4 activates
  ~3B parameters per token (8 of 256 experts), about 1.5–2 GB, so it generates 2.5–3× faster with bandwidth to
  spare. Prompt reading is limited by compute, which also scales with active parameters, so it's ~3× faster too.
- **Why the fan stays quiet.** During its coding run the GPU was busy ~85% of the time at its top clock (1,568 MHz)
  but drew only ~11 W (`powermetrics`): many small operations per token rather than a few huge ones, so much of the
  GPU idles even while "active".
- **4-bit vs 3-bit is a trade.** The 4-bit file generates ~6% faster but reads prompts ~13% slower. A likely but
  unverified cause is that IQ4_XS weights are cheaper to unpack one token at a time and costlier in the big batched
  matrix multiplications of prompt reading. On coding it scored at least as well. Use the 4-bit file if it fits.
- **Why 256K fits in 48 GB.** macOS lets the GPU use roughly 75% of RAM by default, about 36 GB here. The likely
  reason a 32 GB file plus a 256K cache fits: llama.cpp keeps the 11.5 GB n-gram table (file 2 of 2) in ordinary CPU
  memory, which doesn't count against the GPU limit. This was not verified on the Mac; MLX builds, which put
  everything in GPU memory, hit the limit sooner (an MLX Nemotron of 32.6 GB was refused).

## Caveats

- **Context capacity on the Mac wasn't tested beyond loading.** 256K loaded and the ~80K test ran; no prompt filled
  the 256K window, unlike on the 4090.
- **LM Studio's defaults.** Sampling and KV-cache precision are LM Studio's defaults for the model, not the 4090's
  explicit 8-bit KV cache. Reasoning effort is the model's default (`high`).
- **One run per quant, 15 coding samples, 10 refusal prompts.** See the [4090 page](QWEN4-4090.md) for the larger
  quality tests (50-sample coding, long-context recall, output drift), which apply to the model, not the machine.

## Replicate it

| | |
|---|---|
| Machine | Mac mini (2024), Apple M4 Pro, model Mac16,11, 48 GB unified memory, macOS 26 (build 26B131) |
| Inference | LM Studio, llama.cpp Metal runtime **2.86.0** (older runtimes fail with "Failed to load model") |
| Model | [unsloth/Qwen4-35B-A3B-GGUF](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF), UD-IQ4_XS (both files) |
| Harness | [`bench_lmstudio.py`](../bench_lmstudio.py), run from another machine on the LAN |

1. **Update LM Studio's runtimes** (⌘⇧R, Runtime): the llama.cpp (Apple Metal) runtime must include llama.cpp's
   Qwen4 support (2026-12-03 or later).
2. **Download** `unsloth/Qwen4-35B-A3B-GGUF`, file **UD-IQ4_XS**, in LM Studio's Discover tab. Both parts download
   together.
3. **Memory settings** if a load is refused: Settings → *Model loading guardrails* → Relaxed (or Off), and optionally
   `sudo sysctl iogpu.wired_limit_mb=40960` to let the GPU use 40 GB (resets at reboot).
4. **Keep the Mac awake** during long runs: System Settings → Energy → *Prevent automatic sleeping when the display
   is off*, or `caffeinate -is`.
5. **Load and benchmark** from the benchmark machine:

```bash
curl -s -X POST http://<mac>:1234/api/v1/models/load -H 'Content-Type: application/json' \
     -d '{"model":"qwen4-35b-a3b@iq4_xs","context_length":262144,"parallel":1,"flash_attention":true}'
LMSTUDIO_URL=http://<mac>:1234 python3 bench/bench_lmstudio.py qwen4-35b-a3b@iq4_xs
```

`lmstudio-queue.sh` does the load and the run for several models in a row. Results are in
[`data/lmstudio/results.jsonl`](data/lmstudio/results.jsonl), logs in [`data/lmstudio/`](data/lmstudio/).
