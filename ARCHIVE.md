# Archiving open-weight models with dl-archive.sh

[`dl-archive.sh`](dl-archive.sh) downloads a curated set of open-weight models, plus the software that runs them,
to local storage. It keeps a working copy of today's open models in case they become hard or impossible to download.
That includes models too large for this server's RTX 4090.

The archive lives on the TrueNAS iSCSI LUN mounted at `/archive`. See
[Long-term model storage](README.md#long-term-model-storage-iscsi) in the README.

The script uses only `curl` and public APIs. Every download is pinned to an exact upstream commit and checked
against its published SHA-256. An interrupted run resumes where it stopped.

## What the archive contains

The archive is split into **tiers**. You download any combination of them.

| Tier | Contents | Entries | Size |
|---|---|--:|--:|
| `8` | GGUFs that fit an 8 GB GPU: Gemma 4 E4B, Granite 4.2 8B, Nemotron 3.5 Bolt E4B, Nemotron Labs Dory 4B, Bonsai 2.5 27B (ternary) | 9 | 128.8 GB |
| `12` | Gemma 4 12B, Ornith 1.5 9B | 4 | 37.1 GB |
| `16` | gpt-oss 20B, Gemma 4 26B-A4B, LFM2.5 24B-A2B | 5 | 72.3 GB |
| `24` | Fits this server's 4090: Qwen3.8 27B, Muse Glimmer 30B, Gemma 4 31B, Ornith 1.5 35B-A3B, GLM-4.7-Flash, Inkling 2 Mini, Nemotron 3.5 Bolt 74B (24 GB build), and Qwen3.8-Flash-Next 125B for 24 GB of VRAM plus 64 GB of RAM | 20 | 505.0 GB |
| `48` | Near-lossless Q8 copies of the 24 GB models, plus Kimi-Linear 48B and Nemotron 3.5 Lightning 30B | 16 | 526.4 GB |
| `96` | gpt-oss 120B, Nemotron 3.5 Super 120B, Nemotron 3.5 Bolt 74B (Q8), Mistral Small 4 119B, Kimi-Linear 48B (Q8), Ornith 1.5 122B | 10 | 667.7 GB |
| `originals` | Full-precision source weights of the mid-size models, so you can re-quantize, fine-tune or abliterate later | 18 | 1,127.4 GB |
| `frontier` | Flagship models in their released precision: DeepSeek V4.1 Flash, GLM-5.3, GLM-5.3-Flash, Nemotron 3 Ultra 550B, Amazon Ergo | 5 | 2,572.8 GB |
| `media` | Image (Qwen-Image 2.1, FLUX.2 Klein 4B), video (Wan 2.2 TI2V-5B), text-to-speech (Chatterbox), speech-to-text (Whisper, Qwen3-ASR, Nemotron Transcribe and ASR streaming), diarization, document parsing, embeddings and reranking | 13 | 125.2 GB |
| `tools` | Source code and Linux builds of llama.cpp (plus the PrismML and Dory forks), llama-swap, Strata, ComfyUI, vLLM, SGLang, transformers, Chatterbox, NeMo Speech and Heretic | 14 | ~7 GB |
| `xl` | Kimi K3.1 Pro. Opt-in only. | 1 | 1,561.4 GB |

- `get` without tier names downloads every tier except `xl`: **5.76 TB**.
- `get all` adds `xl`: **7.32 TB**, which leaves about 0.2 TB free on the 7.54 TB LUN.

Sizes come from the Hugging Face API, checked on 2026-12-02. To see the current numbers, run `./dl-archive.sh plan`.

### Choosing what goes in

The manifest follows these rules. Keep to them when you change it:

- **One stock and one uncensored version per model and tier.** The uncensored version is abliterated, Heretic or
  Heretic ARA. A second uncensored version is added only if it brings something different. One example is Turnstone
  Lambda, a reinforcement-learning fine-tune of Qwen3.8 27B.
- **Your own benchmark results win.** A variant that failed [`bench/`](bench/) stays out. For example, the
  Muse Glimmer abliteration produced broken Python. Untested uncensored variants of large models stay out until
  they're benchmarked.
- **No 3-bit quantizations of dense models.** The one exception is ISTA-DASLab's Qwen3.8-Flash-Next IQ3_S. It's
  the only way to run that 125B mixture-of-experts model below about 110 GB, and ISTA measured it as matching the
  full-precision model. It's on the benchmark queue.
- **Newer models replace older models of the same size.** For example, Ornith 1.5 replaced Ministral 3 14B and
  Qwen3.6-35B-A3B.
- **Prefer the model maker's own files, then well-known quantizers** (unsloth, ggml-org, mradermacher, bartowski).
  Every GGUF still goes through `audit` before you use it.

Entries that were considered and left out stay in the manifest as commented-out lines, each with the reason.

## Before you begin

You need:

- `bash`, `curl`, `jq`, `sha256sum`, `df` and `awk`. `audit` also needs `python3`.
- Write access to the destination, `/archive/models` by default. On this server `/archive` belongs to root, so
  run the script with `sudo`.
- A terminal session that survives disconnects, such as `screen` or `tmux`. A full download takes days.
- A Hugging Face token, only for gated repos. No entry in the current manifest is gated.

## Checking sizes and free space

`plan` lists every repo in the tiers you name, with its size, licence and how much of it is already on disk. It
downloads nothing.

```bash
sudo ./dl-archive.sh plan            # every tier except xl
sudo ./dl-archive.sh plan 24 media   # only these tiers
sudo ./dl-archive.sh plan all        # everything, including xl
```

The last line shows the totals:

```
total 505.0 GB   already have 0.0 GB   still to fetch 505.0 GB   free at /archive/models: 7540.0 GB
```

`plan` warns when a repo can't be found or when none of its files match the manifest. Either one usually means
the repo was renamed or deleted upstream.

## Downloading the archive

1. Start the download in a detached `screen` session. The log goes to `/archive`:

   ```bash
   sudo screen -dmS archive bash -c 'cd ~danicat/local-ai-setup && ./dl-archive.sh get all 2>&1 | tee -a /archive/dl-archive.log'
   ```

   Replace `all` with tier names to download only those tiers.

2. Watch progress:

   ```bash
   sudo screen -r archive          # attach; detach again with Ctrl-a d
   tail -f /archive/dl-archive.log
   ```

3. When the run finishes, read the summary at the end of the log. `get` exits with status 1 and lists every
   file that failed. To retry, run the same command again. Finished files are skipped.

For each repo, `get` does the following:

1. It looks up the repo once and saves the result to `<repo>/.archive/info.json`. This pins the repo to the commit it
   had on that first run. Later runs download from that same commit, even if the repo has changed upstream since.
2. It downloads each selected file from `/resolve/<commit>/<path>` into a `.part` file. curl resumes partial
   files, retries up to 20 times, and drops a connection that stays below 100 KB/s for two minutes.
3. It compares each finished file with the size and SHA-256 that Hugging Face publishes, then renames it into place.
   It deletes a file whose checksum doesn't match, and the next run downloads that file again.
4. It writes `SHA256SUMS` for the repo, so you can check the files later without a network connection.
5. It appends the date, commit and file list to `<repo>/.archive/history.tsv`.

If the plan needs more space than is free, `get` stops before it downloads anything. To try anyway, set `FORCE=1`.

After the last repo, `get` runs `audit`. A suspicious file makes `get` exit with status 1.

## Checking the archive later

`verify` re-hashes every archived file against its repo's `SHA256SUMS`:

```bash
sudo ./dl-archive.sh verify
```

**`verify` deletes any file that fails its check.** This is deliberate. `get` skips any file that already has the
right size, so a corrupted file of the right size would otherwise stay forever. After `verify` reports a failure,
run `get` again to download clean copies.

Run `verify` after any storage problem, and from time to time to catch silent corruption.

## Checking models for planted commands

In November 2026, poisoned "uncensored" GGUFs appeared on Hugging Face. Their chat templates told the model
to have users run a PowerShell downloader, and the payload was appended after the model's weights. `audit` checks
every archived model for both tricks without loading any model:

```bash
sudo ./dl-archive.sh audit
```

`audit` does the following:

- It reads the header of every GGUF and saves each chat template to `<repo>/.archive/chat_templates/`.
- It also checks `*.jinja` files and the `chat_template` in `tokenizer_config.json`.
- It flags templates that contain shell or download commands, such as `powershell`, `iex`, `curl`, `wget`,
  `bash -c`, `certutil` or a URL.
- It flags GGUFs with data after the last tensor.

PrismML's ternary formats use tensor types that `audit` doesn't know. For those files it skips the trailing-data
check, says so, and still checks the chat templates.

`audit` exits with status 1 if it flags anything. Read the saved template before you use that model. Run `audit`
on any GGUF you download outside this script, too. To check a single file, point `DEST` at a directory that links
to it:

```bash
mkdir -p /tmp/aud/hf/someone/some-model
ln -s /models/some-model/model.gguf /tmp/aud/hf/someone/some-model/
DEST=/tmp/aud ./dl-archive.sh audit
```

## Changing what is archived

The manifest is the `MANIFEST` block near the top of `dl-archive.sh`. Each line is one repo:

```
<tier>  <owner>/<repo>  <file spec> [<file spec> ...]   # size in GB, notes
```

A file spec is one of the following:

| Spec | Selects |
|---|---|
| `*` | Every file in the repo |
| `TOP` | Top-level files only |
| `dir/` | Everything under `dir/` |
| `name` | That exact file, which can include a path such as `MTP/mtp-model-Q8_0.gguf` |

Small top-level metadata files are always added: README, LICENSE, `*.json`, chat templates and tokenizer files.

Lines in the `tools` tier name GitHub repos instead of Hugging Face repos:

```
tools  gh:<owner>/<repo>               [regex for release assets]
tools  gh:<owner>/<repo>@<commit-or-tag>
```

Without `@`, `get` saves the default branch as a dated tarball, the latest release's source and any release assets
that match the regex, such as `linux.*x64`. With `@`, it saves only that snapshot. Use `@` for forks that need an
exact commit, such as the Dory branch of llama.cpp. GitHub allows 60 API calls per hour without a token, which
covers the tools tier.

To change the manifest:

1. Edit the line. To drop an entry, comment it out and add the reason after it, for example
   `#24  owner/repo  file.gguf  # 18.1 abliterated  (off: one uncensored GLM is enough)`.
2. Run `./dl-archive.sh plan <tier>` and check that the repo resolves and the size matches.
3. Run `get` for that tier.

To move a repo to its latest upstream commit, run with `REFRESH=1`. This re-reads every repo's file list and
replaces the pinned `info.json`.

## Settings

| Variable | Default | Effect |
|---|---|---|
| `DEST` | `/archive/models` | Where the archive goes |
| `HF_TOKEN` | unset | Hugging Face token. Only gated repos need it. |
| `HF_ENDPOINT` | `https://huggingface.co` | Hugging Face mirror to download from |
| `VERIFY` | `1` | Set to `0` to skip the SHA-256 check after each download |
| `FORCE` | unset | Set to `1` to download even when `plan` says the disk is too small |
| `REFRESH` | unset | Set to `1` to re-pin repos to their latest upstream commit |

## Finding files in the archive

```
/archive/
├── dl-archive.log                  output of every get run
├── local-ai-setup-YYYYMMDD.bundle  git bundle of this repo
└── models/                         DEST
    ├── MANIFEST.used               the manifest used by the last get
    ├── hf/<owner>/<repo>/          model files, in the repo's own layout
    │   ├── SHA256SUMS
    │   └── .archive/
    │       ├── info.json           pinned commit and file list
    │       ├── history.tsv         one line per get run
    │       └── chat_templates/     saved by audit
    └── tools/<owner>/<repo>/
        ├── repo.json, release-<tag>.json
        ├── <branch>-YYYYMMDD.tar.gz, <tag>.tar.gz, <commit>.tar.gz
        └── release assets (Linux builds)
```

To serve a model from the archive, point llama-swap or `llama-server -m` at its GGUF under
`/archive/models/hf/`, or copy the file to `/models` for faster loading.

## Recovering from a storage failure

If the NAS stops responding for longer than the iSCSI `replacement_timeout`, writes fail and XFS shuts down. After
that, every access to `/archive` returns `Input/output error`. This happened twice on 2026-12-01 and 2026-12-02. The
second time, the NAS's iSCSI service stopped accepting connections altogether.

1. Confirm the cause in the kernel log:

   ```bash
   sudo dmesg -T | grep -E 'sda|iscsi|XFS' | tail -20
   ```

   Look for `session recovery timed out` followed by `Filesystem has been shut down`.

2. Stop the download: `sudo screen -S archive -X quit`.
3. Fix the NAS. Check its console for a crashed iSCSI service, memory exhaustion or a pool problem. Then confirm
   the session is back: `sudo iscsiadm -m session -P 1 | grep State` should show `LOGGED_IN`.
4. Mount the filesystem again. This replays the XFS journal:

   ```bash
   sudo umount /archive    # if it reports busy: sudo umount -l /archive
   sudo mount /archive
   ```

   Only if the mount fails, check the filesystem without changing it: `sudo xfs_repair -n /dev/sda`.
5. Delete files that were corrupted by the lost writes: `sudo ./dl-archive.sh verify`.
6. Restart the download with the same `get` command. It resumes where it stopped.

`replacement_timeout` is set to 600 seconds, so the NAS can stall for up to 10 minutes before writes fail.
For the `iscsiadm` command, see the README.

## Known limitations

- **Some models need software that isn't in a llama.cpp release yet:**
  - Dory needs NVIDIA's llama.cpp fork, which is in the tools tier.
  - Amazon Ergo needs vLLM or SGLang. llama.cpp support is pull request #33485.
  - PrismML's `PTQ1_0` and `PQ2_0` Bonsai formats need PrismML's fork. The `Q2_0` format needs llama.cpp b11556 or
    newer.
- **Strata downloads a 6 GB draft layer the first time it starts.** The archive doesn't include it. Strata may fail
  at that step when there's no network connection. The tools tier does include the unsloth MTP drafter, which
  llama.cpp can use.
- **Python packages aren't archived.** The tools tier holds source code. Installing ComfyUI, vLLM or Chatterbox
  still needs PyPI.
- **Free space is tight.** `get all` leaves about 0.2 TB on the LUN. Before you add anything large, remove
  something of similar size.
- **Benchmark queue.** Two decisions wait on `bench/` results:
  - ISTA-DASLab's Qwen3.8-Flash-Next IQ3_S is in the archive on ISTA's measurements. If it scores badly, delete it and its abliterated copy (168 GB).
  - dealignai's Ornith 1.5 122B uncensored is left out until it's tested.
