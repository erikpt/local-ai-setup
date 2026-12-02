# keygate

API keys with **per-model permissions** for [llama-swap](https://github.com/mostlygeek/llama-swap), which on its own
only has all-or-nothing keys. One Python file, standard library and SQLite only: nothing to `pip install`, so no
third-party supply chain to worry about.

```
clients ──► keygate 0.0.0.0:8080 ──► llama-swap 127.0.0.1:8081 ──► llama-server / ComfyUI / Chatterbox
            1. is the key valid?
            2. may it use the requested model?
            3. forward with llama-swap's internal key, stream the reply back
            4. log the request to SQLite
```

## Managing keys

**Interactive:** `sudo keygate tui` opens a full-screen manager in the terminal (works over SSH):

```
keygate — 2 active / 3 keys    upstream 127.0.0.1:8081

id   key         label                      status   last used         models
1    sk-5e309…   from llama-swap #1         active   2026-11-03 00:27  *
2    785192e1…   from llama-swap #2         active   never             *
3    sk-7b539…   test restricted            REVOKED  2026-11-02 22:31  granite-4.2-8b

↑↓ move  a add  m models  l label  r revoke  R restore  g log  u usage  q quit
```

- `a`: asks for a label, then a model checklist. The new key is shown once; copy it with the mouse.
- `m`: model checklist for the selected key. The list comes live from llama-swap. `*` means every model, `p` adds a
  pattern like `gemma-*`, Space toggles, Enter saves, Esc cancels.
- `g`: the request log for the selected key (`k` switches to all keys). `u`: usage per key and model; `d` cycles
  1/7/30/90 days.

**Command line:** the same operations, for scripts:

```bash
sudo keygate add "opencode laptop" --models muse-glimmer-30b-heretic,granite-4.2-8b
sudo keygate add "kids tablet" --models chatterbox
sudo keygate add admin --models '*'                # every model
sudo keygate import "old key" --models '*' <<< "sk-…"   # add a key you already have

sudo keygate list                                   # id, label, models, last used
sudo keygate allow "kids tablet" 'gemma-*'          # glob patterns work
sudo keygate deny  "kids tablet" chatterbox
sudo keygate label 3 "Hermes on the NAS"
sudo keygate revoke 3                               # kept in the DB so its log entries still have a name
sudo keygate restore 3                              # undo a revoke

sudo keygate models                                 # model names llama-swap offers
sudo keygate log -n 50 [--key "opencode laptop"]    # recent requests
sudo keygate usage --days 30                        # requests and tokens per key and model
sudo keygate prune --days 90                        # trim the request log
```

`KEY` can be the id from `list`, the label, or the key's first 8 characters. Changes apply to the very next request;
nothing needs restarting.

**Keys are shown once, when created.** The database stores only a SHA-256 hash, so a copied database file doesn't
leak working keys. A lost key can't be recovered: revoke it and add a new one.

## What it allows

| Request | Rule |
|---|---|
| `POST /v1/…`, `/completion`, `/infill`, `/rerank`, `/embedding(s)` | model taken from the JSON body (or the multipart `model` field) and checked |
| `/upstream/<model>/…` (e.g. ComfyUI's API) | model taken from the path and checked |
| `GET /v1/models` | answered, but lists only the models this key may use |
| `GET /health` | no key needed |
| anything else (llama-swap's UI, `/logs`, `/running`, `/unload`, `/api/…`) | 404 — use `http://127.0.0.1:8081` on the server |

Keys are accepted as `Authorization: Bearer <key>` or `X-Api-Key: <key>`. Wrong or revoked key → 401, model not
allowed → 403, both with an OpenAI-style JSON error. Failed attempts are logged too.

## The log

Table `requests` in `/var/lib/keygate/keygate.db`: time (UTC), key, client IP, method, path, model, status,
duration, bytes in/out, prompt and output tokens, and a note (denial reason, client disconnected, upstream error).
Prompts and replies are **not** stored. Token counts come from the reply's `usage` block, or for streamed replies
from llama-server's closing `timings` block.

```bash
sudo sqlite3 /var/lib/keygate/keygate.db 'SELECT ts, model, status FROM requests ORDER BY id DESC LIMIT 5'
```

## Install

```bash
sudo keygate/install.sh
```

It creates a `keygate` system user, installs `/usr/local/bin/keygate` and the systemd unit, generates an internal
key for llama-swap, **moves the keys already in llama-swap's `apiKeys:` into keygate** (allowed every model, so
existing clients keep working), and moves llama-swap to `127.0.0.1:8081` with a systemd drop-in
(`/etc/systemd/system/llama-swap.service.d/keygate.conf`). The llama-swap config is backed up first. Safe to re-run;
re-running also updates the installed program after a `git pull`.

Settings are in `/etc/keygate/keygate.env`:

| Variable | Default | |
|---|---|---|
| `KEYGATE_LISTEN` | `0.0.0.0:8080` | plain HTTP; empty turns it off |
| `KEYGATE_TLS_LISTEN` | `0.0.0.0:8443` | HTTPS, active when `KEYGATE_TLS_CERT` is set |
| `KEYGATE_TLS_CERT` / `KEYGATE_TLS_KEY` | | PEM certificate (full chain) and key; re-read when the files change |
| `KEYGATE_UPSTREAM` | `127.0.0.1:8081` | llama-swap |
| `KEYGATE_UPSTREAM_KEY` | generated | llama-swap's only `apiKey` |
| `KEYGATE_TIMEOUT` | `3600` | seconds to wait on a silent upstream (model loads, long reasoning) |
| `KEYGATE_CLIENT_TIMEOUT` | `60` | seconds a client may go silent while sending its request; then 408 / connection closed |
| `KEYGATE_DB` | `/var/lib/keygate/keygate.db` | |

## HTTPS

```bash
sudo keygate/tls-setup.sh <hostname> [<ip> ...]     # e.g. the server's DNS name and LAN IP
```

This creates a **private certificate authority** in `/etc/keygate/ca/`, issues a certificate for those names
(`/etc/keygate/tls/`), and turns on HTTPS on port **8443** next to plain HTTP on 8080. A weekly timer
(`keygate-tls.timer`) renews the certificate 60 days before it expires; keygate picks up the new file by itself.

- **Clients must trust the CA once.** Copy `/etc/keygate/ca/ca.crt` (public, safe to share) to each client and point
  it there: `curl --cacert ca.crt`, `SSL_CERT_FILE` / `REQUESTS_CA_BUNDLE` for Python clients, or the system store
  (`/usr/local/share/ca-certificates/` + `update-ca-certificates`). Renewals reuse the CA, so this is a one-time step.
- **The CA can only sign the names it was created with** (X.509 name constraints). A device that trusts it trusts
  nothing else, even if `ca.key` leaked. To change the names: `sudo rm -r /etc/keygate/ca`, re-run with the new
  names, hand out the new `ca.crt`.
- Once every client uses `https://<hostname>:8443/v1`, turn plain HTTP off: set `KEYGATE_LISTEN=` (empty) in
  `/etc/keygate/keygate.env` and `sudo systemctl restart keygate`.
- Any other certificate works too (Let's Encrypt, your own PKI): set `KEYGATE_TLS_CERT` (full chain) and
  `KEYGATE_TLS_KEY`; the key must be readable by group `keygate`.

To undo: `sudo systemctl disable --now keygate`, delete the llama-swap drop-in, restore the
`config.yaml.bak-pre-keygate-*` backup, `sudo systemctl daemon-reload && sudo systemctl restart llama-swap`.

## Limits

- Not a firewall for things that don't go through it: ComfyUI's web UI on `:8188` is reached directly.
- Plain HTTP on 8080 sends keys in the clear; use HTTPS (above) and turn 8080 off once clients have moved.
- No rate limits or budgets; `keygate usage` shows who used what.
