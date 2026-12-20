#!/usr/bin/env python3
"""Atomic micro-transcription (min_silence=0.30s + auto-split on stretched words >1.25s)."""
import argparse
import json
import os
import time
import wave
import numpy as np
from faster_whisper import WhisperModel


def load_wav(path):
    with wave.open(path, "rb") as wf:
        sr = wf.getframerate()
        nch = wf.getnchannels()
        raw = wf.readframes(wf.getnframes())
    audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if nch > 1:
        audio = audio.reshape(-1, nch).mean(axis=1)
    return audio, sr


def compute_db(audio, sr):
    step = int(sr * 0.01)
    win = int(sr * 0.02)
    n = (len(audio) - win) // step
    idx = np.arange(n)[:, None] * step + np.arange(win)[None, :]
    rms = np.sqrt(np.mean(audio[idx] ** 2, axis=1) + 1e-12)
    return 20.0 * np.log10(rms)


def find_micro_chunks(db, ws, we, thresh=-39.0, min_sil_sec=0.30, min_len_sec=0.15):
    min_sil = int(round(min_sil_sec * 100))
    min_len = int(round(min_len_sec * 100))
    i0 = max(0, int(round(ws * 100)))
    i1 = min(len(db), int(round(we * 100)))
    active = db[i0:i1] > thresh
    chunks = []
    in_s = False
    st = 0
    sil = 0
    for j, a in enumerate(active):
        if a:
            if not in_s:
                in_s = True
                st = j
            sil = 0
        else:
            if in_s:
                sil += 1
                if sil >= min_sil:
                    en = j - sil + 1
                    if (en - st) >= min_len:
                        s = max(0.0, (i0 + st - 4) * 0.01)
                        e = min(len(db) * 0.01, (i0 + en + 6) * 0.01)
                        chunks.append((s, e))
                    in_s = False
                    sil = 0
    if in_s and (len(active) - st) >= min_len:
        s = max(0.0, (i0 + st - 4) * 0.01)
        e = min(len(db) * 0.01, (i0 + len(active) + 6) * 0.01)
        chunks.append((s, e))
    return chunks


def transcribe_chunk(model, audio, sr, db, s, e, lang="ru", depth=0):
    sub = audio[int(s * sr):int(e * sr)]
    segs, _ = model.transcribe(
        sub,
        language=lang,
        beam_size=5,
        vad_filter=False,
        word_timestamps=True,
        condition_on_previous_text=False,
    )
    segs = list(segs)
    words = []
    for seg in segs:
        for w in (seg.words or []):
            words.append({"s": round(s + w.start, 3), "e": round(s + w.end, 3), "w": w.word.strip()})
    txt = " ".join(seg.text.strip() for seg in segs).strip()
    nsp = max((seg.no_speech_prob for seg in segs), default=1.0)
    i0, i1 = int(s * 100), min(len(db), int(e * 100) + 1)
    peak = float(np.max(db[i0:i1])) if i1 > i0 else -99.0

    # Auto-split if Whisper stretched a single word > 1.25s (hides repetitions or coughs)
    if depth < 2 and (e - s) > 2.2:
        stretched = [w for w in words if (w["e"] - w["s"]) > 1.25]
        if stretched:
            w = max(stretched, key=lambda x: x["e"] - x["s"])
            a_i = max(int((w["s"] + 0.15) * 100), int((s + 0.4) * 100))
            b_i = min(int((w["e"] - 0.15) * 100), int((e - 0.4) * 100))
            if b_i > a_i + 10:
                mid_i = a_i + int(np.argmin(db[a_i:b_i]))
                mid_t = mid_i * 0.01
                left = transcribe_chunk(model, audio, sr, db, s, mid_t + 0.04, lang, depth + 1)
                right = transcribe_chunk(model, audio, sr, db, max(s, mid_t - 0.04), e, lang, depth + 1)
                return left + right

    return [{
        "s": round(s, 3),
        "e": round(e, 3),
        "dur": round(e - s, 2),
        "peak": round(peak, 1),
        "nsp": round(nsp, 2),
        "text": txt,
        "words": words,
    }]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wav", required=True, help="Path to 16kHz mono WAV")
    ap.add_argument("--out-dir", required=True, help="Output directory for micro.json and micro.txt")
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--end", type=float, default=0.0, help="0 = full file")
    ap.add_argument("--thresh", type=float, default=-39.0)
    ap.add_argument("--min-silence", type=float, default=0.30)
    ap.add_argument("--model", default="small")
    ap.add_argument("--lang", default="ru")
    args = ap.parse_args()

    t0 = time.time()
    os.makedirs(args.out_dir, exist_ok=True)
    audio, sr = load_wav(args.wav)
    dur = len(audio) / sr
    ws = max(0.0, args.start)
    we = dur if args.end <= 0 else min(dur, args.end)

    db = compute_db(audio, sr)
    ranges = find_micro_chunks(db, ws, we, thresh=args.thresh, min_sil_sec=args.min_silence)
    print(f"Found {len(ranges)} micro-chunks in {ws:.1f}..{we:.1f}s (speech={sum(e-s for s,e in ranges):.1f}s)", flush=True)

    model = WhisperModel(args.model, device="cpu", compute_type="int8")
    items = []
    for idx, (s, e) in enumerate(ranges, 1):
        items.extend(transcribe_chunk(model, audio, sr, db, s, e, lang=args.lang))
        if idx % 25 == 0 or idx == len(ranges):
            print(f"  [{idx}/{len(ranges)}] -> {len(items)} atomic items ({time.time()-t0:.1f}s)", flush=True)

    out_json = os.path.join(args.out_dir, "micro.json")
    out_txt = os.path.join(args.out_dir, "micro.txt")
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
    with open(out_txt, "w", encoding="utf-8") as f:
        for i, it in enumerate(items):
            mm, ss = int(it["s"] // 60), it["s"] % 60
            f.write(f"[{i:03d}] {mm:02d}:{ss:05.2f} ({it['s']:7.2f}-{it['e']:7.2f}, {it['dur']:4.2f}s) pk={it['peak']:5.1f} nsp={it['nsp']:.2f} | {it['text']}\n")
    print(f"DONE! {len(items)} items -> {out_txt} ({time.time()-t0:.1f}s)", flush=True)


if __name__ == "__main__":
    main()
