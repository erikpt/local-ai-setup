# local-ai-setup

Scripts and notes for a single-GPU home AI server: local LLMs, image, video and voice generation on one
**RTX 4090 (24 GB)**, all served through [llama-swap](https://github.com/mostlygeek/llama-swap) so only one model
holds the GPU at a time and clients just ask for a model by name.

```
clients (OpenCode, Hermes, curl, browser)
        │  OpenAI-compatible API + API key
        ▼
   keygate :8443 (HTTPS)  checks the key may use the requested model, logs to SQLite
        ▼
   llama-swap 127.0.0.1:8081 ──starts/stops on demand──►  llama-server (llama.cpp)   LLMs, 128K context
                                                    ├──►  ComfyUI :8188              FLUX.2 Klein images, Wan 2.2 video
                                                    └──►  Chatterbox                 text-to-speech, voice cloning
```

**Hardware:** RTX 4090 24 GB · i7-8700K · 64 GB DDR4 · ASUS Z370-E (PCIe 3.0) · Ubuntu.

## Results

- **[WRITEUP.md](WRITEUP.md)**: the full story: hardware, which model to use for what, benchmark results, media,
  access control, security and lessons learned.
- **[bench/results/](bench/results/README.md)** — benchmark of 12 open-weight LLMs (Qwen4, Qwen3.8, IBM Granite,
  Meta Muse Glimmer, Google Gemma and uncensored variants) on the RTX 4090, and 4 on a Mac under LM Studio: speed,
  unit-tested coding, refusals, with charts. Short version: **Qwen4 35B-A3B** is by far the fastest (~100 tok/s, up
  to 384K context on the 4090); **Muse Glimmer 30B** and **Gemma 4 31B** have perfect coding scores. Harness in
  [bench/](bench/), methodology and caveats in [bench/METHODOLOGY.md](bench/METHODOLOGY.md).
- **[ARCHIVE.md](ARCHIVE.md)**: the offline model archive: what's in each tier, how `dl-archive.sh` downloads,
  verifies and audits it, and how to recover when the storage fails.
- **[samples/](samples/)** — unedited outputs from the image, video and voice models, with prompts and timings.

## What's in here

### LLM serving (llama.cpp + llama-swap)

| File | Purpose |
|---|---|
| [`build-kvstream.sh`](build-kvstream.sh) | Clones and builds the [adaptive KV-streaming llama.cpp fork](https://github.com/RaymondHuang210129/llama.cpp-adaptive-kv-streaming) as `llama-server-kvstream` (experimental; not used by the benchmark) |
| [`fix-libs.sh`](fix-libs.sh) | Installs that build's shared libraries into `/usr/local/lib` |
| [`dl-coder-next.sh`](dl-coder-next.sh) | Downloads Qwen3-Coder-Next GGUFs (Q3/Q4, MoE with CPU expert offload) |
| [`dl-eval-batch.sh`](dl-eval-batch.sh) | Downloads the Granite / Glimmer / Gemma GGUFs evaluated in `bench/` |
| [`dl-archive.sh`](dl-archive.sh) | Archives open-weight models to a storage server with curl: GGUFs for 8–96 GB VRAM (stock + abliterated), original weights, frontier models, media models and the serving software. Resumable, pinned to a commit, sha256-checked. `plan` shows sizes first (~5.8 TB default, ~7.3 TB with `all`); `audit` checks chat templates for planted commands. Full guide: [ARCHIVE.md](ARCHIVE.md) |
| [`model-stats.sh`](model-stats.sh) | Prints an earlier benchmark table plus what llama-swap currently has loaded |
| [`toksec.sh`](toksec.sh) | Quick tokens/second check against a llama-server endpoint |
| [`llama-dash.sh`](llama-dash.sh) | Terminal dashboard: GPU/CPU load, temps, throttling, live tok/s per port |

### API keys (keygate)

llama-swap's own keys are all-or-nothing, so [`keygate/`](keygate/) sits in front of it: a single-file Python proxy
(standard library + SQLite, no dependencies) that gives each key a label and a list of models it may use, and logs
every request. See [keygate/README.md](keygate/README.md).

```bash
sudo keygate add "opencode laptop" --models muse-glimmer-30b-heretic,granite-4.2-8b   # prints the new key once
sudo keygate tui           # full-screen key manager
sudo keygate list          # keys, models, last use
sudo keygate usage         # requests and tokens per key and model
```

Per-model `llama-server` settings used for the benchmark (128K context, flash attention, quantized KV cache):
[`bench/models.yaml`](bench/models.yaml).

### Image and video (ComfyUI)

| File | Purpose |
|---|---|
| [`install-comfyui.sh`](install-comfyui.sh) | ComfyUI v0.43.0 into `/models/comfyui` (own venv, CUDA 13 PyTorch) |
| [`dl-comfy-models.sh`](dl-comfy-models.sh) | FLUX.2 Klein 4B (image) + Wan 2.2 TI2V-5B (video), official Comfy-Org files, Apache 2.0 |
| [`comfy/comfy_run.py`](comfy/comfy_run.py) | `comfy_run.py image "prompt"` / `comfy_run.py video "prompt" --seconds 3` via ComfyUI's API |

### Voice (Chatterbox)

| File | Purpose |
|---|---|
| [`tts/install-chatterbox.sh`](tts/install-chatterbox.sh) | Chatterbox TTS (MIT) into `/models/chatterbox` |
| [`tts/server.py`](tts/server.py) | Small OpenAI-compatible `/v1/audio/speech` server; voice cloning from `voices/<name>.wav` |

[`llama-swap-media.yaml`](llama-swap-media.yaml) has the llama-swap entries that put ComfyUI and Chatterbox
behind the same proxy as the LLMs.

### Long-term model storage (iSCSI)

The archive written by `dl-archive.sh` ([ARCHIVE.md](ARCHIVE.md) explains what's in it and how to use it) lives on a TrueNAS iSCSI LUN, mounted at `/archive`
(the script's default `DEST` is `/archive/models`). Fast local models stay on `/models`.

- Portal `192.168.0.133:3260`, target `iqn.2005-10.org.freenas.ctl:model`, no CHAP.
- The zvol is 7 TB: TrueNAS wouldn't allocate more than ~79% of the 10 TB pool to it.
  The full set (`get all`, which includes `xl`) is ~7.3 TB, so only ~0.2 TB stays free.
- XFS (label `archive`): 4 KiB filesystem blocks, 4 KiB logical sectors. The LUN reports
  16 KiB physical sectors (the zvol's volblocksize). That is harmless for large GGUF files.

```bash
sudo systemctl start iscsid
sudo iscsiadm -m discovery -t sendtargets -p 192.168.0.133
sudo iscsiadm -m node -T iqn.2005-10.org.freenas.ctl:model -p 192.168.0.133 --login
sudo iscsiadm -m node -T iqn.2005-10.org.freenas.ctl:model -p 192.168.0.133 \
     --op update -n node.startup -v automatic     # log in again at boot
sudo iscsiadm -m node -T iqn.2005-10.org.freenas.ctl:model -p 192.168.0.133 \
     --op update -n node.session.timeo.replacement_timeout -v 600   # ride out NAS stalls up to 10 min
sudo mkfs.xfs -L archive /dev/sda                 # first time only: destroys the LUN's contents
sudo mkdir -p /archive
echo "UUID=$(sudo blkid -s UUID -o value /dev/sda) /archive xfs _netdev,nofail,noatime 0 0" | sudo tee -a /etc/fstab
sudo mount /archive
```

The default `replacement_timeout` is 120 s. On 2026-12-01 the NAS stalled for ~227 s during a download, the
writes failed, and XFS shut down (`umount` + `mount` recovered it; `dl-archive.sh verify` then deleted the corrupted files for
re-download). With 600 s, writes wait for the NAS instead of failing.

Check the device name with `lsblk` before running `mkfs.xfs`; `/dev/sdX` can change between
logins, which is why `/etc/fstab` uses the UUID. `nofail` keeps the machine booting if the NAS is down.

## Quick start

```bash
# Chat with any configured LLM
curl localhost:8080/v1/chat/completions -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  -d '{"model":"muse-glimmer-30b","messages":[{"role":"user","content":"Hello"}]}'

# Speech
curl localhost:8080/v1/audio/speech -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  -d '{"model":"chatterbox","input":"Hello from the home server."}' -o hello.wav

# Image / video (writes to /models/comfyui/output/)
python3 comfy/comfy_run.py image "a lighthouse in a storm, oil painting"
python3 comfy/comfy_run.py video "a cat walking along a garden wall at sunset" --seconds 3

# Re-run the LLM benchmark (see bench/METHODOLOGY.md)
python3 bench/bench.py muse-glimmer-30b gemma-4-31b
```

ComfyUI's web UI is on `http://<server>:8188` once llama-swap has started it (any request to model `comfyui`).
It has no authentication — anyone who can reach that port can use it.

## Notes

- Paths assume models under `/models` and llama-swap config at `/etc/llama-swap/config.yaml`; adjust to taste.
- Only one model fits in 24 GB at a time; switching takes ~5–60 s depending on size.
- Client keys live only in keygate's database on the server (as hashes); nothing in this repo contains them.
- Scripts running on the server itself (`bench.py`, `comfy_run.py`) talk to llama-swap directly on `127.0.0.1:8081`
  with its internal key.
