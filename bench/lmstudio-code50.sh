#!/usr/bin/env bash
# lmstudio-code50.sh — 50-sample coding run (10 per task) for each "model:context:label", one model loaded at a time.
# Usage: LMSTUDIO_URL=http://<mac>:1234 bench/lmstudio-code50.sh "model-key:262144:label" [...]
# Logs: results/data/lmstudio/run-<model>-<label>-code50.log. Rows land in results.jsonl with code.of == 50.
# EXPECT_ENGINE=mlx-llm (or omlx, llama.cpp) skips a model whose loaded instance is served by another engine. LM Studio
# can pick a different engine for different load settings, so this checks the instance the bench will actually use.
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
for spec in "$@"; do
  IFS=: read -r model ctx label <<<"$spec"
  log="results/data/lmstudio/run-$(echo "$model" | tr '/@' '__')-$label-code50.log"
  echo "=== $model @ $ctx ($label)  $(date -u +%H:%M)"
  unload_all
  if curl -s -m 900 -X POST "$U/api/v1/models/load" -H 'Content-Type: application/json' \
       -d "{\"model\":\"$model\",\"context_length\":$ctx,\"parallel\":1,\"flash_attention\":true}" | grep -q '"status": *"loaded"'; then
    engine=$(curl -s -m 300 "$U/api/v0/chat/completions" -H 'Content-Type: application/json' \
      -d "{\"model\":\"$model\",\"messages\":[{\"role\":\"user\",\"content\":\"Say hi.\"}],\"max_tokens\":20}" |
      python3 -c 'import json,sys; r=json.load(sys.stdin).get("runtime") or {}; print(r.get("name",""), r.get("version",""))' 2>/dev/null)
    echo "  engine: ${engine:-unknown}"
    if [ -n "${EXPECT_ENGINE:-}" ] && [[ "$engine" != "$EXPECT_ENGINE"* ]]; then
      echo "  expected $EXPECT_ENGINE; skipped"; continue
    fi
    BENCH_SAMPLES=10 python3 -u bench_lmstudio.py "$model" --only code > "$log" 2>&1
    grep -E "code [a-z_]+:" "$log" | sed 's/^/  /'
  else
    echo "  could not load $model; skipped"
  fi
done
unload_all
echo "=== code50 done $(date -u +%H:%M)"
