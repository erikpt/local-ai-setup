#!/usr/bin/env bash
# Run every model, each in its own process, then score.  bash bench/asr/run_all.sh [tag ...]
# Before each model it waits (up to 30 min) for the GPU to be free of other processes; it never stops them.
# Logs: bench/results/data/asr/logs/<tag>.log
set -euo pipefail
ROOT=${ASR_ROOT:-/models/asr-bench}
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=$HERE/../results/data/asr
export HF_HOME=$ROOT/hf-cache HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 TOKENIZERS_PARALLELISM=false
mkdir -p "$OUT/logs"
cd "$ROOT"

# tag -> venv and run.py arguments (batch sizes from the --sweep runs, see logs/sweep.log)
declare -A VENV=( [whisper]=tf [qwen]=tf [fluid]=nemo [fluid-bf16]=nemo [nemotron]=nemo [nemotron-pad1s]=nemo
                  [nemotron-1120ms]=nemo )
declare -A ARGS=(
  [whisper]="--model whisper --batch 64"
  [qwen]="--model qwen --batch 64"
  [fluid]="--model fluid --batch 16"
  [fluid-bf16]="--model fluid --amp bf16 --batch 16 --tag fluid-bf16"
  [nemotron]="--model nemotron --batch 64"
  [nemotron-pad1s]="--model nemotron --batch 64 --tail-pad-s 1.0 --no-longform --tag nemotron-pad1s"
  [nemotron-1120ms]="--model nemotron --chunk-ms 1120 --batch 64 --tag nemotron-1120ms"
)

wait_gpu() {
  for i in $(seq 1 31); do
    busy=$(nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv,noheader)
    [ -z "$busy" ] && return 0
    echo "$(date +%T) GPU busy: $busy -- waiting ($i/30 min)"
    [ "$i" -gt 30 ] && { echo "GPU busy for >30 min, giving up"; exit 3; }
    sleep 60
  done
}

TAGS=${*:-whisper qwen fluid nemotron fluid-bf16 nemotron-pad1s nemotron-1120ms}
for t in $TAGS; do
  wait_gpu
  echo "=== $t $(date '+%F %T')" | tee "$OUT/logs/$t.log"
  "$ROOT/venv-${VENV[$t]}/bin/python" -I "$HERE/run.py" ${ARGS[$t]} 2>&1 | tee -a "$OUT/logs/$t.log"
done
"$ROOT/venv-tf/bin/python" -I "$HERE/score.py" | tee "$OUT/summary.md"
