#!/usr/bin/env python3
"""make_charts.py — render the benchmark charts in results/charts/ as static SVG, from the raw data.

Usage:  python3 bench/make_charts.py

Stdlib only, like bench.py. Reads results/data/results.jsonl (4090), results/data/lmstudio/results.jsonl (Mac)
and results/data/qwen4-context-4090.json. Rerun it after any benchmark run and commit the SVGs.

Design: horizontal bars (model names stay readable), one value axis per chart (never two), values labelled at the
bar ends, a legend whenever there are two series. Colours are the first two slots of the dataviz reference palette
(blue, orange), a pair validated for colour-blind separation; text is never in series colours. Charts sit on their
own light card so they read on light and dark git themes. Each bar has a <title> with its exact value (a hover
tooltip when the SVG is opened directly); the tables in the reports are the exact-number view.
"""
import json, math, pathlib, re
from html import escape

HERE = pathlib.Path(__file__).resolve().parent
DATA = HERE / "results" / "data"
LMS = DATA / "lmstudio" if (DATA / "lmstudio").exists() else HERE / "lmstudio"  # before/after the move
OUT = HERE / "results" / "charts"

SURFACE, TEXT, TEXT2, GRID, BORDER = "#ffffff", "#191919", "#666666", "#e6e6e6", "#d9d9d9"
BLUE, ORANGE = "#257de0", "#f47230"
FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"


# ------------------------------------------------------------------ data
def rows(path):
    return [json.loads(l) for l in open(path)] if path.exists() else []


def latest(rs, key, ok=lambda v: True):
    """Latest row per model that has a valid `key` section (rows are appended in date order)."""
    out = {}
    for r in rs:
        v = r.get(key)
        if isinstance(v, dict) and "error" not in v and ok(v):
            out[r["model"]] = v
    return out


R4090_ALL = rows(DATA / "results.jsonl")
SPEED_ALL = latest(R4090_ALL, "speed", lambda v: isinstance(v.get("80k"), dict))
R4090 = [r for r in R4090_ALL
         if not re.search(r"-\d+k-kv\d$", r["model"])]  # KV-cache bench variants: in QWEN4-4090.md, not here
SPEED = latest(R4090, "speed", lambda v: isinstance(v.get("80k"), dict))
CODE = latest(R4090, "code")
# Qwen4's standard 128K run was its cold first load; show the warm 128K re-measurement (same config) instead.
if "qwen4-35b-a3b-128k-kv8" in SPEED_ALL:
    SPEED["qwen4-35b-a3b"] = SPEED_ALL["qwen4-35b-a3b-128k-kv8"]
def mac_key(r):
    """One entry per model and MLX engine: oMLX runs get their own key ("model|omlx"); mlx-llm and llama.cpp runs
    (and rows from before the runtime was recorded, which are all mlx-llm or llama.cpp) keep the model key."""
    return r["model"] + ("|omlx" if any(x.startswith("omlx") for x in r.get("runtime", [])) else "")


MAC, MAC_CODE50 = {}, {}
for _r in rows(LMS / "results.jsonl"):  # later rows add to / correct earlier ones, section by section
    if isinstance(_r.get("code"), dict) and _r["code"].get("of", 15) != 15:
        MAC_CODE50[mac_key(_r)] = _r  # the 50-sample runs (BENCH_SAMPLES=10) are a separate comparison
        continue
    _m = MAC.setdefault(mac_key(_r), {})
    for _k, _v in _r.items():
        if isinstance(_v, dict) and "error" in _v and _k in _m:
            continue  # a failed retry must not hide an earlier good result
        _m[_k] = _v
# LM Studio's own Qwen4 Q4_K_M (37 GB) ran under memory pressure on the 48 GB Mac: its speed is not representative.
MAC_SPEED_EXCLUDE = {"qwen/qwen4-35b-a3b"}
MAC_NAMES = {"qwen4-35b-a3b@iq4_xs": "qwen4 (IQ4_XS)", "unsloth/qwen4-35b-a3b": "qwen4 (Q3_K_XL)",
             "qwen/qwen4-35b-a3b": "qwen4 (Q4_K_M, LM Studio)",
             "nemotron-3.5-lightning-30b-a3b-heretic-uncensored": "nemotron-3.5-lightning-heretic",
             "nvidia-nemotron-3-nano-30b-a3b-mlx@6bit": "nemotron-3-nano (6-bit, mlx-llm)",
             "nvidia-nemotron-3-nano-30b-a3b-mlx@6bit|omlx": "nemotron-3-nano (6-bit, oMLX)",
             "nvidia-nemotron-3-nano-30b-a3b-mlx@8bit": "nemotron-3-nano (8-bit, mlx-llm)",
             "nvidia-nemotron-3-nano-30b-a3b-mlx@8bit|omlx": "nemotron-3-nano (8-bit, oMLX)",
             "nvidia-nemotron-3.5-lightning-30b-a3b": "nemotron-3.5-lightning (MXFP8, mlx-llm)",
             "nvidia-nemotron-3.5-lightning-30b-a3b|omlx": "nemotron-3.5-lightning (MXFP8, oMLX)",
             "qwen4-35b-a3b-oq4e-mtp|omlx": "qwen4 (OQ4e-MTP, oMLX)",
             "qwen4-35b-a3b-oq4e-mtp": "qwen4 (OQ4e-MTP, mlx-llm, no reasoning)",
             "qwen4-35b-a3b-cybersec-agent-v1-mlx|omlx": "qwen4-cybersec-agent (oMLX)",
             "thinkingmachines/inkling-2-mini": "inkling-2-mini", "prism-ml/bonsai-27b": "bonsai-27b (2-bit)", "meta/muse-glimmer": "muse-glimmer",
             "google/gemma-4-31b-qat": "gemma-4-31b-qat", "qwen/qwen3.8-27b": "qwen3.8-27b"}
# Mac model -> the 4090 run to compare with. Qwen4: the warm 256K/8-bit run, the same context the Mac used (the
# original 128K run was measured on a cold first load).
MAC_TO_4090 = {"qwen4-35b-a3b@iq4_xs": "qwen4-35b-a3b-256k-kv8", "unsloth/qwen4-35b-a3b": "qwen4-35b-a3b-256k-kv8",
               "qwen4-35b-a3b-oq4e-mtp|omlx": "qwen4-35b-a3b-256k-kv8", "meta/muse-glimmer": "muse-glimmer-30b",
               "google/gemma-4-31b-qat": "gemma-4-31b", "qwen/qwen3.8-27b": "qwen3.8-27b"}


# ------------------------------------------------------------------ drawing
def nice_max(v):
    if v <= 0:
        return 1
    mag = 10 ** math.floor(math.log10(v))
    for m in (1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):
        if m * mag >= v * 1.08:
            return m * mag
    return 10 * mag


def ticks(xmax):
    step = xmax / 5
    mag = 10 ** math.floor(math.log10(step))
    step = min((s * mag for s in (1, 2, 2.5, 5, 10) if s * mag >= step), default=step)
    t, out = 0.0, []
    while t <= xmax + 1e-9:
        out.append(t)
        t += step
    return out


def fmt(v, unit=""):
    if v is None:
        return "n/a"
    s = f"{v:,.0f}" if v >= 1000 or v == int(v) else f"{v:.1f}"
    return s + unit


def bar_path(x0, y, w, h, r=4):
    """Bar anchored square at the baseline (x0), 4px rounded data end."""
    r = min(r, w / 2, h / 2)
    if w <= 0:
        return ""
    return (f"M{x0:.1f},{y:.1f} H{x0 + w - r:.1f} Q{x0 + w:.1f},{y:.1f} {x0 + w:.1f},{y + r:.1f} "
            f"V{y + h - r:.1f} Q{x0 + w:.1f},{y + h:.1f} {x0 + w - r:.1f},{y + h:.1f} H{x0:.1f} Z")


def hbar(name, title, subtitle, cats, series, unit="", xmax=None, note=None, ref=None, inside=False):
    """cats: labels; series: [(legend name, colour, [values])]; ref: (value, label) vertical reference line."""
    W, right = 760, 70
    left = max(150, int(max(len(c) for c in cats) * 7.1) + 28)
    plot_w = W - left - right
    bh = 18 if len(series) == 1 else 13
    gap, row_gap = 2, 14
    row_h = len(series) * bh + (len(series) - 1) * gap
    top = 92 if len(series) > 1 else 72
    H = top + len(cats) * (row_h + row_gap) + 40 + (18 if note else 0)
    vals = [v for _, _, vs in series for v in vs if v is not None] + ([ref[0]] if ref else [])
    xmax = xmax or nice_max(max(vals))
    sx = lambda v: left + plot_w * v / xmax
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
         f'font-family="{FONT}" role="img" aria-label="{escape(title)}">',
         f'<title>{escape(title)}</title>',
         f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="10" fill="{SURFACE}" stroke="{BORDER}"/>',
         f'<text x="20" y="30" font-size="17" font-weight="600" fill="{TEXT}">{escape(title)}</text>',
         f'<text x="20" y="50" font-size="12.5" fill="{TEXT2}">{escape(subtitle)}</text>']
    if len(series) > 1:  # legend, top-left, one row
        lx = 20
        for sname, col, _ in series:
            o.append(f'<rect x="{lx}" y="60" width="12" height="12" rx="3" fill="{col}"/>')
            o.append(f'<text x="{lx + 17}" y="70.5" font-size="12" fill="{TEXT}">{escape(sname)}</text>')
            lx += 30 + 7 * len(sname)
    y_axis_end = top + len(cats) * (row_h + row_gap) - row_gap / 2
    for t in ticks(xmax):  # recessive grid
        x = sx(t)
        o.append(f'<line x1="{x:.1f}" y1="{top - 6}" x2="{x:.1f}" y2="{y_axis_end:.1f}" stroke="{GRID}" stroke-width="1"/>')
        o.append(f'<text x="{x:.1f}" y="{y_axis_end + 16:.1f}" font-size="11" fill="{TEXT2}" text-anchor="middle">{fmt(t)}</text>')
    if ref:
        x = sx(ref[0])
        o.append(f'<line x1="{x:.1f}" y1="{top - 10}" x2="{x:.1f}" y2="{y_axis_end:.1f}" stroke="{TEXT2}" stroke-width="1.5" stroke-dasharray="4 3"/>')
        o.append(f'<text x="{x - 4:.1f}" y="{top - 13}" font-size="11" fill="{TEXT2}" text-anchor="end">{escape(ref[1])}</text>')
    for i, cat in enumerate(cats):
        y0 = top + i * (row_h + row_gap)
        o.append(f'<text x="{left - 10}" y="{y0 + row_h / 2 + 4:.1f}" font-size="12.5" fill="{TEXT}" text-anchor="end">{escape(cat)}</text>')
        for j, (sname, col, vs) in enumerate(series):
            v = vs[i]
            y = y0 + j * (bh + gap)
            if v is None:
                o.append(f'<text x="{left + 4}" y="{y + bh - 3:.1f}" font-size="11" fill="{TEXT2}">not measured</text>')
                continue
            w = sx(v) - left
            label = f"{cat} — {sname}: {fmt(v, unit)}" if len(series) > 1 else f"{cat}: {fmt(v, unit)}"
            o.append(f'<path d="{bar_path(left, y, w, bh)}" fill="{col}"><title>{escape(label)}</title></path>')
            if inside:
                o.append(f'<text x="{left + w - 7:.1f}" y="{y + bh - 4.5:.1f}" font-size="11.5" font-weight="600" fill="#ffffff" text-anchor="end">{fmt(v, unit)}</text>')
            else:
                o.append(f'<text x="{left + w + 5:.1f}" y="{y + bh - 3.5:.1f}" font-size="11.5" fill="{TEXT}">{fmt(v, unit)}</text>')
    o.append(f'<line x1="{left}" y1="{top - 6}" x2="{left}" y2="{y_axis_end:.1f}" stroke="{TEXT2}" stroke-width="1"/>')
    if note:
        o.append(f'<text x="20" y="{H - 12}" font-size="11" fill="{TEXT2}">{escape(note)}</text>')
    o.append("</svg>")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.svg").write_text("\n".join(o) + "\n")
    print(f"wrote {OUT / name}.svg")


# ------------------------------------------------------------------ charts
def charts_4090():
    ms = [m for m in SPEED]
    by_gen = sorted(ms, key=lambda m: -SPEED[m]["80k"]["gen"])
    hbar("4090-generation", "Generation speed on the RTX 4090",
         "Tokens/second while writing the answer, after a ~11K or ~80K-token prompt. Higher is better.",
         by_gen, [("~11K prompt", BLUE, [SPEED[m]["11k"]["gen"] for m in by_gen]),
                  ("~80K prompt", ORANGE, [SPEED[m]["80k"]["gen"] for m in by_gen])],
         note="llama.cpp 66f43d51; gemma-4-31b-abl and -hauhau on d89651a (no longer on the server).")
    by_pp = sorted(ms, key=lambda m: -SPEED[m]["80k"]["pp"])
    hbar("4090-prefill", "Prompt processing (prefill) on the RTX 4090",
         "Tokens/second reading the prompt. Higher is better.",
         by_pp, [("~11K prompt", BLUE, [SPEED[m]["11k"]["pp"] for m in by_pp]),
                 ("~80K prompt", ORANGE, [SPEED[m]["80k"]["pp"] for m in by_pp])])
    by_ttft = sorted(ms, key=lambda m: SPEED[m]["80k"]["ttft_s"])
    hbar("4090-first-token", "Wait for the first token, ~80K-token prompt (RTX 4090)",
         "Seconds until the model starts answering a fresh ~80K-token prompt. Lower is better.",
         by_ttft, [("first token", BLUE, [SPEED[m]["80k"]["ttft_s"] for m in by_ttft])], unit=" s",
         note="Gemma and Granite tokenize the same text into ~97K tokens (Qwen ~81K, Glimmer ~76K), so they do more work.")
    cm = sorted(CODE, key=lambda m: (-CODE[m]["score"], m))
    hbar("4090-coding", "Coding score on the RTX 4090",
         "Unit-tested answers passed, out of 15 (5 tasks × 3 samples). 1–2 points is within noise.",
         cm, [("passed", BLUE, [CODE[m]["score"] for m in cm])], xmax=15)


def charts_mac():
    if not MAC:
        return
    ms = [m for m in MAC_NAMES if m in MAC and isinstance(MAC[m].get("speed"), dict)
          and isinstance(MAC[m]["speed"].get("11k"), dict) and m not in MAC_SPEED_EXCLUDE]
    gen11 = lambda m: MAC[m]["speed"]["11k"]["gen"]
    gen80 = lambda m: MAC[m]["speed"]["80k"]["gen"] if isinstance(MAC[m]["speed"].get("80k"), dict) else None
    ms = sorted(ms, key=lambda m: -gen11(m))
    hbar("mac-generation", "Generation speed on the Mac (LM Studio)",
         "Tokens/second while writing the answer, after a ~11K or ~80K-token prompt. Higher is better.",
         [MAC_NAMES[m] for m in ms], [("~11K prompt", BLUE, [gen11(m) for m in ms]),
                                      ("~80K prompt", ORANGE, [gen80(m) for m in ms])],
         note="~80K not measured: gemma-4-31b-qat (40K context max), inkling-2-mini (GPU out of memory from ~43K tokens).")
    ttft = [(m, MAC[m]["speed"]["80k"]["ttft_s"]) for m in ms if gen80(m) is not None]
    ttft.sort(key=lambda x: x[1])
    hbar("mac-first-token", "Wait for the first token, ~80K-token prompt (Mac)",
         "Seconds until the model starts answering a fresh ~80K-token prompt. Lower is better.",
         [MAC_NAMES[m] for m, _ in ttft], [("first token", BLUE, [t for _, t in ttft])], unit=" s",
         ref=(60, "1 minute"))
    pairs = [m for m in ms if MAC_TO_4090.get(m) in SPEED_ALL]
    hbar("mac-vs-4090", "How much faster the RTX 4090 is than the Mac",
         "4090 speed ÷ Mac speed, same model and prompt (~11K tokens). 1× would be equal.",
         [MAC_NAMES[m] for m in pairs],
         [("prefill", BLUE, [round(SPEED_ALL[MAC_TO_4090[m]]["11k"]["pp"] / MAC[m]["speed"]["11k"]["pp"], 1) for m in pairs]),
          ("generation", ORANGE, [round(SPEED_ALL[MAC_TO_4090[m]]["11k"]["gen"] / MAC[m]["speed"]["11k"]["gen"], 1) for m in pairs])],
         unit="×", note="Quantizations differ between the machines; see the models tables.")


def chart_mac_coding():
    cm = [m for m in MAC_NAMES if isinstance(MAC.get(m, {}).get("code"), dict)]
    cm.sort(key=lambda m: (-MAC[m]["code"]["score"], MAC_NAMES[m]))
    hbar("mac-coding", "Coding score on the Mac (LM Studio)",
         "Unit-tested answers passed, out of 15 (5 tasks × 3 samples). 1–2 points is within noise.",
         [MAC_NAMES[m] for m in cm], [("passed", BLUE, [MAC[m]["code"]["score"] for m in cm])], xmax=15)


def charts_qwen4():
    c = json.load(open(DATA / "qwen4-context-4090.json"))
    runs = [r for r in c["runs"] if r["loaded"]]
    lab = lambda r: f'{r["context"] // 1024}K, {"8" if r["kv"] == "q8_0" else "4"}-bit KV'
    hbar("qwen4-4090-context-vram", "Qwen4 35B-A3B: VRAM by context size (RTX 4090)",
         "GB of VRAM with the model loaded. 512K didn't load with either KV cache.",
         [lab(r) for r in runs], [("VRAM", BLUE, [r["vram_gb"] for r in runs])], unit=" GB", xmax=26,
         ref=(c["card_vram_gb"], "24 GB card"), inside=True)
    hbar("qwen4-4090-context-speed", "Qwen4 35B-A3B: generation speed as the context fills (RTX 4090)",
         "Tokens/second while answering a prompt that nearly fills the window (81K, 253K, 382K tokens). Higher is better.",
         [lab(r) for r in runs], [("generation", BLUE, [r["gen"] for r in runs])])
    hbar("qwen4-4090-context-ttft", "Qwen4 35B-A3B: wait for the first token as the context fills (RTX 4090)",
         "Seconds to read a prompt that nearly fills the window (81K, 253K, 382K tokens). Lower is better.",
         [lab(r) for r in runs], [("first token", BLUE, [r["ttft_s"] for r in runs])], unit=" s")


def charts_kv_coding():
    """Qwen4 50-sample coding by KV-cache configuration (rows with 50 samples)."""
    cfg = {"qwen4-35b-a3b-128k-kv8": "128K context, 8-bit KV", "qwen4-35b-a3b-256k-kv8": "256K context, 8-bit KV",
           "qwen4-35b-a3b-384k-kv4": "384K context, 4-bit KV"}
    got = {}
    for r in R4090_ALL:
        c = r.get("code")
        if r["model"] in cfg and isinstance(c, dict) and c.get("of") == 50:
            got[r["model"]] = c["score"]
    if len(got) < len(cfg):
        return
    hbar("qwen4-4090-kv-coding", "Qwen4 35B-A3B: coding by KV cache (RTX 4090)",
         "Unit-tested answers passed, out of 50 (5 tasks × 10 samples). Repeat runs differ by up to 5.",
         list(cfg.values()), [("passed", BLUE, [got[m] for m in cfg])], xmax=50)


def charts_compare():
    """Qwen4, the same UD-IQ4_XS file at 256K context on both machines."""
    g, m = SPEED_ALL.get("qwen4-35b-a3b-256k-kv8"), MAC.get("qwen4-35b-a3b@iq4_xs", {}).get("speed")
    if not (g and m):
        return
    cats = ["~11K-token prompt", "~80K-token prompt"]
    hbar("qwen4-compare-generation", "Qwen4 35B-A3B: generation speed, RTX 4090 vs Mac mini M4 Pro",
         "Same UD-IQ4_XS file, 256K context. Tokens/second while answering. Higher is better.",
         cats, [("RTX 4090", BLUE, [g["11k"]["gen"], g["80k"]["gen"]]),
                ("Mac mini M4 Pro", ORANGE, [m["11k"]["gen"], m["80k"]["gen"]])], unit=" t/s")
    hbar("qwen4-compare-first-token", "Qwen4 35B-A3B: wait for the first token, RTX 4090 vs Mac mini M4 Pro",
         "Same UD-IQ4_XS file, 256K context. Seconds to read the prompt. Lower is better.",
         cats, [("RTX 4090", BLUE, [g["11k"]["ttft_s"], g["80k"]["ttft_s"]]),
                ("Mac mini M4 Pro", ORANGE, [m["11k"]["ttft_s"], m["80k"]["ttft_s"]])], unit=" s")


def chart_qwen4_code50():
    """Qwen4 50-sample coding on both machines: the 4090's KV-cache configs and the Mac's builds."""
    cfg = {"qwen4-35b-a3b-128k-kv8": "4090: IQ4_XS, 128K, 8-bit KV", "qwen4-35b-a3b-256k-kv8": "4090: IQ4_XS, 256K, 8-bit KV",
           "qwen4-35b-a3b-384k-kv4": "4090: IQ4_XS, 384K, 4-bit KV"}
    got = {}
    for r in R4090_ALL:
        c = r.get("code")
        if r["model"] in cfg and isinstance(c, dict) and c.get("of") == 50:
            got[cfg[r["model"]]] = c["score"]
    mac = {"qwen4-35b-a3b@iq4_xs": "Mac: IQ4_XS, llama.cpp Metal", "qwen4-35b-a3b-oq4e-mtp|omlx": "Mac: OQ4e-MTP, oMLX"}
    for k, label in mac.items():
        c = MAC_CODE50.get(k, {}).get("code")
        if isinstance(c, dict) and c.get("of") == 50:
            got[label] = c["score"]
    if not any(l.startswith("Mac") for l in got):
        return
    hbar("qwen4-50-sample-coding", "Qwen4 35B-A3B: coding over 50 samples, RTX 4090 and Mac",
         "Unit-tested answers passed, out of 50 (5 tasks × 10 samples). Repeat runs differ by up to 5.",
         list(got), [("passed", BLUE, list(got.values()))], xmax=50)


def charts_qwen4_mac_builds():
    """Qwen4 on the Mac: generation speed and first-token wait for each build and engine."""
    builds = {"qwen4-35b-a3b@iq4_xs": "UD-IQ4_XS GGUF (llama.cpp Metal)",
              "qwen4-35b-a3b-oq4e-mtp|omlx": "OQ4e-MTP MLX (oMLX)",
              "qwen4-35b-a3b-oq4e-mtp": "OQ4e-MTP MLX (mlx-llm, no reasoning)",
              "qwen4-35b-a3b-cybersec-agent-v1-mlx|omlx": "cybersec-agent MLX (oMLX)"}
    sp = {k: MAC[k]["speed"] for k in builds if isinstance(MAC.get(k, {}).get("speed"), dict)
          and all(isinstance(MAC[k]["speed"].get(c), dict) for c in ("11k", "80k"))}
    if len(sp) < 2:
        return
    ks = list(sp)
    hbar("qwen4-mac-builds-generation", "Qwen4 35B-A3B on the Mac: generation speed by build and engine",
         "Tokens/second while answering. Higher is better.", [builds[k] for k in ks],
         [("~11K prompt", BLUE, [sp[k]["11k"]["gen"] for k in ks]), ("~80K prompt", ORANGE, [sp[k]["80k"]["gen"] for k in ks])],
         unit=" t/s")
    hbar("qwen4-mac-builds-first-token", "Qwen4 35B-A3B on the Mac: wait for the first token by build and engine",
         "Seconds to read a ~80K-token prompt. Lower is better.", [builds[k] for k in ks],
         [("~80K prompt", BLUE, [sp[k]["80k"]["ttft_s"] for k in ks])], unit=" s")


if __name__ == "__main__":
    charts_4090()
    charts_mac()
    chart_mac_coding()
    charts_qwen4()
    charts_kv_coding()
    charts_compare()
    charts_qwen4_mac_builds()
    chart_qwen4_code50()
