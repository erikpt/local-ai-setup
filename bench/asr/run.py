"""Run one speech-to-text model over the benchmark subsets; write hypotheses and timings (scored by score.py).

    # transformers models (venv-tf)                         # NeMo models (venv-nemo)
    venv-tf/bin/python -I bench/asr/run.py --model whisper  venv-nemo/bin/python -I bench/asr/run.py --model fluid
    venv-tf/bin/python -I bench/asr/run.py --model qwen     venv-nemo/bin/python -I bench/asr/run.py --model nemotron

    --sets ls_clean,ami   only these sets (default: all + long-form)     --batch N   batch size for the batched pass
    --sanity 3            transcribe the first 3 clips of each set, print next to the reference, write nothing
    --sweep               RTFx at batch 1/8/16/32/64 on 64 ls_other clips, write nothing
    --silence             transcribe digital silence and quiet white noise (5 s, 30 s); append to silence.jsonl
    --chunk-ms 320        nemotron only: streaming chunk (80/160/320/560/1120); default = the model's own default
    --amp bf16            NeMo models: run under bf16 autocast instead of the default fp32
    --tail-pad-s 1.0      append this much silence to every short clip (live-dictation end of speech; RTFx still
                          counts only the real audio). Used for a Nemotron streaming variant.
    --tag NAME            output name (default: --model)

Per run: cold load (model files evicted from the page cache first), 5 s clip latency (median of 10 warm runs, batch 1),
then for every set a batch-1 pass and a batched pass (sorted by length), each timed with torch.cuda.synchronize, then
the long-form file. Audio is decoded into memory first and not timed; feature extraction is timed.
Writes bench/results/data/asr/runs/<tag>.jsonl and hyps/<tag>.jsonl (both overwritten).
"""
import argparse
import importlib.util
import json
import os
import platform
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DATA, LONGFORM, REPO_OUT, ROOT, SETS, SmiPeak, gpu_busy_report, manifest  # noqa: E402

t_process = time.perf_counter()
import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402
import torch  # noqa: E402

HUB = ROOT / "hf-cache" / "hub"
MODELS = {  # name -> (repo, revision, license, languages claimed by the card)
    "whisper": ("openai/whisper-large-v3-turbo", "41f01f3fe87f28c78e2fbf8b568835947dd65ed9", "MIT", "99"),
    "qwen": ("Qwen/Qwen3-ASR-1.7B-hf", "bcd2b5b7f32b480ab5790554cfa8347f246a14f3", "Apache-2.0", "30 + 22 Chinese dialects"),
    "fluid": ("FluidVoice-Labs/fluid-speech-pro", "46027a3bffc5817ce8f9b29add0a062610134a90", "CC-BY-4.0", "25 European"),
    "nemotron": ("nvidia/nemotron-3.5-asr-streaming-0.6b", "ea30d66debe3740a08b573244286791d423d6b3e", "OpenMDW-1.1",
                 "32 (19 transcription-ready + 13 broad-coverage)"),
}


def snapshot(name):
    repo, rev = MODELS[name][:2]
    return HUB / f"models--{repo.replace('/', '--')}" / "snapshots" / rev


def evict_page_cache(path: Path):
    """Drop the model files from the OS page cache so the load below reads from disk (no root needed)."""
    for f in path.iterdir():
        real = f.resolve()
        if real.is_file():
            fd = os.open(real, os.O_RDONLY)
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
            os.close(fd)


def sync():
    torch.cuda.synchronize()


# ------------------------------------------------------------------------------------------------ backends
class Whisper:
    precision = "fp16"
    backend = "transformers"

    def __init__(self, args):
        from transformers import WhisperForConditionalGeneration, WhisperProcessor
        p = snapshot("whisper")
        self.proc = WhisperProcessor.from_pretrained(p)
        self.model = WhisperForConditionalGeneration.from_pretrained(
            p, dtype=torch.float16, attn_implementation="sdpa").to("cuda").eval()

    @torch.inference_mode()
    def transcribe(self, audios, lang):
        feats = self.proc.feature_extractor(audios, sampling_rate=16000, return_tensors="pt").input_features
        ids = self.model.generate(feats.to("cuda", torch.float16), language=lang, task="transcribe")
        return self.proc.batch_decode(ids, skip_special_tokens=True)

    def longform_method(self):
        return "transformers pipeline, chunked algorithm: chunk_length_s=30, batch_size=16 (card: for a single long file)"

    @torch.inference_mode()
    def longform(self, audio, lang):
        from transformers import pipeline
        pipe = pipeline("automatic-speech-recognition", model=self.model, tokenizer=self.proc.tokenizer,
                        feature_extractor=self.proc.feature_extractor, dtype=torch.float16, device="cuda")
        return pipe(audio.copy(), chunk_length_s=30, batch_size=16,
                    generate_kwargs={"language": lang, "task": "transcribe"})["text"]


class Qwen:
    precision = "bf16"
    backend = "transformers (Qwen3ASRForConditionalGeneration, sdpa, eager generate; not vLLM)"
    MAX_NEW = 512  # generation_config default; short clips are <= 30 s

    def __init__(self, args):
        from transformers import AutoProcessor, Qwen3ASRForConditionalGeneration
        p = snapshot("qwen")
        self.proc = AutoProcessor.from_pretrained(p)
        self.model = Qwen3ASRForConditionalGeneration.from_pretrained(p, dtype=torch.bfloat16).to("cuda").eval()

    @torch.inference_mode()
    def _run(self, audios, lang, max_new):
        inputs = self.proc.apply_transcription_request(audio=list(audios), language=[lang] * len(audios))
        inputs = inputs.to("cuda", torch.bfloat16)
        out = self.model.generate(**inputs, max_new_tokens=max_new, do_sample=False)
        return self.proc.decode(out[:, inputs["input_ids"].shape[1]:], return_format="transcription_only")

    def transcribe(self, audios, lang):
        return self._run(audios, lang, self.MAX_NEW)

    def longform_method(self):
        return ("single pass (qwen-asr splits only above 1200 s; this file is shorter), max_new_tokens=8192; "
                "no repetition post-fix (qwen-asr's detect_and_fix_repetitions is not in transformers)")

    def longform(self, audio, lang):
        assert len(audio) / 16000 <= 1200
        return self._run([audio], lang, 8192)[0]


class NemoBase:
    backend = "NeMo 3.0.0"

    def amp(self):
        return torch.autocast("cuda", dtype=torch.bfloat16, enabled=self.use_amp)


class Fluid(NemoBase):
    def __init__(self, args):
        p = snapshot("fluid")
        # The card's loader: fluid_speech.py from the model repo (reviewed: adds one block, loads weights strictly).
        spec = importlib.util.spec_from_file_location("fluid_speech", p / "fluid_speech.py")
        self.fs = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.fs)
        self.model = self.fs.load(str(p / "fluid-speech-pro.nemo"), map_location="cuda")
        self.use_amp = args.amp == "bf16"
        self.precision = "bf16 autocast (fp32 weights)" if self.use_amp else "fp32 weights, TF32 matmul (NeMo default)"
        self.backend = "NeMo 3.0.0, transcribe(), greedy TDT (card default; leaderboard uses beam 4)"

    @torch.inference_mode()
    def transcribe(self, audios, lang):  # language is auto-detected; there is no language option
        with self.amp():
            hyps = self.model.transcribe(list(audios), batch_size=len(audios), verbose=False)
        return [h.text if hasattr(h, "text") else h for h in hyps]

    def longform_method(self):
        return ("transcribe() whole file after change_attention_model('rel_pos_local_attn', [256, 256]) and "
                "change_subsampling_conv_chunking_factor(1) (Parakeet v3 card's long-audio recipe)")

    def longform(self, audio, lang):
        self.model.change_attention_model("rel_pos_local_attn", [256, 256])
        self.model.change_subsampling_conv_chunking_factor(1)
        try:
            return self.transcribe([audio], lang)[0]
        finally:
            self.model.change_attention_model("rel_pos", [-1, -1])
            self.model.change_subsampling_conv_chunking_factor(-1)


class Nemotron(NemoBase):
    LOCALE = {"en": "en-US", "de": "de-DE", "fr": "fr-FR", "es": "es-US"}  # FLEURS es_419 is Latin American

    def __init__(self, args):
        from nemo.collections.asr.models import ASRModel
        from nemo.collections.asr.parts.submodules.rnnt_decoding import RNNTDecodingConfig
        p = snapshot("nemotron")
        self.model = ASRModel.restore_from(str(p / "nemotron-3.5-asr-streaming-0.6b.nemo"), map_location="cuda")
        self.default_att = list(self.model.encoder.att_context_size)
        if args.chunk_ms:
            right = {80: 0, 160: 1, 320: 3, 560: 6, 1120: 13}[args.chunk_ms]
            self.model.encoder.set_default_att_context_size([self.default_att[0], right])
        self.att = list(self.model.encoder.att_context_size)
        self.chunk_ms = (self.att[1] + 1) * 80
        # as in NeMo's speech_to_text_cache_aware_streaming_infer.py
        self.model.change_decoding_strategy(RNNTDecodingConfig(fused_batch_size=-1))
        self.model.eval()
        self.lang = None
        self.use_amp = args.amp == "bf16"
        self.precision = "bf16 autocast (fp32 weights)" if self.use_amp else "fp32 weights, TF32 matmul (NeMo cache-aware streaming default)"
        self.backend = (f"NeMo 3.0.0 cache-aware streaming (conformer_stream_step), att_context_size={self.att}, "
                        f"chunk {self.chunk_ms} ms; model default {self.default_att}")
        self.step_times = []
        # One buffer, reset per call, as NeMo's script does (constructing one deep-copies the large model config: ~1.6 s)
        from nemo.collections.asr.parts.utils.streaming_utils import CacheAwareStreamingAudioBuffer
        self.buf = CacheAwareStreamingAudioBuffer(model=self.model, online_normalization=False,
                                                  pad_and_drop_preencoded=False)

    def set_lang(self, lang):
        if lang != self.lang:
            self.model.set_inference_prompt(self.LOCALE[lang])
            self.model.decoding.set_strip_lang_tags(True)
            self.lang = lang

    @torch.inference_mode()
    def transcribe(self, audios, lang, time_steps=False):
        self.set_lang(lang)
        m, buf = self.model, self.buf
        buf.reset_buffer()
        for a in audios:
            buf.append_audio(a.astype(np.float32), stream_id=-1)
        ch, ct, cl = m.encoder.get_initial_cache_state(batch_size=len(audios))
        prev_hyps, pred_out, texts = None, None, None
        with self.amp():
            for step, (chunk, chunk_len) in enumerate(iter(buf)):
                t = time.perf_counter()
                pred_out, texts, ch, ct, cl, prev_hyps = m.conformer_stream_step(
                    processed_signal=chunk, processed_signal_length=chunk_len, cache_last_channel=ch,
                    cache_last_time=ct, cache_last_channel_len=cl, keep_all_outputs=buf.is_buffer_empty(),
                    previous_hypotheses=prev_hyps, previous_pred_out=pred_out,
                    drop_extra_pre_encoded=0 if step == 0 else m.encoder.streaming_cfg.drop_extra_pre_encoded,
                    return_transcription=True)
                if time_steps:
                    sync()
                    self.step_times.append(time.perf_counter() - t)
        return [h.text if hasattr(h, "text") else h for h in texts]

    def longform_method(self):
        return f"streamed through the same cache-aware loop ({self.chunk_ms} ms chunks), no chunking needed"

    def longform(self, audio, lang):
        return self.transcribe([audio], lang)[0]


BACKENDS = {"whisper": Whisper, "qwen": Qwen, "fluid": Fluid, "nemotron": Nemotron}


# ------------------------------------------------------------------------------------------------ helpers
def load_audio(path):
    a, sr = sf.read(path, dtype="float32")
    assert sr == 16000 and a.ndim == 1, path
    return a


def timed(fn, *a):
    sync()
    t = time.perf_counter()
    out = fn(*a)
    sync()
    return out, time.perf_counter() - t


EMPTY_CACHE = True


def free_cache():
    """Release cached blocks so nvidia-smi shows this phase's footprint. Not for NeMo models: its CUDA-graph
    RNNT/TDT decoders then hit 'illegal memory access' (seen with Fluid), so there nvidia-smi is max-so-far."""
    if EMPTY_CACHE:
        torch.cuda.empty_cache()


def mib(x):
    return round(x / 2**20)


def run_set(m, name, rows, audios, lang, batch, smi):
    """Batch-1 pass in manifest order, then batched pass sorted by length (longest first)."""
    res = {"set": name, "lang": lang, "n": len(rows), "audio_s": round(sum(r["duration"] for r in rows), 2)}
    hyps = {"bs1": [None] * len(rows), "batch": [None] * len(rows)}
    free_cache()
    torch.cuda.reset_peak_memory_stats()
    smi.reset()
    wall = 0.0
    for i, a in enumerate(audios):
        out, dt = timed(m.transcribe, [a], lang)
        hyps["bs1"][i], wall = out[0], wall + dt
    res.update(bs1_wall_s=round(wall, 3), bs1_rtfx=round(res["audio_s"] / wall, 1),
               bs1_peak_alloc_mib=mib(torch.cuda.max_memory_allocated()), bs1_smi_peak_mib=smi.peak)
    free_cache()
    torch.cuda.reset_peak_memory_stats()
    smi.reset()
    order = sorted(range(len(rows)), key=lambda i: -rows[i]["duration"])
    wall = 0.0
    for s in range(0, len(order), batch):
        idx = order[s:s + batch]
        out, dt = timed(m.transcribe, [audios[i] for i in idx], lang)
        wall += dt
        for i, h in zip(idx, out):
            hyps["batch"][i] = h
    res.update(batch=batch, batch_wall_s=round(wall, 3), batch_rtfx=round(res["audio_s"] / wall, 1),
               batch_peak_alloc_mib=mib(torch.cuda.max_memory_allocated()), batch_smi_peak_mib=smi.peak)
    return res, hyps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True, choices=BACKENDS)
    ap.add_argument("--sets", default="")
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--sanity", type=int, default=0)
    ap.add_argument("--sweep", action="store_true")
    ap.add_argument("--silence", action="store_true")
    ap.add_argument("--chunk-ms", type=int, default=0)
    ap.add_argument("--amp", default="", choices=["", "bf16"])
    ap.add_argument("--no-longform", action="store_true")
    ap.add_argument("--tail-pad-s", type=float, default=0.0)
    ap.add_argument("--tag", default="")
    args = ap.parse_args()
    tag = args.tag or args.model
    if args.model in ("fluid", "nemotron"):
        global EMPTY_CACHE
        EMPTY_CACHE = False
        torch.set_float32_matmul_precision("high")  # TF32 matmuls, as NeMo's inference scripts set
        from nemo.utils import logging as nemo_logging
        nemo_logging.setLevel(nemo_logging.WARNING)  # NeMo INFO dumps the full model config

    busy = gpu_busy_report()
    print(f"[{tag}] other GPU processes at start: {busy or 'none'}", flush=True)
    import_s = time.perf_counter() - t_process

    evict_page_cache(snapshot(args.model))
    smi = SmiPeak().start()
    sync()
    t = time.perf_counter()
    m = BACKENDS[args.model](args)
    sync()
    load_s = time.perf_counter() - t
    weights_mib = mib(torch.cuda.memory_allocated())
    print(f"[{tag}] cold load {load_s:.1f} s (imports {import_s:.1f} s), weights {weights_mib} MiB, "
          f"precision {m.precision}, backend {m.backend}", flush=True)

    sets = [s for s in (args.sets.split(",") if args.sets else list(SETS) + [LONGFORM]) if s]
    clip5 = load_audio(DATA / "latency5s.wav")

    if args.sanity:
        for name in sets:
            rows = manifest(name)[:args.sanity] if name != LONGFORM else []
            for r in rows:
                h = m.transcribe([load_audio(r["audio"])], r["lang"])[0]
                print(f"\n[{name}] {r['id']} ({r['duration']:.1f} s)\n  REF: {r['text']}\n  HYP: {h}", flush=True)
        return

    # warm-up: batch 1 and one full batch
    warm = [load_audio(r["audio"]) for r in manifest("ls_other")[:max(args.batch, 8)]]
    for _ in range(3):
        m.transcribe([clip5], "en")
    m.transcribe(warm[:args.batch], "en")
    sync()

    if args.silence:
        rng = np.random.default_rng(0)
        probes = {f"{kind}_{sec}s": (np.zeros(sec * 16000, np.float32) if kind == "silence" else
                                     (rng.standard_normal(sec * 16000) * 0.003).astype(np.float32))
                  for kind in ("silence", "noise-50dBFS") for sec in (5, 30)}
        rows = []
        for lang in ("en", "de"):
            for name, a in probes.items():
                h = m.transcribe([a], lang)[0]
                rows.append({"tag": tag, "probe": name, "lang_hint": lang, "hyp": h})
                print(f"[{tag}] {name} ({lang}): {h!r}", flush=True)
        with open(REPO_OUT / "silence.jsonl", "a") as f:
            f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
        return

    if args.sweep:
        clips = [load_audio(r["audio"]) for r in manifest("ls_other")[:64]]
        audio_s = sum(len(c) for c in clips) / 16000
        for b in (1, 8, 16, 32, 64):
            torch.cuda.reset_peak_memory_stats()
            m.transcribe(clips[:b], "en")  # warm this shape
            wall = sum(timed(m.transcribe, clips[s:s + b], "en")[1] for s in range(0, 64, b))
            print(f"[{tag}] sweep batch {b:3d}: RTFx {audio_s / wall:7.1f}  peak alloc "
                  f"{mib(torch.cuda.max_memory_allocated())} MiB", flush=True)
        return

    # latency of one 5 s clip, batch 1
    lat = []
    for _ in range(10):
        lat.append(timed(m.transcribe, [clip5], "en")[1])
    latency = {"latency5s_median_ms": round(statistics.median(lat) * 1000, 1),
               "latency5s_min_ms": round(min(lat) * 1000, 1), "latency5s_max_ms": round(max(lat) * 1000, 1)}
    if args.model == "nemotron":
        m.step_times = []
        m.transcribe([clip5], "en", time_steps=True)
        latency.update(stream_chunk_ms=m.chunk_ms, stream_steps_5s=len(m.step_times),
                       stream_step_median_ms=round(statistics.median(m.step_times) * 1000, 2))
    print(f"[{tag}] 5 s clip latency: {latency}", flush=True)

    common = {"tag": tag, "model": MODELS[args.model][0], "revision": MODELS[args.model][1],
              "license": MODELS[args.model][2], "languages": MODELS[args.model][3], "precision": m.precision,
              "backend": m.backend, "cold_load_s": round(load_s, 2), "import_s": round(import_s, 2),
              "weights_alloc_mib": weights_mib, **latency, "gpu": torch.cuda.get_device_name(),
              "torch": torch.__version__, "python": platform.python_version(),
              "date": time.strftime("%Y-%m-%d %H:%M"), "other_gpu_procs_at_start": busy,
              "tail_pad_s": args.tail_pad_s}
    out_dir = REPO_OUT
    (out_dir / "runs").mkdir(parents=True, exist_ok=True)
    (out_dir / "hyps").mkdir(parents=True, exist_ok=True)
    runs_f = open(out_dir / "runs" / f"{tag}.jsonl", "w")
    hyps_f = open(out_dir / "hyps" / f"{tag}.jsonl", "w")

    for name in sets:
        rows = manifest(name)
        lang = rows[0]["lang"]
        audios = [load_audio(r["audio"]) for r in rows]
        if args.tail_pad_s and name != LONGFORM:
            pad = np.zeros(int(args.tail_pad_s * 16000), np.float32)
            audios = [np.concatenate([a, pad]) for a in audios]
        if name == LONGFORM:
            if args.no_longform:
                continue
            free_cache()
            torch.cuda.reset_peak_memory_stats()
            smi.reset()
            try:
                hyp, dt = timed(m.longform, audios[0], lang)
                res = {"set": name, "lang": lang, "n": 1, "audio_s": rows[0]["duration"], "longform_wall_s": round(dt, 2),
                       "longform_rtfx": round(rows[0]["duration"] / dt, 1), "longform_method": m.longform_method(),
                       "longform_peak_alloc_mib": mib(torch.cuda.max_memory_allocated()),
                       "longform_smi_peak_mib": smi.peak}
                hyps_f.write(json.dumps({"tag": tag, "set": name, "id": rows[0]["id"], "mode": "longform",
                                         "hyp": hyp}, ensure_ascii=False) + "\n")
            except torch.OutOfMemoryError as e:
                res = {"set": name, "lang": lang, "n": 1, "audio_s": rows[0]["duration"], "error": f"OOM: {e}"[:300],
                       "longform_method": m.longform_method()}
                torch.cuda.empty_cache()
            print(f"[{tag}] {name}: {res}", flush=True)
        else:
            res, hyps = run_set(m, name, rows, audios, lang, args.batch, smi)
            for mode, hs in hyps.items():
                for r, h in zip(rows, hs):
                    hyps_f.write(json.dumps({"tag": tag, "set": name, "id": r["id"], "mode": mode, "hyp": h},
                                            ensure_ascii=False) + "\n")
            print(f"[{tag}] {name}: {res}", flush=True)
        runs_f.write(json.dumps({**common, **res}, ensure_ascii=False) + "\n")
        runs_f.flush()
        hyps_f.flush()
    smi.stop()
    print(f"[{tag}] done", flush=True)


if __name__ == "__main__":
    main()
