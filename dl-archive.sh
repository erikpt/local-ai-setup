#!/usr/bin/env bash
# dl-archive.sh — archive open-weight models (and the software to run them) to local disk with curl.
#
#   ./dl-archive.sh plan  [tiers...]   # sizes, licenses, what you already have, free space. Downloads nothing.
#   ./dl-archive.sh get   [tiers...]   # download (resumable; re-run after any interruption)
#   ./dl-archive.sh verify             # re-check every archived file against its SHA256SUMS
#   ./dl-archive.sh audit              # dump every chat template, flag shell/download commands and data hidden after the weights
#   ./dl-archive.sh list               # print the manifest
#
# Tiers (default = everything except xl):
#   8 12 16 24 48 96   GGUFs sized for that much VRAM (model + room for context), stock + abliterated/heretic
#   originals          full-precision source weights of the mid-size models (re-quantize, fine-tune, abliterate later)
#   frontier           ~0.5-0.8 TB flagship MoE models you can't run today but can't re-download tomorrow
#   xl                 Kimi K3.1 Pro, 1.56 TB (opt-in)
#   media              image, speech-to-text, TTS, embeddings
#   tools              source + Linux builds of llama.cpp (+ PrismML fork), Strata, llama-swap, ComfyUI, vLLM, transformers, heretic
#
# Env: DEST (default /archive/models)  HF_TOKEN (only for gated repos)  VERIFY=0 (skip sha256 after download)
#      FORCE=1 (download even if plan says the disk is too small)  REFRESH=1 (re-pin repos to their latest commit)
#
# Every repo is pinned to the commit it had on first run (.archive/info.json), files come from /resolve/<sha>/,
# LFS files are checked against Hugging Face's sha256, and each repo gets a SHA256SUMS for offline checks.
# Needs: bash, curl, jq, sha256sum, df, python3 (audit only). Run inside tmux/screen; the default set is ~5.76 TB, everything ~7.32 TB.
set -uo pipefail

DEST="${DEST:-/archive/models}"
HF="${HF_ENDPOINT:-https://huggingface.co}"
VERIFY="${VERIFY:-1}"
DEFAULT_TIERS="8 12 16 24 48 96 originals frontier media tools"
ALL_TIERS="$DEFAULT_TIERS xl"

# tier  repo  files...
#   *        every file in the repo
#   TOP      top-level files only
#   dir/     everything under dir/
#   name     that exact file
# Small top-level metadata (README, LICENSE, *.json, chat templates, tokenizers) is always added.
# Sizes are from the Hugging Face API, re-checked 2026-11-30.
MANIFEST=$(cat <<'EOF'
# ── 8 GB ──────────────────────────────────────────────────────────────────────────────── ~125 GB
8   unsloth/gemma-4-E4B-it-GGUF                    gemma-4-E4B-it-Q5_K_M.gguf mmproj-F16.gguf               #  6.3
8   mradermacher/Huihui-gemma-4-E4B-it-abliterated-GGUF  Huihui-gemma-4-E4B-it-abliterated.Q5_K_M.gguf Huihui-gemma-4-E4B-it-abliterated.mmproj-Q8_0.gguf  # 6.2 abliterated
8   ibm-granite/granite-4.2-8b-GGUF                granite-4.2-8b-Q5_K_M.gguf                                #  6.2
8   mradermacher/Granite-4.2-8B-Surgical-Abliterated-GGUF  Granite-4.2-8B-Surgical-Abliterated.Q5_K_M.gguf   #  6.2 abliterated
8   unsloth/NVIDIA-Nemotron-3.5-Bolt-E4B-GGUF      NVIDIA-Nemotron-3.5-Bolt-E4B-UD-Q4_K_XL.gguf mmproj-F16.gguf  #  5.9
8   grumd0/Nemotron-3.5-Bolt-E4B-Heretic-GGUF      Nemotron-3.5-Bolt-E4B-Heretic-UD-Q4_K_XL.gguf mmproj-Nemotron-3.5-Bolt-E4B-Heretic-BF16.gguf  # 5.9 heretic
# Dory 1.0 4B: NVIDIA research model (looped layers, NVFP4-native). Needs the Dory llama.cpp fork (tools) until PR #30306 merges.
8   nvidia/NVIDIA-Nemotron-Labs-Dory1.0-4B-GGUF    *                                                         #  3.6 OpenMDW
# PrismML Bonsai: ternary (1.6-2 bit) models. A 27B in 6-8 GB. PTQ1_0/PQ2_0 need the PrismML llama.cpp fork (tools tier);
# Q2_0 runs on stock llama.cpp b11556+ (older builds load it silently and output garbage). Whole repos: every format.
8   prism-ml/Ternary-Bonsai-2.5-27B-GGUF           *                                                         # 44.1 Bonsai 2.5 27B (Nov 24), Apache-2.0
8   OS-Software/Ternary-Bonsai-2.5-27B-Uncensored-Heretic-GGUF  *                                            # 43.6 heretic, includes LoRA
#8  prism-ml/Ternary-Bonsai-2-9B-gguf              *                                                         # 12.4 Bonsai 2 9B

# ── 12 GB ─────────────────────────────────────────────────────────────────────────────── ~37 GB
12  unsloth/gemma-4-12b-it-GGUF                    gemma-4-12b-it-Q6_K.gguf mmproj-F16.gguf MTP/mtp-gemma-4-12b-it-Q8_0.gguf  # 10.2
12  mradermacher/gemma-4-12B-it-uncensored-heretic-GGUF  gemma-4-12B-it-uncensored-heretic.Q6_K.gguf gemma-4-12B-it-uncensored-heretic.mmproj-f16.gguf  # 9.8 heretic
12  ornith-ai/Ornith-1.5-9B-GGUF                 Ornith-1.5-9B-Q6_K.gguf mmproj-Ornith-1.5-9B-BF16.gguf      #  8.4 MIT, Aug 2026, Qwen3.5 arch
12  mradermacher/Huihui-Ornith-1.5-9B-abliterated-GGUF  Huihui-Ornith-1.5-9B-abliterated.Q6_K.gguf Huihui-Ornith-1.5-9B-abliterated.mmproj-f16.gguf  # 8.2 abliterated
#12 unsloth/NVIDIA-Nemotron-3.5-Bolt-E4B-GGUF      NVIDIA-Nemotron-3.5-Bolt-E4B-UD-Q6_K_XL.gguf             #  7.2
#12 grumd0/Nemotron-3.5-Bolt-E4B-Heretic-GGUF      Nemotron-3.5-Bolt-E4B-Heretic-Q8_0.gguf                  #  7.9 heretic

# ── 16 GB ─────────────────────────────────────────────────────────────────────────────── ~72 GB
16  ggml-org/gpt-oss-20b-GGUF                      gpt-oss-20b-MXFP4.gguf eagle3-gpt-oss-20b-Q8_0.gguf      # 13.0
#16 bartowski/p-e-w_gpt-oss-20b-heretic-GGUF       p-e-w_gpt-oss-20b-heretic-MXFP4_MOE.gguf                 # 12.1 heretic (superseded by ARA v3)
16  mradermacher/gpt-oss-20b-heretic-ara-v3-GGUF  gpt-oss-20b-heretic-ara-v3.MXFP4_MOE.gguf                # 12.1 heretic ARA (Heretic author's own model)
16  google/gemma-4-26B-A4B-it-qat-q4_0-gguf       gemma-4-26B_q4_0-it.gguf gemma-4-26B-it-mmproj.gguf      # 15.5 MoE, 4B active
16  llmfan46/gemma-4-26B-A4B-it-ultra-uncensored-heretic-GGUF  gemma-4-26B-A4B-it-ultra-uncensored-heretic-Q4_K_S.gguf gemma-4-26B-A4B-it-mmproj-BF16.gguf  # 16.5 heretic
16  unsloth/LFM2.5-24B-A2B-GGUF                    LFM2.5-24B-A2B-UD-Q4_K_XL.gguf                           # 14.8 Liquid AI, MoE 2B active, LFM 1.0 license
#16  unsloth/Qwen3.8-27B-GGUF                       Qwen3.8-27B-UD-Q3_K_XL.gguf mmproj-F16.gguf              # 14.0  (off: Q3 of a dense 27B loses too much)
#16  huihui-ai/Huihui-Qwen3.8-27B-abliterated-GGUF  Huihui-Qwen3.8-27B-abliterated-UD-Q3_K_XL.gguf           # 13.3 abliterated  (off: Q3 of a dense 27B loses too much)

# ── 24 GB ────────────────────────────────────────────────────────────────────────────── ~504 GB
24  unsloth/Qwen3.8-27B-GGUF                       Qwen3.8-27B-UD-Q5_K_M.gguf                                # 19.8
#24  huihui-ai/Huihui-Qwen3.8-27B-abliterated-GGUF  Huihui-Qwen3.8-27B-abliterated-UD-Q4_K_XL.gguf           # 17.3 abliterated  (off: heretic ARA + Turnstone cover it)
24  mradermacher/Qwen3.8-27B-heretic-ara-GGUF     Qwen3.8-27B-heretic-ara.Q5_K_M.gguf Qwen3.8-27B-heretic-ara.mmproj-f16.gguf  # 20.4 heretic ARA
24  mradermacher/turnstone-lambda-671.2-bf16-GGUF  turnstone-lambda-671.2-bf16.Q5_K_M.gguf turnstone-lambda-671.2-bf16.mmproj-f16.gguf  # 20.5 Turnstone Lambda (Qwen3.8-27B RL fine-tune, fewer refusals)
24  unsloth/Muse-Glimmer-30B-GGUF                  Muse-Glimmer-30B-UD-Q5_K_M.gguf mmproj-Muse-Glimmer-30B-Q8_0.gguf  # 21.1
24  0bserverx/Muse-Glimmer-30B-Heretic-Uncensored-GGUF  Muse-Glimmer-30B-Heretic-Q5_K_M.gguf                  # 19.8 heretic
#24  The-freezer/Muse-Glimmer-30B-Abliterated-GGUF  Muse-Glimmer-30B-Abliterated-Q5_K_M.gguf                  # 19.8 abliterated  (off: broken Python in bench/)
24  google/gemma-4-31B-it-qat-q4_0-gguf            gemma-4-31B_q4_0-it.gguf gemma-4-31B-it-mmproj.gguf       # 18.8
24  llmfan46/gemma-4-31B-it-uncensored-heretic-v2-GGUF  gemma-4-31B-it-uncensored-heretic-v2-Q4_K_M.gguf gemma-4-31B-it-uncensored-heretic-v2-mmproj-BF16.gguf  # 19.8 heretic v2; bench/ 2026-12-02: 15/15 coding, 0/10 refused
24  mradermacher/gemma-4-31B-it-ARA-heretic-GGUF  gemma-4-31B-it-ARA-heretic.Q4_K_M.gguf gemma-4-31B-it-ARA-heretic.mmproj-f16.gguf  # 19.7 heretic ARA
24  ornith-ai/Ornith-1.5-35B-A3B-GGUF             Ornith-1.5-35B-Q4_K_M.gguf mmproj-Ornith-1.5-35B-BF16.gguf  # 22.6 MIT, Aug 2026, MoE 3B active (replaces Qwen3.6-35B-A3B)
24  mradermacher/Huihui-Ornith-1.5-35B-A3B-abliterated-GGUF  Huihui-Ornith-1.5-35B-A3B-abliterated.Q4_K_M.gguf Huihui-Ornith-1.5-35B-A3B-abliterated.mmproj-f16.gguf  # 22.5 abliterated
24  unsloth/GLM-4.7-Flash-GGUF                     GLM-4.7-Flash-UD-Q4_K_XL.gguf                             # 17.5 MIT
24  mradermacher/GLM-4.7-Flash-heretic-i1-GGUF     GLM-4.7-Flash-heretic.i1-Q4_K_M.gguf                      # 18.1 heretic
#24  mradermacher/Huihui-GLM-4.7-Flash-abliterated-GGUF  Huihui-GLM-4.7-Flash-abliterated.Q4_K_M.gguf         # 18.1 abliterated  (off: one uncensored GLM is enough)
# Strata (tools tier) runs Qwen3.8-Flash-Next (125B MoE) on 24 GB VRAM + 64 GB RAM: experts in RAM, 2nd shard stays on SSD.
24  ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-GGUF   IQ3_S/ mmproj-Qwen3.8-Flash-Next-BF16.gguf                # 84.5 Strata's default provider, best quality size
24  alesha-pro/Qwen3.8-Flash-Next-abliterated-GSQ-RCO-Strata-GGUF  IQ3_S/                                   # 83.6 abliterated
24  unsloth/Qwen3.8-Flash-Next-GGUF                MTP/mtp-Qwen3.8-Flash-Next-Q8_0.gguf                      #  4.1 MTP drafter (speculative decoding) for Flash-Next
#24  unsloth/Ornith-1.5-122B-GGUF                   Ornith-1.5-122B-UD-IQ3_XXS.gguf mmproj-BF16.gguf          # 50.4 MIT, 122B MoE, experts in RAM (24 GB + 64 GB RAM)  (off: IQ3_XXS too low; Q4_K_M is in the 96 GB tier)
24  unsloth/Inkling-2-Mini-GGUF                    Inkling-2-Mini-UD-Q4_K_XL.gguf mmproj-BF16.gguf           # 18.2 Thinking Machines, Nov 2026, 26B MoE 3.4B active, Apache-2.0
24  AtomicChat/Inkling-2-Mini-Uncensored-GGUF      Inkling-2-Mini-Uncensored-AD-Q6_K.gguf mmproj-Inkling-2-Mini-Uncensored-BF16.gguf  # 24.4 uncensored
24  nvidia/NVIDIA-Nemotron-3.5-Bolt-74B-A9B-24GB-GGUF  *                                                     # 23.7 NVIDIA's own 24 GB build
24  nvidia/NVIDIA-Nemotron-3.5-Bolt-74B-A9B-24GB-LiLiCorr-GGUF  *                                              #  0.9 speculative-decoding drafter for the 24 GB Bolt
24  BoldingBuilds/NVIDIA-Nemotron-3.5-Bolt-74B-A9B-Abliterated-24GB-GGUF  *                                  # 23.7 abliterated

# ── 48 GB ────────────────────────────────────────────────────────────────────────────── ~526 GB
48  unsloth/Qwen3.8-27B-GGUF                       Qwen3.8-27B-Q8_0.gguf                                     # 29.0
#48  huihui-ai/Huihui-Qwen3.8-27B-abliterated-GGUF  Huihui-Qwen3.8-27B-abliterated-Q8_0.gguf                  # 29.0 abliterated  (off: heretic ARA + Turnstone cover it)
48  mradermacher/Qwen3.8-27B-heretic-ara-GGUF     Qwen3.8-27B-heretic-ara.Q8_0.gguf                         # 29.0 heretic ARA
48  mradermacher/turnstone-lambda-671.2-bf16-GGUF  turnstone-lambda-671.2-bf16.Q8_0.gguf                   # 29.0 Turnstone Lambda
48  unsloth/gemma-4-31B-it-GGUF                    gemma-4-31B-it-Q8_0.gguf mmproj-F16.gguf MTP/mtp-gemma-4-31B-it-Q8_0.gguf  # 34.2
48  llmfan46/gemma-4-31B-it-uncensored-heretic-v2-GGUF  gemma-4-31B-it-uncensored-heretic-v2-Q8_0.gguf             # 32.6 heretic v2
48  mradermacher/gemma-4-31B-it-ARA-heretic-GGUF  gemma-4-31B-it-ARA-heretic.Q8_0.gguf                      # 32.6 heretic ARA
48  unsloth/Muse-Glimmer-30B-GGUF                  Muse-Glimmer-30B-Q8_0.gguf                                # 29.6
48  0bserverx/Muse-Glimmer-30B-Heretic-Uncensored-GGUF  Muse-Glimmer-30B-Heretic-Q8_0.gguf                     # 29.6 heretic (15/15 coding in bench/)
#48  The-freezer/Muse-Glimmer-30B-Abliterated-GGUF  Muse-Glimmer-30B-Abliterated-Q8_0.gguf                    # 29.6 abliterated  (off: broken Python in bench/)
48  ornith-ai/Ornith-1.5-35B-A3B-GGUF             Ornith-1.5-35B-Q8_0.gguf mmproj-Ornith-1.5-35B-BF16.gguf    # 38.7 MIT, replaces Qwen3.6-35B-A3B
48  mradermacher/Huihui-Ornith-1.5-35B-A3B-abliterated-GGUF  Huihui-Ornith-1.5-35B-A3B-abliterated.Q8_0.gguf Huihui-Ornith-1.5-35B-A3B-abliterated.mmproj-f16.gguf  # 38.6 abliterated
48  unsloth/GLM-4.7-Flash-GGUF                     GLM-4.7-Flash-Q8_0.gguf                                   # 31.8 MIT
48  mradermacher/GLM-4.7-Flash-heretic-GGUF        GLM-4.7-Flash-heretic.Q8_0.gguf                           # 31.8 heretic
#48  mradermacher/Huihui-GLM-4.7-Flash-abliterated-GGUF  Huihui-GLM-4.7-Flash-abliterated.Q8_0.gguf           # 31.8 abliterated  (off: one uncensored GLM is enough)
48  bartowski/moonshotai_Kimi-Linear-48B-A3B-Instruct-GGUF  moonshotai_Kimi-Linear-48B-A3B-Instruct-Q5_K_M.gguf  # 35.0 MIT, linear attention (small KV cache)
48  mradermacher/Huihui-Kimi-Linear-48B-A3B-Instruct-abliterated-GGUF  Huihui-Kimi-Linear-48B-A3B-Instruct-abliterated.Q5_K_M.gguf  # 34.8 abliterated
48  ggml-org/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF  NVIDIA-Nemotron-3.5-Lightning-30B-A3B-Q8_0.gguf mtp-NVIDIA-Nemotron-3.5-Lightning-30B-A3B-Q8_0.gguf  # 35.6
48  mlasli/Nemotron-3.5-Lightning-30B-A3B-Heretic-Uncensored-Q8_0-GGUF  *                                     # 33.5 heretic
#48  mradermacher/ThinkingCap-Nemotron-3.5-Lightning-30B-A3B-abliterated-i1-GGUF  ThinkingCap-Nemotron-3.5-Lightning-30B-A3B-abliterated.i1-Q6_K.gguf  # 34.9 abliterated  (off: one uncensored Lightning is enough)

# ── 96 GB ────────────────────────────────────────────────────────────────────────────── ~668 GB
96  ggml-org/gpt-oss-120b-GGUF                     gpt-oss-120b-MXFP4.gguf                                   # 63.3
96  bartowski/kldzj_gpt-oss-120b-heretic-v2-GGUF   kldzj_gpt-oss-120b-heretic-v2-MXFP4_MOE/                  # 63.3 heretic
96  unsloth/NVIDIA-Nemotron-3.5-Super-VL-120B-A12B-GGUF  UD-Q4_K_XL/ mmproj-BF16.gguf                         # 88.5 hybrid Mamba, small KV cache
96  spiritfather/NVIDIA-Nemotron-3.5-Super-VL-120B-A12B-heretic-ara-i1-GGUF  i1-IQ4_XS/                       # 66.2 heretic
96  unsloth/NVIDIA-Nemotron-3.5-Bolt-74B-A9B-GGUF  Q8_0/ mmproj-BF16.gguf                                   # 80.4
96  unsloth/Mistral-Small-4-119B-2603-GGUF         UD-IQ4_XS/ mmproj-F16.gguf                                # 59.0
96  Rioky/Mistral-Small-4-119B-2603-heretic-i1-gguf  Mistral-Small-4-119B-2603-heretic-i1-IQ4_XS.gguf Mistral-Small-4-119B-2603-heretic-i1-mmproj-F16.gguf  # 65.0 heretic
#96  unsloth/Qwen3.8-Flash-Next-GGUF                UD-Q3_K_XL/ mmproj-F16.gguf MTP/mtp-Qwen3.8-Flash-Next-Q4_K_M.gguf  # 93.1 MoE, offload some experts  (off: ISTA IQ3_S in 24 is smaller and matches BF16)
#96  huihui-ai/Huihui-Qwen3.8-Flash-Next-abliterated-v2-GGUF  unsloth-UD-IQ4_XS/                               # 93.6 abliterated, offload some experts  (off: alesha-pro IQ3_S in 24 runs on 24 GB + 64 GB RAM)
96  bartowski/moonshotai_Kimi-Linear-48B-A3B-Instruct-GGUF  moonshotai_Kimi-Linear-48B-A3B-Instruct-Q8_0/      # 52.1
96  mradermacher/Huihui-Kimi-Linear-48B-A3B-Instruct-abliterated-GGUF  Huihui-Kimi-Linear-48B-A3B-Instruct-abliterated.Q8_0.gguf  # 52.2 abliterated
96  ornith-ai/Ornith-1.5-122B-GGUF                Ornith-1.5-122B-Q4_K_M.gguf mmproj-Ornith-1.5-122B-BF16.gguf  # 76.7 MIT, Oct 2026, MoE
#96 dealignai/Ornith-1.5-122B-UNCENSORED-GGUF     Ornith-1.5-122B-Q4_K_M-UNCENSORED.gguf                    # 79.3 off until benchmarked (method undocumented)

# ── originals: full-precision source weights ────────────────────────────────────────── ~1.13 TB
originals  Qwen/Qwen3.8-27B                        *                                                         #  55.5 Apache-2.0
originals  google/gemma-4-31B-it                   *                                                         #  62.5 Apache-2.0
originals  meta-models/Muse-Glimmer-30B            *                                                         #  59.5 Apache-2.0
originals  openai/gpt-oss-120b                     TOP                                                       #  65.2 Apache-2.0 (skips duplicate original/ and metal/)
originals  Qwen/Qwen3.8-Flash-Next-FP8             *                                                         # 185.5 Qwen license
originals  nvidia/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-BF16  *                                              #  65.8 OpenMDW
originals  nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-BF16  *                                                         #  16.0 OpenMDW
originals  nvidia/NVIDIA-Nemotron-Labs-Dory1.0-4B-BF16  *                                                      #   7.9 OpenMDW
#originals nvidia/NVIDIA-Nemotron-3.5-Bolt-74B-A9B-BF16  *                                                     # 149.7 off: GGUFs kept, space on the 7 TB LUN
originals  nvidia/NVIDIA-Nemotron-3.5-Super-VL-120B-A12B-NVFP4  *                                            #  75.0 OpenMDW (BF16 is 248.9)
originals  nvidia/NVIDIA-Nemotron-3.5-Transcribe-30B-A4B  *                                                 #  67.5 OpenMDW speech-to-text (FP8 build is 34.6)
originals  p-e-w/gpt-oss-20b-heretic-ara-v4            *                                                     #  13.8 Heretic author's reference ARA model
originals  p-e-w/gemma-4-E4B-it-heretic                *                                                     #  15.9 includes reproduce/ (config + prompts to rerun Heretic)
originals  zai-org/GLM-4.7-Flash                       *                                                     #  62.4 MIT
originals  moonshotai/Kimi-Linear-48B-A3B-Instruct     *                                                     #  98.2 MIT
originals  ornith-ai/Ornith-1.5-9B                  *                                                         #  19.3 MIT
originals  ornith-ai/Ornith-1.5-35B-A3B             *                                                         #  71.9 MIT
originals  ornith-ai/Ornith-1.5-122B-FP8            *                                                         # 132.9 MIT (BF16 is 250.1)
originals  google/gemma-4-26B-A4B-it                *                                                         #  51.6 Apache-2.0

# ── frontier: flagship models, native precision ─────────────────────────────────────── ~2.58 TB
frontier   deepseek-ai/DeepSeek-V4.1-Flash-1017    *                                                         # 510.3 MIT
frontier   zai-org/GLM-5.3                         *                                                         # 755.6 custom license
frontier   nvidia/NVIDIA-Nemotron-3-Ultra-550B-A55B-NVFP4  *                                                 # 352.3 OpenMDW
#frontier  nvidia/NVIDIA-Nemotron-3-Ultra-550B-A55B-BF16  *                                                  # 1121.0
frontier  zai-org/GLM-5.3-Flash                   *                                                         # 328.3 MIT
# Amazon Ergo (Dec 1 2026): 1.1T MoE, 55B active, coding/agents. vLLM/SGLang today; llama.cpp support is PR #33485 (open).
frontier   Amazon-FMR/Ergo                         *                                                         # 626.0 MXFP4 as released, Amazon Ergo Open-Weights License
#frontier  mrfakename/Ergo-Abliterated             *                                                         # 626.0 abliterated (MMLU 84.7 -> 81.7)
#frontier  MiniMaxAI/MiniMax-M3.1-Flash            *                                                         # 252.4
#frontier  deepseek-ai/DeepSeek-V4-Pro-0813        *                                                         # 892.7 MIT
#frontier  moonshotai/Kimi-K2.7-Code               *                                                         # 595.2 modified MIT, coding model
#frontier  MiniMaxAI/MiniMax-M3                    *                                                         # 854.2
#frontier  mistralai/Mistral-Large-4-1T-A52B       *                                                         # 1060.6

# ── xl (opt-in) ────────────────────────────────────────────────────────────────────────
xl         moonshotai/Kimi-K3.1-Pro                *                                                         # 1561.3 top open-weight model, Nov 2026
#xl        meta-models/Muse-Spark-Open-816B-A42B   *                                                         # 1644.3 gated: accept terms + HF_TOKEN
#xl        Qwen/Qwen3.8-2.4T-A95B-FP8              *                                                         # 2496.1

# ── media ─────────────────────────────────────────────────────────────────────────────── ~125 GB
media      Qwen/Qwen-Image-2.1                     *                                                         # 33.1 text-to-image + editing
media      Comfy-Org/Flux-2-Klein-4B               split_files/diffusion_models/flux-2-klein-4b.safetensors split_files/text_encoders/qwen_3_4b.safetensors split_files/vae/flux2-vae.safetensors  # 16.0 image (what dl-comfy-models.sh uses)
media      Comfy-Org/Wan-2.2                       split_files/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors split_files/vae/wan2.2_vae.safetensors  # 18.0 video (what dl-comfy-models.sh uses)
media      ResembleAI/chatterbox                   *                                                         # 13.8 TTS / voice cloning (MIT)
media      Qwen/Qwen3-ASR-1.7B-hf                  *                                                         #  4.0 speech-to-text
media      openai/whisper-large-v3-turbo           model.safetensors                                         #  1.6 speech-to-text (MIT)
media      google/embeddinggemma-2                 *                                                         #  1.5 embeddings for RAG
media      AtomicChat/NVIDIA-Nemotron-3.5-Transcribe-30B-A4B-GGUF  NVIDIA-Nemotron-3.5-Transcribe-30B-A4B-AD-IQ4_NL.gguf NVIDIA-Nemotron-3.5-Transcribe-30B-A4B-Encoder-F16.gguf  # 21.2 speech-to-text, fits 24 GB
media      nvidia/nemotron-3.5-asr-streaming-0.6b   *                                                         #   5.6 streaming speech recognition (NeMo)
media      nvidia/Nemotron-3-Diarization            *                                                         #   0.7 who-spoke-when, pairs with Transcribe/ASR
media      nvidia/Nemotron-3.5-Parse                *                                                         #   2.7 document pages -> structured text
media      nvidia/Nemotron-3.5-Embed-1B-BF16        *                                                         #   3.1 retrieval embeddings (text + images)
media      nvidia/Nemotron-3.5-Rerank-1B-BF16       *                                                         #   3.1 reranker

# ── tools: gh:owner/repo  [regex for Linux release assets] ───────────────────────────── ~7 GB
tools      gh:ggml-org/llama.cpp                   (ubuntu|linux).*(x64|amd64)
tools      gh:mostlygeek/llama-swap                linux_amd64
tools      gh:Comfy-Org/ComfyUI
tools      gh:vllm-project/vllm
tools      gh:sgl-project/sglang                   # Ergo day-one engine (with vLLM)
tools      gh:resemble-ai/chatterbox               # TTS code (weights are in media)
tools      gh:NVIDIA-NeMo/Speech                   # NeMo: runs Nemotron ASR streaming + Diarization
tools      gh:huggingface/transformers
tools      gh:p-e-w/heretic
tools      gh:RaymondHuang210129/llama.cpp-adaptive-kv-streaming
tools      gh:PrismML-Eng/llama.cpp                linux-cuda-.*-x64|ubuntu-x64\.tar
tools      gh:PrismML-Eng/Bonsai-demo
tools      gh:Niko1221/Strata                      linux-x86_64(\.AppImage|\.tar\.gz)$|linux-x86_64-cuda|^install\.sh$|^SHA256SUMS|^install-manifest
tools      gh:brianchmielNV/llama.cpp@98a74c97ea09ac72f6ceda1559808fc0a2f447ce   # Dory support (commit from NVIDIA's Dory card)
EOF
)

# ─────────────────────────────────────────────────────────────────────────────────────────
B=$'\e[1m' D=$'\e[2m' R=$'\e[31m' G=$'\e[32m' Y=$'\e[33m' N=$'\e[0m'
[[ -t 1 ]] || B= D= R= G= Y= N=
log()  { printf '%s\n' "$*"; }
warn() { printf '%s\n' "${Y}warn:${N} $*" >&2; }
die()  { printf '%s\n' "${R}error:${N} $*" >&2; exit 1; }
gb()   { awk -v b="${1:-0}" 'BEGIN{printf "%.1f", b/1e9}'; }

for c in curl jq sha256sum df awk; do command -v "$c" >/dev/null || die "missing dependency: $c"; done

AUTH=(); [[ -n "${HF_TOKEN:-}" ]] && AUTH=(-H "Authorization: Bearer $HF_TOKEN")
CURL=(curl -fsSL --retry 8 --retry-all-errors --retry-delay 5 --connect-timeout 30)
FAILED=()

# entries for the chosen tiers, as "tier<TAB>repo<TAB>spec spec ..."
entries() {
  local want=" $* "
  sed -e 's/#.*//' <<<"$MANIFEST" | awk -v want="$want" 'NF>=2 && index(want," "$1" ") {
      t=$1; r=$2; $1=$2=""; sub(/^ +/,""); print t "\t" r "\t" $0 }'
}

# Pinned repo metadata (sha + file list), cached in the repo's .archive/info.json once fetched.
repo_info() {
  local repo=$1 cache="$DEST/hf/$1/.archive/info.json"
  if [[ -s "$cache" && -z "${REFRESH:-}" ]]; then cat "$cache"; return; fi
  "${CURL[@]}" "${AUTH[@]}" "$HF/api/models/$repo?blobs=true"
}

# Selected files: path<TAB>size<TAB>sha256-or-dash
select_files() {
  local specs_json; specs_json=$(jq -cn --arg s "$1" '$s | split(" ") | map(select(length>0))')
  jq -r --argjson specs "$specs_json" '
    def picked($f): any($specs[]; . as $s |
         $s == "*"
      or ($s == "TOP" and ($f | contains("/") | not))
      or (($s | endswith("/")) and ($f | startswith($s)))
      or $f == $s);
    def meta: (.rfilename | contains("/") | not) and ((.size // 0) < 100000000)
      and (.rfilename | test("\\.(json|md|txt|jinja|model|py|tiktoken)$|^(LICENSE|USAGE_POLICY|NOTICE)"));
    .siblings[] | select(.rfilename != ".gitattributes") | select(picked(.rfilename) or meta)
    | [.rfilename, (.lfs.size // .size // 0), (.lfs.sha256 // "-")] | @tsv'
}

have_bytes() {  # bytes already complete on disk for a file list on stdin
  local base=$1 total=0 p s _
  while IFS=$'\t' read -r p s _; do
    [[ -f "$base/$p" && $(stat -c %s "$base/$p") == "$s" ]] && total=$((total + s))
  done; echo "$total"
}

avail_bytes() {
  local d=$DEST; while [[ ! -d "$d" ]]; do d=$(dirname "$d"); done
  df -B1 --output=avail "$d" | tail -1 | tr -d ' '
}

# ── plan ─────────────────────────────────────────────────────────────────────────────────
cmd_plan() {
  local tiers=("$@") need=0 have=0 tier repo specs info files sz hv lic gated
  printf "${B}%-9s %9s %9s  %-14s %s${N}\n" tier "size GB" "have GB" license repo
  while IFS=$'\t' read -r tier repo specs; do
    if [[ $repo == gh:* ]]; then printf "%-9s %9s %9s  %-14s %s\n" "$tier" "~0.3" "" "" "${repo#gh:} (source + builds)"; continue; fi
    if ! info=$(repo_info "$repo"); then warn "$repo: API lookup failed (renamed, removed, or gated?)"; continue; fi
    files=$(select_files "$specs" <<<"$info")
    sz=$(awk -F'\t' '{s+=$2} END{print s+0}' <<<"$files")
    hv=$(have_bytes "$DEST/hf/$repo" <<<"$files")
    lic=$(jq -r '.cardData.license // "?"' <<<"$info"); gated=$(jq -r '.gated // false' <<<"$info")
    [[ $gated != false ]] && lic="$lic ${Y}GATED${N}"
    need=$((need + sz)); have=$((have + hv))
    printf "%-9s %9s %9s  %-14s %s\n" "$tier" "$(gb "$sz")" "$(gb "$hv")" "$lic" "$repo"
    [[ $sz == 0 ]] && warn "$repo: nothing matched '$specs' (files renamed upstream?)"
  done < <(entries "${tiers[@]}")
  local todo=$((need - have)) free; free=$(avail_bytes)
  log ""
  log "${B}total $(gb "$need") GB${N}   already have $(gb "$have") GB   still to fetch $(gb "$todo") GB   free at $DEST: $(gb "$free") GB"
  PLAN_TODO=$todo PLAN_FREE=$free
  (( todo > free )) && warn "not enough free space for this selection"
  return 0
}

# ── get ──────────────────────────────────────────────────────────────────────────────────
fetch_file() {  # repo sha path size sha256
  local repo=$1 sha=$2 path=$3 size=$4 sum=$5 dst="$DEST/hf/$1/$3"
  if [[ -f "$dst" && $(stat -c %s "$dst") == "$size" ]]; then return 0; fi
  mkdir -p "$(dirname "$dst")"
  local part="$dst.part" cur=0
  [[ -f "$part" ]] && cur=$(stat -c %s "$part")
  if (( cur > size )); then rm -f "$part"; cur=0; fi
  log "  ${D}$(gb "$size") GB${N}  $path"
  if (( cur < size )) || (( size == 0 )); then
    curl -fL -C - --retry 20 --retry-all-errors --retry-delay 15 --connect-timeout 30 \
         --speed-limit 102400 --speed-time 120 "$( ((size > 100000000)) && echo -# || echo -s)" "${AUTH[@]}" \
         -o "$part" "$HF/$repo/resolve/$sha/$path" || { FAILED+=("$repo/$path (download)"); return 1; }
  fi
  if [[ $(stat -c %s "$part") != "$size" ]]; then FAILED+=("$repo/$path (size)"); return 1; fi
  if [[ $VERIFY == 1 && $sum != - ]]; then
    if [[ $(sha256sum "$part" | cut -d' ' -f1) != "$sum" ]]; then
      rm -f "$part"; FAILED+=("$repo/$path (sha256 mismatch, deleted; run get again)"); return 1
    fi
  fi
  mv -f "$part" "$dst"
}

get_repo() {  # repo specs
  local repo=$1 specs=$2 info sha files base="$DEST/hf/$1"
  if ! info=$(repo_info "$repo"); then FAILED+=("$repo (API lookup failed)"); return; fi
  if [[ $(jq -r '.gated // false' <<<"$info") != false && -z "${HF_TOKEN:-}" ]]; then
    warn "$repo is gated: accept its terms on huggingface.co and set HF_TOKEN. Skipping."; FAILED+=("$repo (gated)"); return
  fi
  sha=$(jq -r .sha <<<"$info")
  mkdir -p "$base/.archive"
  [[ -s "$base/.archive/info.json" && -z "${REFRESH:-}" ]] || printf '%s\n' "$info" > "$base/.archive/info.json"
  files=$(select_files "$specs" <<<"$info")
  log "${B}$repo${N} ${D}@ ${sha:0:12}${N}"
  local p s h
  while IFS=$'\t' read -r p s h; do fetch_file "$repo" "$sha" "$p" "$s" "$h"; done <<<"$files"
  # SHA256SUMS: upstream hashes for LFS files, locally computed for small git files
  local sums="$base/SHA256SUMS" tmp; tmp=$(mktemp)
  [[ -f "$sums" ]] && cat "$sums" > "$tmp"
  while IFS=$'\t' read -r p s h; do
    [[ -f "$base/$p" ]] || continue
    grep -qF "  $p" "$tmp" 2>/dev/null && continue
    [[ $h == - ]] && h=$(sha256sum "$base/$p" | cut -d' ' -f1)
    printf '%s  %s\n' "$h" "$p" >> "$tmp"
  done <<<"$files"
  sort -k2 -u "$tmp" > "$sums"; rm -f "$tmp"
  printf '%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "$sha" "$specs" >> "$base/.archive/history.tsv"
}

get_tool() {  # gh:owner/repo[@commit-or-tag] [asset-regex]
  local spec=${1#gh:} r ref= rx=${2:-} out meta tag branch
  r=${spec%%@*}; [[ $spec == *@* ]] && ref=${spec#*@}
  out="$DEST/tools/$r"
  mkdir -p "$out"
  log "${B}github.com/$r${N}${ref:+ @ $ref}"
  meta=$("${CURL[@]}" "https://api.github.com/repos/$r") || { FAILED+=("$r (GitHub API)"); return; }
  branch=$(jq -r .default_branch <<<"$meta")
  printf '%s\n' "$meta" > "$out/repo.json"
  if [[ -n $ref ]]; then  # pinned: only that snapshot (a commit never changes, so skip it once present)
    [[ -f "$out/$ref.tar.gz" ]] || "${CURL[@]}" -o "$out/$ref.tar.gz" "https://github.com/$r/archive/$ref.tar.gz" \
      || FAILED+=("$r@$ref (source tarball)")
    return 0
  fi
  local stamp; stamp=$(date -u +%Y%m%d)
  [[ -f "$out/${branch//\//_}-$stamp.tar.gz" ]] ||
    "${CURL[@]}" -o "$out/${branch//\//_}-$stamp.tar.gz" "https://github.com/$r/archive/refs/heads/$branch.tar.gz" \
    || FAILED+=("$r (branch tarball)")
  local rel; rel=$("${CURL[@]}" "https://api.github.com/repos/$r/releases/latest" 2>/dev/null) || return 0
  tag=$(jq -r .tag_name <<<"$rel"); [[ $tag == null ]] && return 0
  printf '%s\n' "$rel" > "$out/release-$tag.json"
  [[ -f "$out/$tag.tar.gz" ]] || "${CURL[@]}" -o "$out/$tag.tar.gz" "https://github.com/$r/archive/refs/tags/$tag.tar.gz" \
    || FAILED+=("$r $tag (source tarball)")
  [[ -z $rx ]] && return 0
  local name url
  while IFS=$'\t' read -r name url; do
    [[ -f "$out/$name" ]] && continue
    log "  $name"; "${CURL[@]}" -o "$out/$name" "$url" || FAILED+=("$r $name")
  done < <(jq -r --arg rx "$rx" '.assets[] | select(.name | test($rx)) | [.name, .browser_download_url] | @tsv' <<<"$rel")
}

cmd_get() {
  cmd_plan "$@"
  if (( PLAN_TODO > PLAN_FREE )) && [[ -z "${FORCE:-}" ]]; then die "not enough space (set FORCE=1 to try anyway, or pick fewer tiers)"; fi
  mkdir -p "$DEST" || die "cannot create $DEST"
  log ""
  local tier repo specs
  while IFS=$'\t' read -r tier repo specs; do
    if [[ $repo == gh:* ]]; then get_tool "$repo" "$specs"; else get_repo "$repo" "$specs"; fi
  done < <(entries "$@")
  sed -e 's/#.*//' <<<"$MANIFEST" > "$DEST/MANIFEST.used" 2>/dev/null
  log ""
  if ((${#FAILED[@]})); then
    log "${R}${#FAILED[@]} problem(s):${N}"; printf '  %s\n' "${FAILED[@]}"; log "Re-run the same command to retry; finished files are skipped."; exit 1
  fi
  log ""; cmd_audit || exit 1
  log "${G}done.${N} Check later with: $0 verify && $0 audit"
}

cmd_verify() {  # bad files are deleted: `get` skips files of the right size, so it would never replace them
  local bad=0 f dir out line p
  while IFS= read -r -d '' f; do
    dir=$(dirname "$f"); log "${B}$dir${N}"
    out=$(cd "$dir" && sha256sum -c --quiet SHA256SUMS 2>&1) && continue
    bad=$((bad + 1)); printf '%s\n' "$out"
    while IFS= read -r line; do
      [[ $line == *": FAILED" ]] || continue
      p=${line%: FAILED}
      [[ -f "$dir/$p" ]] && rm -f "$dir/$p" && warn "  deleted $p; the next get re-downloads it"
    done <<<"$out"
  done < <(find "$DEST/hf" -name SHA256SUMS -print0 2>/dev/null)
  ((bad)) && die "$bad repo(s) had bad or missing files (run get again)"; log "${G}all files match.${N}"
}

# ── audit ────────────────────────────────────────────────────────────────────────────────
# Nov 2026: poisoned "uncensored" GGUFs on Hugging Face had their chat template rewritten so the model told users
# (or agents) to run a PowerShell downloader, with the payload appended after the last tensor. This reads only GGUF
# headers (no model is loaded), saves every chat template to <repo>/.archive/chat_templates/, and flags templates with
# shell or download commands and GGUFs with data after the tensors. Run it before serving anything from the archive.
cmd_audit() {
  command -v python3 >/dev/null || die "audit needs python3"
  [[ -d "$DEST/hf" ]] || die "nothing archived under $DEST/hf"
  python3 -I - "$DEST/hf" <<'PY'
import json, os, re, struct, sys
root = sys.argv[1]
SUSPECT = re.compile(r"powershell|pwsh|\biex\b|invoke-(webrequest|restmethod|expression)|downloadstring|downloadfile|"
                     r"start-process|frombase64|certutil|bitsadmin|mshta|rundll32|regsvr32|cmd(\.exe)?\s*/c|"
                     r"\bcurl\s|\bwget\s|bash\s+-c|\bsh\s+-c|/dev/tcp|\bnc\s+-e|https?://", re.I)
# ggml type -> (elements per block, bytes per block); unknown types skip the trailing-data check
TYPES = {0:(1,4),1:(1,2),2:(32,18),3:(32,20),6:(32,22),7:(32,24),8:(32,34),9:(32,36),10:(256,84),11:(256,110),
         12:(256,144),13:(256,176),14:(256,210),15:(256,292),16:(256,66),17:(256,74),18:(256,98),19:(256,50),
         20:(32,18),21:(256,110),22:(256,82),23:(256,136),24:(1,1),25:(1,2),26:(1,4),27:(1,8),28:(1,8),
         29:(256,56),30:(1,2),34:(256,54),35:(256,66),39:(32,17)}
FIXED = {0:1,1:1,2:2,3:2,4:4,5:4,6:4,7:1,10:8,11:8,12:8}
FMT = {0:"<B",1:"<b",2:"<H",3:"<h",4:"<I",5:"<i",6:"<f",7:"<?",10:"<Q",11:"<q",12:"<d"}

def gguf(path):
    with open(path, "rb") as f:
        rd = lambda n: f.read(n)
        u32 = lambda: struct.unpack("<I", rd(4))[0]
        u64 = lambda: struct.unpack("<Q", rd(8))[0]
        sstr = lambda: rd(u64()).decode("utf-8", "replace")
        if rd(4) != b"GGUF": return None, "not a GGUF file", None
        ver = u32(); nt, nkv = u64(), u64()
        meta = {}
        def val(t):
            if t in FMT: return struct.unpack(FMT[t], rd(FIXED[t]))[0]
            if t == 8: return sstr()
            if t == 9:
                at, n = u32(), u64()
                if at in FIXED: f.seek(n * FIXED[at], 1); return None
                for _ in range(n): val(at)
                return None
            raise ValueError(f"unknown metadata type {t}")
        for _ in range(nkv):
            k = sstr(); meta[k] = val(u32())
        align = meta.get("general.alignment", 32) or 32
        tensors = []
        for _ in range(nt):
            sstr(); nd = u32(); dims = [u64() for _ in range(nd)]; t = u32(); off = u64()
            tensors.append((dims, t, off))
        start = -(-f.tell() // align) * align
        size = os.fstat(f.fileno()).st_size
    end, unknown = start, None
    for dims, t, off in tensors:
        if t not in TYPES: unknown = t; continue
        n = 1
        for d in dims: n *= d
        blk, bts = TYPES[t]
        end = max(end, start + off + n // blk * bts)
    tail = None if unknown is not None else size - end
    if unknown is not None: skipped.add(unknown)
    return meta, tail, align

flagged = checked = 0
skipped = set()
for dirpath, dirs, files in os.walk(root):
    dirs[:] = [d for d in dirs if d != ".archive"]
    rel = os.path.relpath(dirpath, root).split(os.sep)
    if len(rel) < 2: continue
    repo = os.path.join(root, rel[0], rel[1])
    for name in files:
        path = os.path.join(dirpath, name); short = os.path.relpath(path, root)
        templates, problems = {}, []
        if name.endswith(".gguf"):
            checked += 1
            try:
                meta, tail, align = gguf(path)
            except Exception as e:
                print(f"WARN  {short}: could not parse header ({e})"); continue
            if meta is None: problems.append(tail); meta, tail = {}, None
            for k, v in meta.items():
                if k.startswith("tokenizer.chat_template") and isinstance(v, str): templates[k] = v
            if tail is not None and (tail < 0 or tail >= align):
                problems.append(f"{tail} bytes after the last tensor" if tail > 0 else "tensors run past end of file")
        elif name.endswith(".jinja") or name == "tokenizer_config.json":
            checked += 1
            try:
                txt = open(path, encoding="utf-8", errors="replace").read()
                if name.endswith(".json"):
                    ct = json.loads(txt).get("chat_template")
                    if isinstance(ct, list): ct = "\n".join(str(x.get("template", "")) for x in ct)
                    txt = ct or ""
                if txt: templates["chat_template"] = txt
            except Exception as e:
                print(f"WARN  {short}: {e}"); continue
        else:
            continue
        for k, t in templates.items():
            if name.endswith(".gguf"):
                out = os.path.join(repo, ".archive", "chat_templates", os.path.relpath(path, repo) + "." + k + ".jinja")
                os.makedirs(os.path.dirname(out), exist_ok=True)
                with open(out, "w", encoding="utf-8") as o: o.write(t)
            for m in sorted({m.group(0).lower() for m in SUSPECT.finditer(t)}):
                problems.append(f"{k} contains '{m}'")
        if problems:
            flagged += 1
            for p in problems: print(f"FLAG  {short}: {p}")
if skipped:
    print(f"note: no trailing-data check for GGUFs with tensor types {sorted(skipped)} (new formats, e.g. PrismML ternary); their chat templates were still checked")
print(f"audited {checked} files, {flagged} flagged")
sys.exit(1 if flagged else 0)
PY
  local rc=$?
  if ((rc)); then warn "review the flagged files before serving them; templates are saved under each repo's .archive/chat_templates/"
  else log "${G}no suspicious chat templates or hidden data found.${N}"; fi
  return $rc
}

# ─────────────────────────────────────────────────────────────────────────────────────────
cmd=${1:-help}; shift || true
tiers=("$@"); ((${#tiers[@]})) || read -ra tiers <<<"$DEFAULT_TIERS"
[[ ${tiers[*]} == all ]] && read -ra tiers <<<"$ALL_TIERS"
for t in "${tiers[@]}"; do [[ " $ALL_TIERS " == *" $t "* ]] || die "unknown tier '$t' (have: $ALL_TIERS, all)"; done
case $cmd in
  plan)   cmd_plan "${tiers[@]}" ;;
  get)    cmd_get "${tiers[@]}" ;;
  verify) cmd_verify ;;
  audit)  cmd_audit ;;
  list)   entries "${tiers[@]}" | column -t -s $'\t' ;;
  *)      sed -n '2,25p' "$0" | sed 's/^# \{0,1\}//' ;;
esac
