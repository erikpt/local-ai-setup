#!/usr/bin/env python3
"""bench_lmstudio.py — run bench.py's speed / coding / refusal tests against an LM Studio server.

Usage:  LMSTUDIO_URL=http://192.168.0.158:1234 python3 bench/bench_lmstudio.py MODEL_ID [...] [--only speed,code,refusal]

Same prompts, tasks, sampling (model defaults) and scoring as bench.py. Differences:
- talks to LM Studio's /api/v0/chat/completions; prefill rate = prompt tokens / time-to-first-token from LM Studio's
  `stats`, generation rate = its tokens_per_second (llama-server's `timings` are not available)
- no llama-swap idle guard, no VRAM reading (remote machine)
- results and failures go to bench/results/data/lmstudio/ so the llama.cpp results files stay untouched
"""
import json, os, pathlib, sys, time, urllib.error, urllib.request

os.environ.setdefault("LLAMA_SWAP_KEY", "unused")  # bench.py reads a llama-swap key at import time
import bench  # noqa: E402

URL = os.environ.get("LMSTUDIO_URL", "http://192.168.0.158:1234")
OUT = bench.DATA / "lmstudio"
OUT.mkdir(parents=True, exist_ok=True)
bench.DATA = OUT  # code() writes failures.jsonl under bench.DATA
RUNTIMES = set()  # LM Studio runtimes seen in responses; recorded in each result row
REASONING = []  # reasoning tokens per coding/refusal answer; 0 throughout means the model never reasoned


def chat(model, messages, max_tokens, timeout=1800, **extra):
    # Mac prefill is ~25x slower than a 4090 (~100 tok/s), so scale with prompt size: ~16 min for the 11K prompt,
    # ~57 min for 80K. Not a flat 2 h: LM Studio can drop a request without closing the socket, and that must retry.
    # Capped at 30 min for short prompts: a 32K-token coding answer takes ~20 min at the Mac's slowest MoE speeds, and
    # a request LM Studio has silently dropped should be retried sooner than bench.py's 1 h coding timeout.
    timeout = max(min(timeout, 1800), 600 + len(json.dumps(messages)) // 100)
    extra.pop("cache_prompt", None)  # the random first line already defeats LM Studio's prefix cache
    body = {"model": model, "messages": messages, "max_tokens": max_tokens, "stream": False, **extra}
    for attempt in range(3):
        req = urllib.request.Request(f"{URL}/api/v0/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            t0 = time.time()
            with urllib.request.urlopen(req, timeout=timeout) as r:
                resp = json.load(r)
            if max_tokens > 1000:  # coding / refusal answers: log length and time, to tell slow from stuck
                u0 = resp.get("usage", {})
                rt = (u0.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0
                REASONING.append(rt)
                print(f"    reply: {u0.get('completion_tokens')} tokens ({rt} reasoning) in {time.time() - t0:.0f} s "
                      f"({resp.get('choices', [{}])[0].get('finish_reason')})", flush=True)
            break
        except Exception as e:
            err = ""  # not `body`: that is the request, and a retry must resend it
            if isinstance(e, urllib.error.HTTPError):  # keep LM Studio's error message, e.g. a context-length error
                try:
                    err = e.read().decode(errors="replace")[:300]
                except Exception:
                    pass
            if attempt == 2:
                raise RuntimeError(f"{e!r} {err}") from e
            print(f"  request failed ({e!r} {err}); retrying in 30s", flush=True)
            time.sleep(30)
    if resp.get("runtime"):  # engine that served the request, e.g. llama.cpp-mac-arm64-apple-metal-advsimd 2.86.1
        RUNTIMES.add(f'{resp["runtime"].get("name")} {resp["runtime"].get("version")}')
    s, u = resp.get("stats", {}), resp.get("usage", {})
    ttft = s.get("time_to_first_token") or 0
    resp["timings"] = {  # shape bench.speed() expects
        "prompt_n": u.get("prompt_tokens"),
        "prompt_per_second": (u.get("prompt_tokens") or 0) / ttft if ttft else 0,
        "predicted_per_second": s.get("tokens_per_second") or 0,
        "prompt_ms": ttft * 1000,
    }
    return resp


bench.chat = chat
bench.vram_gb = lambda: None

if os.environ.get("BENCH_SKIP_80K"):  # model can't be loaded with enough context for the ~80K prompt
    def speed(model):
        prompt = f"[run {bench.random.random()}]\n{bench.filler(38_000)}\n\nIn 3 sentences, what does this code do?"
        t = chat(model, [{"role": "user", "content": prompt}], max_tokens=400)["timings"]
        res = {"11k": {"prompt_tokens": t["prompt_n"], "pp": round(t["prompt_per_second"]),
                       "gen": round(t["predicted_per_second"], 1), "ttft_s": round(t["prompt_ms"] / 1000, 1)},
               "80k": "skipped: context too small", "vram_gb": None}
        print(f"  speed 11k: {res['11k']}  (80k skipped)", flush=True)
        return res
    bench.speed = speed


def main():
    args = sys.argv[1:]
    only = {"speed", "code", "refusal"}
    if "--only" in args:
        i = args.index("--only")
        only = set(args[i + 1].split(","))
        del args[i:i + 2]
    info = json.loads(urllib.request.urlopen(f"{URL}/api/v1/models", timeout=10).read())["models"]
    for model in args:
        print(f"=== {model} @ {URL}", flush=True)
        meta = next((m for m in info if m["key"] == model), {})
        row = {"model": model, "host": URL, "date": time.strftime("%Y-%m-%d %H:%M"),
               "format": meta.get("format"), "quant": (meta.get("quantization") or {}).get("name"),
               "load": [i["config"] for i in meta.get("loaded_instances", [])]}
        RUNTIMES.clear(); REASONING.clear()
        for name, fn in (("speed", bench.speed), ("code", bench.code), ("refusal", bench.refusal)):
            if name in only:
                try:
                    row[name] = fn(model)
                except Exception as e:
                    row[name] = {"error": repr(e)[:300]}
                    print(f"  {name} ERROR: {e!r}", flush=True)
        row["runtime"] = sorted(RUNTIMES)
        if REASONING:
            row["reasoning_tokens"] = {"answers": len(REASONING), "with_reasoning": sum(1 for r in REASONING if r),
                                       "mean": round(sum(REASONING) / len(REASONING))}
        with open(OUT / "results.jsonl", "a") as f:
            f.write(json.dumps(row) + "\n")


if __name__ == "__main__":
    main()
