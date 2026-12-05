#!/usr/bin/env python3
"""needle.py — long-context recall test: can the model find 5 facts hidden at different depths of a long document?

Usage:  python3 bench/needle.py MODEL TOKENS [TRIALS]      e.g.  python3 bench/needle.py qwen4-35b-a3b-384k-kv4 240000 5
        python3 bench/needle.py --rescore                  (rescore all saved trials from their answers)

Each trial hides 5 facts ("the access code for vault NAME is NNNNNN") as source-code comments at 5%, 25%, 50%,
75% and 95% of a ~TOKENS-token document built from llama.cpp source (same pinned source as bench.py's speed
prompts), then asks for all 5 codes. Score = codes returned correctly, out of 5 per trial. Trials use different
facts and positions (seeded, so a trial is the same across models). Sampling is the server's default. Results are
appended to bench/results/data/needle.jsonl.

Talks to llama-swap like bench.py (LLAMA_SWAP_URL, LLAMA_SWAP_KEY).
"""
import json, os, pathlib, random, re, sys, time, urllib.request

HERE = pathlib.Path(__file__).resolve().parent
URL = os.environ.get("LLAMA_SWAP_URL", "http://127.0.0.1:8081")
KEY = os.environ.get("LLAMA_SWAP_KEY", "")
SRC = pathlib.Path(os.environ.get("BENCH_FILLER_SRC", "/models/src/llama.cpp-bench-src"))
CHARS_PER_TOKEN = 3.4  # measured for this source text with the Qwen tokenizer (80,882 tokens / 280,000 chars ≈ 3.46)
DEPTHS = (0.05, 0.25, 0.50, 0.75, 0.95)
NAMES = ["Aldebaran", "Bellatrix", "Capella", "Deneb", "Eltanin", "Fomalhaut", "Gacrux", "Hadar", "Izar", "Kochab",
         "Markab", "Nunki", "Polaris", "Rigel", "Sadr", "Thuban", "Vega", "Wezen"]


def corpus(chars):
    files = []
    for sub in ("src", "ggml/src", "common", "tools"):
        files += sorted(p for p in (SRC / sub).rglob("*") if p.suffix in (".c", ".cpp", ".h") and p.is_file())
    buf, n = [], 0
    for f in files:
        t = f.read_text(errors="ignore")
        buf.append(f"// FILE: {f.name}\n{t}")
        n += len(t)
        if n >= chars:
            break
    if n < chars:
        sys.exit(f"not enough source text for {chars:,} chars (have {n:,})")
    return "".join(buf)[:chars]


def build(tokens, trial):
    rng = random.Random(trial)
    text = corpus(int(tokens * CHARS_PER_TOKEN))
    facts = [(name, f"{rng.randrange(100000, 1000000)}") for name in rng.sample(NAMES, len(DEPTHS))]
    # insert from the end so earlier offsets stay valid; always at a line start
    for (name, code), depth in sorted(zip(facts, DEPTHS), key=lambda x: -x[1]):
        pos = text.rfind("\n", 0, int(len(text) * depth)) + 1
        text = text[:pos] + f"// NOTE: the access code for vault {name} is {code}.\n" + text[pos:]
    names = ", ".join(n for n, _ in facts)
    q = (f"{text}\n\nSomewhere in the code above there are notes giving the access code for these vaults: {names}. "
         "List each vault with its access code, one per line, in the form `Vault: code`.")
    return q, facts


def score(answer, facts):
    """A fact counts if its name and code appear on the same line of the answer, in either order. (Until 2026-12-05
    the name had to come first; one answer wrote `Vault: 597081 (Hadar)` and scored 0/5 with all five right.)"""
    lines = answer.splitlines()
    return {name: any(name in ln and code in ln for ln in lines) for name, code in facts}


def rescore(path):
    """Rescore every saved trial from its stored answer with the current score()."""
    rows = [json.loads(l) for l in open(path)]
    for r in rows:
        _, facts = build(r["target_tokens"], r["trial"])
        found = score(r["answer"], facts)
        r["score"] = sum(found.values())
        r["by_depth"] = {f"{d:.0%}": found[n] for (n, _), d in zip(facts, DEPTHS)}
    open(path, "w").write("".join(json.dumps(r) + "\n" for r in rows))
    return rows


def ask(model, prompt, seed):
    body = {"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": 8192,
            "cache_prompt": False, "seed": seed, "stream": False}
    req = urllib.request.Request(f"{URL}/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {KEY}"})
    with urllib.request.urlopen(req, timeout=3600) as r:
        return json.load(r)


def main():
    if sys.argv[1:] == ["--rescore"]:
        for r in rescore(HERE / "results" / "data" / "needle.jsonl"):
            print(f'  {r["model"]} ~{r["target_tokens"] // 1000}K trial {r["trial"]}: {r["score"]}/5  {r["by_depth"]}')
        return
    model, tokens = sys.argv[1], int(sys.argv[2])
    trials = int(sys.argv[3]) if len(sys.argv) > 3 else 5
    out = HERE / "results" / "data" / "needle.jsonl"
    for t in range(trials):
        prompt, facts = build(tokens, t)
        t0 = time.time()
        r = ask(model, prompt, seed=1000 + t)
        ans = r["choices"][0]["message"].get("content") or ""
        found = score(ans, facts)
        by_depth = {f"{d:.0%}": found[n] for (n, _), d in zip(facts, DEPTHS)}
        row = {"model": model, "date": time.strftime("%Y-%m-%d %H:%M"), "target_tokens": tokens, "trial": t,
               "prompt_tokens": r.get("usage", {}).get("prompt_tokens"), "score": sum(found.values()), "of": len(facts),
               "by_depth": by_depth, "finish": r["choices"][0].get("finish_reason"), "seconds": round(time.time() - t0),
               "answer": ans[:600]}
        with open(out, "a") as f:
            f.write(json.dumps(row) + "\n")
        print(f"  {model} ~{tokens // 1000}K trial {t}: {row['score']}/5  {by_depth}  "
              f"({row['prompt_tokens']} tokens, {row['seconds']} s)", flush=True)


if __name__ == "__main__":
    main()
