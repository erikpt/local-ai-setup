"""Score the hypotheses written by run.py and print the summary tables.

    venv-tf/bin/python -I bench/asr/score.py

Reads bench/results/data/asr/runs/*.jsonl, hyps/*.jsonl and the subset manifests; writes
bench/results/data/asr/results.jsonl (one row per model tag and set: WER + every timing/VRAM field from the run)
and subsets.jsonl (the selected utterances with references, so WER can be re-scored without the audio).

WER: Whisper EnglishTextNormalizer (with Whisper's spelling map) for English, BasicTextNormalizer otherwise, applied
to both reference and hypothesis; corpus-level = (S + D + I) / reference words over the set (jiwer).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import LONGFORM, REPO_OUT, SETS, manifest, normalize, read_jsonl  # noqa: E402

import jiwer  # noqa: E402

EN = [s for s, (lang, _) in SETS.items() if lang == "en"]
ML = [s for s, (lang, _) in SETS.items() if lang != "en"]


def wer_stats(refs, hyps, lang):
    r = [normalize(x, lang) for x in refs]
    h = [normalize(x or "", lang) for x in hyps]
    o = jiwer.process_words(r, h)
    nref = sum(len(x.split()) for x in r)
    return {"wer": round(100 * (o.substitutions + o.deletions + o.insertions) / nref, 2), "ref_words": nref,
            "sub": o.substitutions, "del": o.deletions, "ins": o.insertions,
            "empty_hyps": sum(1 for x in h if not x.strip()),
            # an utterance whose hypothesis has more than twice the reference words + 5: likely hallucination/loop
            "runaway_hyps": sum(1 for a, b in zip(r, h) if len(b.split()) > 2 * len(a.split()) + 5)}


def main():
    refs = {s: {r["id"]: r for r in manifest(s)} for s in list(SETS) + [LONGFORM]}
    with open(REPO_OUT / "subsets.jsonl", "w") as f:
        for s, rows in refs.items():
            for r in rows.values():
                f.write(json.dumps({"set": s, "id": r["id"], "duration": r["duration"], "lang": r["lang"],
                                    "source": r["source"], "text": r["text"],
                                    **({"raw_text": r["raw_text"]} if "raw_text" in r else {})},
                                   ensure_ascii=False) + "\n")
    results = []
    for runf in sorted((REPO_OUT / "runs").glob("*.jsonl")):
        tag = runf.stem
        hyps = {}
        for h in read_jsonl(REPO_OUT / "hyps" / f"{tag}.jsonl"):
            hyps.setdefault((h["set"], h["mode"]), {})[h["id"]] = h["hyp"]
        for run in read_jsonl(runf):
            s = run["set"]
            row = dict(run)
            for mode in ("bs1", "batch", "longform"):
                hs = hyps.get((s, mode))
                if not hs:
                    continue
                ids = list(hs)
                st = wer_stats([refs[s][i]["text"] for i in ids], [hs[i] for i in ids], run["lang"])
                key = "wer" if mode in ("bs1", "longform") else "wer_batch"
                row[key] = st["wer"]
                if mode != "batch":
                    row.update({k: v for k, v in st.items() if k != "wer"})
            results.append(row)
    with open(REPO_OUT / "results.jsonl", "w") as f:
        for r in results:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    tags = list(dict.fromkeys(r["tag"] for r in results))
    by = {(r["tag"], r["set"]): r for r in results}
    get = lambda t, s, k: by.get((t, s), {}).get(k)  # noqa: E731

    def avg(t, sets, k="wer"):
        v = [get(t, s, k) for s in sets]
        return round(sum(v) / len(v), 2) if all(x is not None for x in v) else None

    print("\nWER % (batch-1 pass; corpus-level per set)")
    print("| set | " + " | ".join(tags) + " |\n|---|" + "---:|" * len(tags))
    for s in list(SETS) + [LONGFORM]:
        print(f"| {s} | " + " | ".join(str(get(t, s, "wer") if get(t, s, "wer") is not None else
                                         get(t, s, "error") and "fail" or "-") for t in tags) + " |")
    print("| **avg English (6)** | " + " | ".join(str(avg(t, EN)) for t in tags) + " |")
    print("| **avg FLEURS de/fr/es** | " + " | ".join(str(avg(t, ML)) for t in tags) + " |")
    print("\nWER % batched pass (should match batch-1 closely)")
    print("| set | " + " | ".join(tags) + " |\n|---|" + "---:|" * len(tags))
    for s in SETS:
        print(f"| {s} | " + " | ".join(str(get(t, s, "wer_batch")) for t in tags) + " |")

    print("\nSpeed / memory")
    print("| tag | precision | RTFx bs1 (all short sets) | RTFx batched (bs) | 5 s latency ms (median) | "
          "long-form RTFx | weights MiB | peak alloc MiB | nvidia-smi peak MiB | cold load s |")
    print("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for t in tags:
        rs = [by[(t, s)] for s in SETS if (t, s) in by]
        if not rs:
            continue
        a = sum(r["audio_s"] for r in rs)
        b1 = a / sum(r["bs1_wall_s"] for r in rs)
        bb = a / sum(r["batch_wall_s"] for r in rs)
        lf = by.get((t, LONGFORM), {})
        peaks = [r.get(k) for r in rs + [lf] for k in ("bs1_peak_alloc_mib", "batch_peak_alloc_mib",
                                                       "longform_peak_alloc_mib") if r.get(k)]
        smi = [r.get(k) for r in rs + [lf] for k in ("bs1_smi_peak_mib", "batch_smi_peak_mib",
                                                     "longform_smi_peak_mib") if r.get(k)]
        r0 = rs[0]
        print(f"| {t} | {r0['precision']} | {b1:.0f} | {bb:.0f} ({r0['batch']}) | {r0['latency5s_median_ms']} | "
              f"{lf.get('longform_rtfx', '-')} | {r0['weights_alloc_mib']} | {max(peaks)} | {max(smi) if smi else '-'} | "
              f"{r0['cold_load_s']} |")
    print("\nPer-set RTFx (bs1 / batched):")
    for t in tags:
        print(f"  {t}: " + ", ".join(f"{s} {get(t, s, 'bs1_rtfx')}/{get(t, s, 'batch_rtfx')}" for s in SETS
                                     if (t, s) in by))
    print("\nEmpty / runaway hypotheses (bs1):")
    for t in tags:
        print(f"  {t}: " + ", ".join(f"{s} {get(t, s, 'empty_hyps')}/{get(t, s, 'runaway_hyps')}" for s in SETS
                                     if (t, s) in by))


if __name__ == "__main__":
    main()
