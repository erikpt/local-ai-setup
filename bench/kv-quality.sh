#!/usr/bin/env bash
# kv-quality.sh — does a 4-bit KV cache hurt Qwen4's quality? Two tests (2026-12-05):
#  1. KL divergence of next-token probabilities vs a 16-bit KV cache, four 32K chunks (llama-perplexity;
#     its .kld reference file is ~33 GB in /models/kld-tmp). SKIP_NEEDLE=1 runs only this part.
#  2. needle-in-a-haystack recall at ~240K (8-bit and 4-bit KV) and ~370K tokens (4-bit KV only)
set -euo pipefail
cd "$(dirname "$0")"
OUT=results/data; T=/models/kld-tmp
M=/models/qwen4-35b-a3b/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf
P=/models/src/llama.cpp/build/bin/llama-perplexity
K=${LLAMA_SWAP_KEY:?}; U=${LLAMA_SWAP_URL:-http://127.0.0.1:8081}

if [ -z "${SKIP_NEEDLE:-}" ]; then
  echo "== needle"
  python3 -u needle.py qwen4-35b-a3b-256k-kv8 240000 5
  python3 -u needle.py qwen4-35b-a3b-384k-kv4 240000 5
  python3 -u needle.py qwen4-35b-a3b-384k-kv4 370000 5
fi

echo "== KL divergence (unloading llama-swap's model first)"
# llama-perplexity needs at least 2 x ctx tokens of text: ~1M chars of this source is ~289K tokens
mkdir -p "$T"; python3 -c "import needle; open('$T/corpus.txt', 'w').write(needle.corpus(1000000))"
curl -s -H "Authorization: Bearer $K" "$U/unload" >/dev/null; sleep 5
# 32K chunks: llama-perplexity holds ctx x vocab floats per chunk (32,768 x 248,320 x 4 B = 33 GB of RAM; 128K would
# need 130 GB). 4 chunks score 65,536 tokens; the .kld reference file is ~33 GB.
common=(-m "$M" -f "$T/corpus.txt" -c 32768 -b 2048 --chunks 4 -ngl 99 -fa on -ot per_layer_token_embd=CPU)
$P "${common[@]}" -ctk f16 -ctv f16 --kl-divergence-base "$T/base-f16.kld" > "$OUT/kld-f16-base.log" 2>&1
for kv in q8_0 q4_0; do
  $P "${common[@]}" -ctk $kv -ctv $kv --kl-divergence-base "$T/base-f16.kld" --kl-divergence > "$OUT/kld-$kv.log" 2>&1
  echo "-- $kv"; sed -n '/KL divergence statistics/,$p' "$OUT/kld-$kv.log" | head -30
done
echo "== done"
