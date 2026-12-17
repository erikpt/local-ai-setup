"""Build the fixed test subsets from the downloaded datasets: 16 kHz mono WAV files + manifest.jsonl per set.

    venv-tf/bin/python -I bench/asr/make_subsets.py --raw /models/asr-bench/data/raw --out /models/asr-bench/data

Selection (same for every model): drop utterances whose reference is empty after normalization, or that the
leaderboard ignores ("ignore_time_segment_in_scoring"), or longer than 30 s; sort the remaining ids; then
random.Random(SEED).sample(ids, n). Selected ids are written to <out>/<set>/manifest.jsonl (and copied into the
repo as subsets.jsonl by score.py), so the subset is reproducible without re-running this.
Long-form: the Earnings-22 full call whose length is closest to 20 min.
"""
import argparse
import csv
import io
import json
import random
import subprocess
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import SEED, SETS, LONGFORM, normalize  # noqa: E402

OAL = {  # set -> (config dir, split file prefix)
    "ls_clean": ("librispeech", "test.clean"), "ls_other": ("librispeech", "test.other"),
    "ami": ("ami", "test"), "earnings22": ("earnings22", "test"), "voxpopuli": ("voxpopuli", "test"),
    "urgent2024": ("urgent2024", "test"),
}
FLEURS = {"fleurs_de": "de_de", "fleurs_fr": "fr_fr", "fleurs_es": "es_419"}
MAX_S = 30.0


def to_wav16k(data: bytes, dst: Path):
    """Decode any audio bytes with ffmpeg to 16 kHz mono 16-bit WAV."""
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", "pipe:0", "-ac", "1", "-ar", "16000",
                    "-c:a", "pcm_s16le", str(dst)], input=data, check=True)


def wav_seconds(p: Path):
    import soundfile as sf
    return sf.info(str(p)).duration


def write_manifest(out: Path, rows):
    with open(out / "manifest.jsonl", "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def oal_set(raw: Path, out_root: Path, name: str):
    import pyarrow.parquet as pq
    cfg, split = OAL[name]
    lang, n = SETS[name]
    files = sorted((raw / "oal" / cfg).glob(f"{split}-*.parquet"))
    assert files, f"no parquet files for {name} in {raw / 'oal' / cfg}"
    meta = []  # (id, text, length, file, row)
    for fp in files:
        t = pq.read_table(fp, columns=["id", "text", "audio_length_s"]).to_pylist()
        meta += [(r["id"], r["text"], r["audio_length_s"], fp, i) for i, r in enumerate(t)]
    ok = [m for m in meta if m[2] <= MAX_S and "ignore_time_segment_in_scoring" not in m[1]
          and normalize(m[1], lang).strip()]
    ok.sort(key=lambda m: m[0])
    pick = random.Random(SEED).sample(ok, n)
    out = out_root / name
    out.mkdir(parents=True, exist_ok=True)
    by_file = {}
    for m in pick:
        by_file.setdefault(m[3], []).append(m)
    rows = {}
    for fp, ms in by_file.items():
        audio = pq.read_table(fp, columns=["audio"]).column("audio")
        for m in ms:
            dst = out / f"{len(rows):03d}.wav"
            to_wav16k(audio[m[4]].as_py()["bytes"], dst)
            rows[m[0]] = {"id": m[0], "audio": str(dst), "duration": round(wav_seconds(dst), 3), "text": m[1],
                          "lang": lang, "source": f"hf-audio/open-asr-leaderboard/{cfg}/{split}"}
    write_manifest(out, [rows[m[0]] for m in pick])
    print(f"{name}: {len(meta)} total, {len(ok)} eligible, picked {n}, "
          f"{sum(r['duration'] for r in rows.values()) / 60:.1f} min")


def fleurs_set(raw: Path, out_root: Path, name: str):
    code = FLEURS[name]
    lang, n = SETS[name]
    d = raw / "fleurs" / "data" / code
    # test.tsv columns: id, file_name, raw_transcription, transcription, phonemes, num_samples, gender
    with open(d / "test.tsv", newline="") as f:
        meta = [r for r in csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE)]
    ok = sorted([r for r in meta if normalize(r[2], lang).strip() and int(r[5]) / 16000 <= MAX_S],
                key=lambda r: r[1])
    pick = random.Random(SEED).sample(ok, n)
    want = {r[1]: r for r in pick}
    out = out_root / name
    out.mkdir(parents=True, exist_ok=True)
    rows = {}
    with tarfile.open(d / "audio" / "test.tar.gz") as tar:  # read member bytes only, never extract paths
        for mem in tar:
            base = mem.name.rsplit("/", 1)[-1]
            if mem.isfile() and base in want and base not in rows:
                dst = out / f"{len(rows):03d}.wav"
                to_wav16k(tar.extractfile(mem).read(), dst)
                r = want[base]
                # Reference = FLEURS' normalized `transcription` column. The raw one puts asides in parentheses,
                # which the Whisper normalizers delete, so a model that says them would be charged insertions.
                rows[base] = {"id": f"{code}/{base}", "audio": str(dst), "duration": round(wav_seconds(dst), 3),
                              "text": r[3], "raw_text": r[2], "lang": lang, "source": f"google/fleurs/{code}/test"}
    assert len(rows) == n, f"{name}: found {len(rows)} of {n} files"
    write_manifest(out, [rows[r[1]] for r in pick])
    print(f"{name}: {len(meta)} total, {len(ok)} eligible, picked {n}, "
          f"{sum(r['duration'] for r in rows.values()) / 60:.1f} min")


def longform(raw: Path, out_root: Path):
    """The Earnings-22 full call whose file_length is closest to 20 min (ties: lowest file_id)."""
    import pyarrow.parquet as pq
    cands = []
    for fp in sorted((raw / "earnings22-full" / "full").glob("*.parquet")):
        cols = [c for c in pq.ParquetFile(fp).schema_arrow.names if c != "audio"]
        cands += [(fp, i, r) for i, r in enumerate(pq.read_table(fp, columns=cols).to_pylist())]
    fp, i, r = min(cands, key=lambda c: (abs(float(c[2]["file_length"]) - 1200), c[2]["file_id"]))
    out = out_root / LONGFORM
    out.mkdir(parents=True, exist_ok=True)
    to_wav16k(pq.read_table(fp, columns=["audio"]).column("audio")[i].as_py()["bytes"], out / "000.wav")
    dur = wav_seconds(out / "000.wav")
    write_manifest(out, [{"id": r["file_id"], "audio": str(out / "000.wav"), "duration": round(dur, 3),
                          "text": r["transcription"], "lang": "en", "ticker": r["ticker_symbol"],
                          "source": "distil-whisper/earnings22/full/test"}])
    print(f"{LONGFORM}: {r['file_id']} ({r['ticker_symbol']}, {r['country_by_ticker']}) {dur / 60:.1f} min")


def latency_clip(out_root: Path):
    """A 5.0 s clip cut from the first ls_clean pick that is at least 5 s long."""
    rows = [json.loads(l) for l in open(out_root / "ls_clean" / "manifest.jsonl")]
    src = next(r for r in rows if r["duration"] >= 5.0)
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", src["audio"], "-t", "5.0",
                    "-c:a", "pcm_s16le", str(out_root / "latency5s.wav")], check=True)
    print(f"latency5s.wav from {src['id']}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    only = set(a.only.split(",")) - {""}
    for name in SETS:
        if only and name not in only:
            continue
        (oal_set if name in OAL else fleurs_set)(a.raw, a.out, name)
    if not only or LONGFORM in only:
        longform(a.raw, a.out)
    if not only or "latency" in only:
        latency_clip(a.out)


if __name__ == "__main__":
    main()
