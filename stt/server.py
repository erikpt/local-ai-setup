#!/usr/bin/env python3
"""Minimal OpenAI-compatible speech-to-text server for FluidVoice's fluid-speech-pro (CC BY 4.0).

POST /v1/audio/transcriptions  multipart: file=<audio>, model, response_format=json|text|verbose_json
  -> {"text": "..."}.  Any format ffmpeg reads. `language` and `prompt` are accepted and ignored: the model
  detects the language itself (25 European languages).
GET  /health, GET /v1/models
Run: python server.py --port 5891 [--device auto|cuda|cpu]

--device auto uses the GPU only if at least --min-free-gb is free when the server starts, else the CPU, so a large
LLM already on the GPU is never pushed into out-of-memory. Audio over 60 s uses local attention (Parakeet's
long-audio recipe); audio over 6 min is also cut into ~5 min pieces at quiet points, which keeps VRAM flat.
"""
import argparse, importlib.util, os, re, subprocess, tempfile, threading, time
from pathlib import Path

import numpy as np
import torch
import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import PlainTextResponse
from huggingface_hub import snapshot_download

REPO, REV = "FluidVoice-Labs/fluid-speech-pro", "46027a3bffc5817ce8f9b29add0a062610134a90"
SR = 16000
LOCAL_ATTN_S = 60          # above this, switch to local attention
PIECE_S = 300              # above this, cut into pieces of about this length (keeps VRAM at ~3.7 GB)
MAX_S = 4 * 3600

ap = argparse.ArgumentParser()
ap.add_argument("--host", default="127.0.0.1")
ap.add_argument("--port", type=int, default=5891)
ap.add_argument("--device", default="auto", choices=["auto", "cuda", "cpu"])
ap.add_argument("--min-free-gb", type=float, default=4.5)
ap.add_argument("--threads", type=int, default=max(1, (os.cpu_count() or 2) // 2), help="CPU threads (CPU mode)")
args = ap.parse_args()
os.chdir(Path(__file__).resolve().parent)  # NeMo reads optional config files from the working directory

device = args.device
if device == "auto":
    free = torch.cuda.mem_get_info()[0] / 2**30 if torch.cuda.is_available() else 0.0
    device = "cuda" if free >= args.min_free_gb else "cpu"
    print(f"GPU free {free:.1f} GiB -> {device}", flush=True)
if device == "cpu":
    torch.set_num_threads(args.threads)

# The model card's loader (fluid_speech.py in the model repo): builds Parakeet TDT 0.6B v3 plus one extra block.
p = Path(snapshot_download(REPO, revision=REV, local_files_only=True, ignore_patterns=["assets/*"]))
spec = importlib.util.spec_from_file_location("fluid_speech", p / "fluid_speech.py")
fs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fs)
t0 = time.time()
model = fs.load(str(p / "fluid-speech-pro.nemo"), map_location=device)
model.eval()
print(f"loaded on {device} in {time.time() - t0:.1f} s", flush=True)
lock = threading.Lock()        # one transcription at a time; the attention mode is model state
app = FastAPI()


def decode(path):
    """Any audio/video file -> 16 kHz mono float32 via ffmpeg."""
    r = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(SR),
                        "-f", "f32le", "pipe:1"], capture_output=True)
    if r.returncode != 0:
        raise HTTPException(400, f"could not decode audio: {r.stderr.decode(errors='replace')[:300]}")
    return np.frombuffer(r.stdout, dtype=np.float32)


def pieces(a):
    """Cut long audio into ~PIECE_S pieces, each cut at the quietest 100 ms within 10 s of the boundary."""
    out, start, win = [], 0, SR // 10
    while len(a) - start > PIECE_S * SR * 1.2:
        lo, hi = start + (PIECE_S - 10) * SR, start + (PIECE_S + 10) * SR
        e = np.convolve(a[lo:hi] ** 2, np.ones(win), "valid")
        cut = lo + int(np.argmin(e)) + win // 2
        out.append(a[start:cut])
        start = cut
    out.append(a[start:])
    return out


def run(chunks, local):
    if local:
        model.change_attention_model("rel_pos_local_attn", [256, 256])
        model.change_subsampling_conv_chunking_factor(1)
    try:
        with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16, enabled=device == "cuda"):
            hyps = model.transcribe(chunks, batch_size=1, verbose=False)
    finally:
        if local:
            model.change_attention_model("rel_pos", [-1, -1])
            model.change_subsampling_conv_chunking_factor(-1)
    return [h.text if hasattr(h, "text") else h for h in hyps]


def clean(text):
    # The tokenizer has no token for some characters (e.g. German „quotes"); it emits "⁇" for them.
    return re.sub(r"\s+", " ", text.replace("⁇", "")).strip()


@app.get("/health")
def health():
    return {"status": "ok", "device": device}


@app.get("/v1/models")
def models():
    return {"object": "list", "data": [{"id": "fluid-speech-pro", "object": "model"}]}


@app.post("/v1/audio/transcriptions")
def transcriptions(file: UploadFile = File(...), model_name: str = Form("fluid-speech-pro", alias="model"),
                   response_format: str = Form("json"), language: str | None = Form(None),
                   prompt: str | None = Form(None), temperature: float | None = Form(None)):
    if response_format not in ("json", "text", "verbose_json"):
        raise HTTPException(400, "response_format must be json, text or verbose_json")
    with tempfile.NamedTemporaryFile(suffix=Path(file.filename or "").suffix[:10]) as tmp:
        while chunk := file.file.read(1 << 20):
            tmp.write(chunk)
        tmp.flush()
        a = decode(tmp.name)
    dur = len(a) / SR
    if dur < 0.1:
        text = ""
    elif dur > MAX_S:
        raise HTTPException(413, f"audio longer than {MAX_S // 3600} h")
    else:
        with lock:
            text = clean(" ".join(run(pieces(a) if dur > PIECE_S * 1.2 else [a], local=dur > LOCAL_ATTN_S)))
    if response_format == "text":
        return PlainTextResponse(text)
    if response_format == "verbose_json":
        return {"task": "transcribe", "duration": round(dur, 2), "text": text, "segments": []}
    return {"text": text}


if __name__ == "__main__":
    uvicorn.run(app, host=args.host, port=args.port)
