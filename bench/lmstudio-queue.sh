#!/usr/bin/env bash
# lmstudio-queue.sh — bench several LM Studio models in a row, one loaded at a time.
#
# Usage:  LMSTUDIO_URL=http://<mac>:1234 bench/lmstudio-queue.sh "model-key:context" ["model-key:context" ...]
#
# For each model: unload everything, load it with the given context (1 slot, flash attention), run the full suite
# with bench_lmstudio.py. If the load fails, retry at 65536 context and skip the ~80K speed test (it needs ~100K).
# BENCH_ONLY=code,refusal runs only those tests. Logs go to results/data/lmstudio/run-<model>${LOG_SUFFIX}.log
# (set LOG_SUFFIX, e.g. -omlx, to keep an earlier run's log).
set -uo pipefail
cd "$(dirname "$0")"
U=${LMSTUDIO_URL:-http://192.168.0.158:1234}

unload_all() {
  curl -s -m 30 "$U/api/v1/models" | python3 -c '
import json, sys
for m in json.load(sys.stdin)["models"]:
    for i in m["loaded_instances"]:
        print(i["id"])' | while read -r id; do
    curl -s -m 120 -X POST "$U/api/v1/models/unload" -H 'Content-Type: application/json' -d "{\"instance_id\":\"$id\"}" >/dev/null
  done
}

load() {  # model, context -> 0 if loaded
  curl -s -m 900 -X POST "$U/api/v1/models/load" -H 'Content-Type: application/json' \
       -d "{\"model\":\"$1\",\"context_length\":$2,\"parallel\":1,\"flash_attention\":true}" | tee /dev/stderr | grep -q '"status": *"loaded"'
}

for spec in "$@"; do
  model=${spec%:*}; ctx=${spec##*:}
  log="results/data/lmstudio/run-$(echo "$model" | tr '/@' '__')${LOG_SUFFIX:-}.log"
  echo "=== $model @ $ctx  $(date -u +%H:%M)"
  unload_all
  if load "$model" "$ctx" 2>>"$log.load"; then
    python3 -u bench_lmstudio.py "$model" ${BENCH_ONLY:+--only "$BENCH_ONLY"} > "$log" 2>&1
  elif load "$model" 65536 2>>"$log.load"; then
    echo "  loaded only at 65536 context: skipping the ~80K speed test"
    BENCH_SKIP_80K=1 python3 -u bench_lmstudio.py "$model" ${BENCH_ONLY:+--only "$BENCH_ONLY"} > "$log" 2>&1
  else
    echo "  could not load $model (see $log.load); skipped"
    continue
  fi
  tail -n 4 "$log" | sed 's/^/  /'
done
unload_all
echo "=== queue done $(date -u +%H:%M)"
