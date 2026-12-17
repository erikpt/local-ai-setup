"""Shared helpers for the ASR benchmark: paths, manifests, text normalizers, GPU memory probes.

Imported by make_subsets.py, run.py and score.py. Has no heavy imports at module level, so both venvs can use it.
"""
import json
import os
import subprocess
import threading
import time
from pathlib import Path

ROOT = Path(os.environ.get("ASR_ROOT", "/models/asr-bench"))
DATA = ROOT / "data"
REPO_OUT = Path(__file__).resolve().parents[1] / "results" / "data" / "asr"

SEED = 20261217
# set name -> (language, nominal sample count). Order is the report order.
SETS = {
    "ls_clean": ("en", 200), "ls_other": ("en", 200), "ami": ("en", 200), "earnings22": ("en", 200),
    "voxpopuli": ("en", 200), "urgent2024": ("en", 200),
    "fleurs_de": ("de", 100), "fleurs_fr": ("fr", 100), "fleurs_es": ("es", 100),
}
LONGFORM = "longform_earnings22"


def read_jsonl(path):
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def manifest(name):
    rows = read_jsonl(DATA / name / "manifest.jsonl")
    for r in rows:  # audio paths may be relative to ROOT
        r["audio"] = str(ROOT / r["audio"])
    return rows


# ---- text normalization (as the Open ASR Leaderboard does) ----
_en_norm = None


def english_normalizer():
    """Whisper EnglishTextNormalizer with Whisper's British->American spelling map (normalizer.json)."""
    global _en_norm
    if _en_norm is None:
        from huggingface_hub import hf_hub_download
        from transformers.models.whisper.english_normalizer import EnglishTextNormalizer
        p = hf_hub_download("openai/whisper-large-v3-turbo", "normalizer.json",
                            revision="41f01f3fe87f28c78e2fbf8b568835947dd65ed9")
        _en_norm = EnglishTextNormalizer(json.load(open(p)))
    return _en_norm


def normalize(text, lang):
    if lang == "en":
        return english_normalizer()(text)
    from transformers.models.whisper.english_normalizer import BasicTextNormalizer
    return BasicTextNormalizer()(text)


# ---- GPU memory observation via nvidia-smi (own process only) ----
class SmiPeak:
    """Polls nvidia-smi for this process's GPU memory (MiB) and keeps the maximum."""

    def __init__(self, interval=0.25):
        self.interval, self.peak, self._stop = interval, 0, threading.Event()
        self.pid = os.getpid()
        self.t = threading.Thread(target=self._run, daemon=True)

    def _sample(self):
        try:
            out = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"],
                                 capture_output=True, text=True, timeout=5).stdout
        except Exception:
            return 0
        for line in out.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) == 2 and parts[0] == str(self.pid):
                return int(parts[1])
        return 0

    def _run(self):
        while not self._stop.is_set():
            self.peak = max(self.peak, self._sample())
            time.sleep(self.interval)

    def start(self):
        self.t.start()
        return self

    def reset(self):
        self.peak = self._sample()

    def stop(self):
        self._stop.set()


def gpu_busy_report():
    """Other processes on the GPU (pid, name, MiB), for the pre-run check."""
    out = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory", "--format=csv,noheader"],
                         capture_output=True, text=True).stdout.strip()
    return [l for l in out.splitlines() if l and not l.startswith(str(os.getpid()))]
