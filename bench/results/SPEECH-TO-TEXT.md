# Speech-to-text on the RTX 4090

Four open speech recognition models, tested on the same clips on the 24 GB RTX 4090 on 2026-12-17. The question was
which one to serve behind llama-swap and keygate on the OpenAI `/v1/audio/transcriptions` API.

**Recommendation: FluidVoice's [fluid-speech-pro](https://huggingface.co/FluidVoice-Labs/fluid-speech-pro).** It
is within half a point of the most accurate model (Qwen3-ASR), transcribes a 5-second clip in 42 ms (about 10×
faster), uses about 2.7 GB of VRAM, and returns nothing on silence instead of inventing text.

## How it's served

[`stt/server.py`](../../stt/server.py) wraps fluid-speech-pro in the OpenAI `/v1/audio/transcriptions` API behind
llama-swap and keygate (model name `fluid-speech-pro`). It runs on the **CPU**, because on the GPU it would have to
share VRAM with the LLM and llama-swap would keep unloading one or the other. Measured through keygate, warm:

| | CPU, 6 threads (served) | CPU, 12 threads | GPU, bf16 |
|---|---:|---:|---:|
| 5 s clip, over HTTP | **0.50 s** | 0.55 s | 0.09 s |
| 20-minute call | **91 s** | 98 s | 2.6 s |
| VRAM | 0 | 0 | 3.1 GB idle, 3.7 GB peak |

A cold start takes ~20 s (mostly importing NeMo), so the llama-swap entry has `ttl: 0` and a persistent group: once
started it stays loaded, and LLM swaps never stop it. The server strips the "⁇" the model writes for characters it
can't spell, and cuts audio over 6 minutes into ~5-minute pieces at quiet points, with local attention above 60 s.

## The models

| Model | What it is | Size | Licence | Languages |
|---|---|---|---|---|
| [FluidVoice-Labs/fluid-speech-pro](https://huggingface.co/FluidVoice-Labs/fluid-speech-pro) | Fine-tune of NVIDIA Parakeet TDT 0.6B v3 (FastConformer-TDT), NeMo | 0.63B | CC BY 4.0 | 25 European |
| [Qwen/Qwen3-ASR-1.7B-hf](https://huggingface.co/Qwen/Qwen3-ASR-1.7B-hf) | Audio encoder + Qwen3 LLM decoder, transformers | 1.7B | Apache 2.0 | 30, plus 22 Chinese dialects |
| [nvidia/nemotron-3.5-asr-streaming-0.6b](https://huggingface.co/nvidia/nemotron-3.5-asr-streaming-0.6b) | Cache-aware streaming FastConformer, NeMo | 0.6B | OpenMDW-1.1 | 32 |
| [openai/whisper-large-v3-turbo](https://huggingface.co/openai/whisper-large-v3-turbo) | The usual baseline, transformers | 0.8B | MIT | 99 |

## Accuracy

Word error rate (WER), lower is better. Corpus-level per set (total errors ÷ total reference words), Whisper
English normalizer for English and the basic normalizer for other languages, one clip at a time.

| Set (clips) | fluid-speech-pro | Qwen3-ASR | Nemotron streaming, 320 ms chunks | Nemotron streaming, 1,120 ms chunks | Whisper turbo |
|---|---:|---:|---:|---:|---:|
| LibriSpeech clean (200) | 1.79 | 1.76 | 3.47 | 3.07 | 1.81 |
| LibriSpeech other (200) | 4.02 | 3.59 | 9.26 | 7.79 | 4.87 |
| AMI meetings (200) | 11.10 | 11.23 | 17.93 | 15.36 | 16.41 |
| Earnings-22 calls (200) | 9.65 | 9.25 | 13.22 | 12.88 | 11.09 |
| VoxPopuli (200) | 6.94 | 6.15 | 8.80 | 8.25 | 12.11 |
| URGENT 2024, noisy (200) | 9.50 | 8.96 | 19.08 | 17.41 | 13.09 |
| **English, average of 6** | **7.17** | **6.82** | 11.96 | 10.79 | 9.90 |
| FLEURS German (100) | 3.64 | 3.17 | 9.09 | 8.85 | 3.88 |
| FLEURS French (100) | 5.35 | 4.99 | 12.29 | 11.31 | 6.32 |
| FLEURS Spanish (100) | 3.48 | 2.97 | 6.49 | 6.25 | 3.24 |
| **FLEURS, average of 3** | **4.16** | **3.71** | 9.29 | 8.80 | 4.48 |
| Long-form: one 19.9-minute Earnings-22 call | **20.91** | 23.64 | 26.80 | 25.83 | 22.88 |

With 100–200 clips per set, differences under about 0.5 points are noise. The long-form call has heavily accented
speech and a word-for-word reference with every disfluency, so every model scores badly on it; compare the models,
not the absolute number.

## Speed and memory

| | fluid-speech-pro (fp32) | Qwen3-ASR (bf16) | Nemotron, 320 ms (fp32) | Whisper turbo (fp16) |
|---|---:|---:|---:|---:|
| 5 s clip, one at a time (median of 10, warm) | **42 ms** | 396 ms | 500 ms ¹ | 75 ms |
| Speed, one clip at a time (× real time) | **179×** | 12× | 10× | 75× |
| Speed, batched (× real time, batch size) | **1,465× (16)** | 233× (64) | 288× (64 streams) | 258× (64) |
| Long-form call (× real time) | **506×** | 15× | 10× | 205× |
| VRAM allocated: one clip / batched / long-form | 2.7 / 5.4 / 10.1 GB | 4.1 / 16.0 / 12.7 GB | 2.6 / 3.8 / 3.3 GB | 1.6 / 4.5 / 4.8 GB |
| Cold load (page cache dropped) + imports | 19.3 s + 3.5 s | 4.5 s + 1.0 s | 37.8 s + 3.5 s | 2.9 s + 1.0 s |

¹ Pushing a whole 5 s clip through the stream as fast as possible. In live use each 320 ms chunk takes 31 ms to
compute, so text should land about 350 ms after speech ends (worked out, not measured end to end). With 1,120 ms
chunks the 5 s clip takes 161 ms.

fluid-speech-pro with bf16 autocast had the same WER (7.17 English), ran faster batched (1,718×) and used much less
memory on long audio (6.3 GB), but was a little slower one clip at a time (48 ms).

Qwen3-ASR ran in plain transformers (eager `generate`, SDPA attention). vLLM, its production runtime, should be
much faster; it wasn't measured.

## What else to know

- **Silence and quiet noise** (5 s and 30 s of digital silence and of -50 dBFS noise, [`silence.jsonl`](data/asr/silence.jsonl)):
  - Qwen3-ASR invents whole sentences ("So, I'm going to be talking about the different types of data that…"; in
    German, "…dass wir die Menschen in der Ukraine unterstützen."). It also transcribes background crosstalk on AMI.
    It needs a voice-activity detector in front of it.
  - Whisper returns " you", "Thank you.", "Vielen Dank." or "Amen.".
  - fluid-speech-pro and Nemotron return nothing.
- **Whisper dropped whole utterances on VoxPopuli.** 10 of 200 clips came back as just "Thank you.", which is why
  its VoxPopuli WER is about 12. It also often skips punctuation and capitals (73 of 173 longer LibriSpeech-clean
  answers). Qwen3-ASR and fluid-speech-pro punctuate almost always.
- **fluid-speech-pro writes "⁇"** for characters its tokenizer lacks, such as German „quotes" (16 answers), and
  dropped "$" ("30 billion" for "$30 billion"). A server should strip the "⁇".
- **Nemotron streaming cuts off the last word** when the audio stops right after speech. With 1 s of silence added
  at the end, closer to real dictation, its English average improves from 11.96 to 11.03. It returned nothing for 30
  of 200 short AMI clips, and about a third of its answers lack final punctuation. On this old CPU it is limited by
  kernel launch overhead (GPU about 26% busy). Its one advantage is that it shows text while you are still talking.

## How the test was run

- **English sets** come from the Open ASR Leaderboard data (`hf-audio/open-asr-leaderboard`, revision `de79e57`):
  LibriSpeech test-clean and test-other, AMI, Earnings-22, VoxPopuli, URGENT 2024. AMI and VoxPopuli are the
  original configs, not the cleaned ones the current leaderboard uses. TED-LIUM was planned but the leaderboard
  removed it on 2026-05-27 after LIUM withdrew it over copyright, so URGENT 2024 (noisy speech) replaced it.
- **Other languages:** FLEURS test split, German, French, Spanish, scored against the dataset's normalized
  `transcription` column.
- **Clip selection:** clips over 30 s and references that are empty after normalization were dropped, the rest
  sorted by id, then `random.Random(20261217).sample` picked 200 (English) or 100 (FLEURS) per set. The same clips
  went to every model; ids and references are in [`subsets.jsonl`](data/asr/subsets.jsonl).
- **Long-form:** the full TDK Earnings-22 call (19.9 min). fluid-speech-pro used Parakeet's local-attention recipe,
  Whisper the chunked pipeline (30 s chunks, batch 16), Qwen3-ASR a single pass, Nemotron streamed the whole call.
- **Decoding:** greedy everywhere (fluid-speech-pro's card default; the leaderboard uses beam 4). A language hint
  was given to Whisper, Qwen3-ASR and Nemotron; fluid-speech-pro detects the language itself.
- **Nemotron** ran as a simulated stream with NeMo 3.0.0's cache-aware loop, as in NVIDIA's streaming script, at
  its default 320 ms chunk (`att_context_size` [56,3]), plus a 1,120 ms variant.
- **Each model ran in its own process**, with the GPU otherwise idle. No `torch.compile`, no flash-attention.
  Batch sizes came from a sweep ([`logs/sweep.log`](data/asr/logs/sweep.log)).
- **Software:** Python 3.12; transformers venv on torch 2.16, NeMo venv on torch 2.14.1 (NeMo needs `torch.jit.script`,
  which 2.16 removed). Exact versions: [`logs/env-tf.txt`](data/asr/logs/env-tf.txt),
  [`logs/env-nemo.txt`](data/asr/logs/env-nemo.txt). NVIDIA driver 620.70.10.

## Data and replication

- [`data/asr/results.jsonl`](data/asr/results.jsonl): one row per model and set, every metric.
- [`data/asr/hyps/`](data/asr/hyps/): every transcript, per clip, so WER can be re-scored.
- [`data/asr/summary.md`](data/asr/summary.md): the tables, including the batched-pass WER (within about 0.3
  points of the one-at-a-time pass).
- [`data/asr/logs/`](data/asr/logs/): run logs, the batch-size sweep, the silence probe.

```bash
bash bench/asr/setup.sh                 # venvs, models and data under /models/asr-bench (pinned revisions)
bash bench/asr/run_all.sh               # every model in its own process, then scores
bash bench/asr/run_all.sh fluid qwen    # or only some
```

`run.py --sanity` transcribes three clips per set for a quick check. NeMo models must not call
`torch.cuda.empty_cache()` between phases: it breaks NeMo's CUDA-graph decoder ("illegal memory access",
[`logs/fluid-crash-empty_cache.log`](data/asr/logs/fluid-crash-empty_cache.log)).
