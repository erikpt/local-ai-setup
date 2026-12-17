#!/usr/bin/env bash
# Speech-to-text benchmark setup: Python 3.12 venvs, models and test data under /models/asr-bench.
#
#   bash bench/asr/setup.sh          # everything (idempotent; re-running skips what exists)
#   bash bench/asr/setup.sh venvs    # only the venvs
#   bash bench/asr/setup.sh models   # only model downloads
#   bash bench/asr/setup.sh data     # only dataset downloads + subset build
#
# Layout:  bin/uv, python/ (uv-managed CPython 3.12), venv-tf (transformers: Whisper, Qwen3-ASR, scorer),
#          venv-nemo (NeMo: Fluid Speech Pro, Nemotron streaming), hf-cache/ (HF_HOME), data/ (subsets).
# Everything downloaded is pinned to a revision so the subsets are reproducible. Exact package versions used for
# the 2026-12-17 run: bench/results/data/asr/logs/env-{tf,nemo}.txt
set -euo pipefail

ROOT=${ASR_ROOT:-/models/asr-bench}
HERE=$(cd "$(dirname "$0")" && pwd)
export UV_PYTHON_INSTALL_DIR=$ROOT/python UV_CACHE_DIR=$ROOT/uv-cache HF_HOME=$ROOT/hf-cache
export HF_HUB_DISABLE_TELEMETRY=1
UV=$ROOT/bin/uv
mkdir -p "$ROOT/bin" "$ROOT/data"

# Pinned revisions (as of 2026-12-17)
OAL_REV=de79e57adf9983993bcc72586d7313460825f5eb      # hf-audio/open-asr-leaderboard (ex esb-datasets-test-only-sorted)
FLEURS_REV=70bb2e84b976b7e960aa89f1c648e09c59f894dd   # google/fleurs
E22_REV=0a034f9ed86d33a3859d9025d3e621cf243773ab      # distil-whisper/earnings22 (full calls)

venvs() {
  if [ ! -x "$UV" ]; then
    mkdir -p "$ROOT/dl/uv" && cd "$ROOT/dl/uv"
    curl -sSL -o uv.tar.gz https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-unknown-linux-gnu.tar.gz
    tar xzf uv.tar.gz && cp uv-x86_64-unknown-linux-gnu/uv "$UV"
  fi
  "$UV" python install 3.12
  if [ ! -x "$ROOT/venv-tf/bin/python" ]; then
    "$UV" venv -q -p 3.12 "$ROOT/venv-tf"
    VIRTUAL_ENV=$ROOT/venv-tf "$UV" pip install --torch-backend=auto \
      torch "transformers==5.27.1" accelerate soundfile jiwer pyarrow numpy pandas huggingface_hub
  fi
  if [ ! -x "$ROOT/venv-nemo/bin/python" ]; then
    "$UV" venv -q -p 3.12 "$ROOT/venv-nemo"
    # NeMo 3.0.0 still uses torch.jit.script, which torch 2.16 removed: pin torch < 2.15.
    VIRTUAL_ENV=$ROOT/venv-nemo "$UV" pip install --torch-backend=auto \
      "torch<2.15" Cython packaging "nemo_toolkit[asr]==3.0.0" soundfile jiwer pyarrow
  fi
}

models() {
  local hf=$ROOT/venv-tf/bin/hf
  # --include/--exclude take ONE pattern; further words are read as file names (a 2nd pattern broke a download)
  $hf download FluidVoice-Labs/fluid-speech-pro --revision 46027a3bffc5817ce8f9b29add0a062610134a90 --exclude "assets/*"
  $hf download Qwen/Qwen3-ASR-1.7B-hf --revision bcd2b5b7f32b480ab5790554cfa8347f246a14f3
  $hf download nvidia/nemotron-3.5-asr-streaming-0.6b --revision ea30d66debe3740a08b573244286791d423d6b3e \
    --exclude "*.gguf"
  $hf download openai/whisper-large-v3-turbo --revision 41f01f3fe87f28c78e2fbf8b568835947dd65ed9
}

data() {
  local hf=$ROOT/venv-tf/bin/hf raw=$ROOT/data/raw
  # Open ASR Leaderboard test sets (non-gated configs only). TED-LIUM was removed from the repo on
  # 2026-05-27 because LIUM withdrew it over copyright; urgent2024 (noisy speech) is used in its place.
  # One --include pattern per call (see models()); FLEURS files are named explicitly.
  for cfg in librispeech ami earnings22 voxpopuli urgent2024; do
    $hf download hf-audio/open-asr-leaderboard --repo-type dataset --revision $OAL_REV \
      --local-dir "$raw/oal" --include "$cfg/*"
  done
  for lang in de_de fr_fr es_419; do
    $hf download google/fleurs data/$lang/test.tsv data/$lang/audio/test.tar.gz --repo-type dataset \
      --revision $FLEURS_REV --local-dir "$raw/fleurs"
  done
  $hf download distil-whisper/earnings22 --repo-type dataset --revision $E22_REV --local-dir "$raw/earnings22-full" \
    --include "full/*"
  # Build the fixed subsets as 16 kHz mono WAV + manifest.jsonl (script lives outside the download dirs).
  cd "$ROOT" && "$ROOT/venv-tf/bin/python" -I "$HERE/make_subsets.py" --raw "$raw" --out "$ROOT/data"
}

case "${1:-all}" in
  venvs) venvs ;;
  models) models ;;
  data) data ;;
  all) venvs; models; data ;;
  *) echo "usage: $0 [all|venvs|models|data]"; exit 1 ;;
esac
