#!/bin/bash
# install-fluid-speech.sh — fluid-speech-pro speech-to-text (CC BY 4.0) in its own Python 3.12 venv under $DIR.
# NeMo 3.0.0 needs Python <= 3.12 and torch < 2.15 (it still uses torch.jit.script), hence uv and a pinned torch.
# Weights (~2.5 GB) are pinned to the revision benchmarked in bench/results/SPEECH-TO-TEXT.md.
set -euo pipefail
DIR="${DIR:-/models/fluid-speech}"
REV=46027a3bffc5817ce8f9b29add0a062610134a90
export UV_PYTHON_INSTALL_DIR=$DIR/python HF_HOME=$DIR/hf-cache HF_HUB_DISABLE_TELEMETRY=1
mkdir -p "$DIR/bin"
UV=$DIR/bin/uv
if [[ ! -x $UV ]]; then
  tmp=$(mktemp -d)
  curl -sSL https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-unknown-linux-gnu.tar.gz | tar xz -C "$tmp"
  cp "$tmp"/uv-x86_64-unknown-linux-gnu/uv "$UV" && rm -rf "$tmp"
fi
"$UV" python install 3.12
[[ -x $DIR/venv/bin/python ]] || "$UV" venv -q -p 3.12 "$DIR/venv"
VIRTUAL_ENV=$DIR/venv "$UV" pip install -q --torch-backend=auto \
  "torch<2.15" Cython packaging "nemo_toolkit[asr]==3.0.0" fastapi uvicorn python-multipart
"$DIR/venv/bin/hf" download FluidVoice-Labs/fluid-speech-pro --revision $REV --exclude "assets/*" >/dev/null
install -m 644 "$(dirname "$0")/server.py" "$DIR/server.py"
chown -R llama:llama "$DIR"
"$DIR/venv/bin/python" -c "import nemo, torch; print('nemo', nemo.__version__, 'torch', torch.__version__)"
echo "fluid-speech-pro installed in $DIR"
